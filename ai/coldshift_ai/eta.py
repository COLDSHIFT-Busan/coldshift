"""
접안 시각 예측 (AI-01).

세 단계로 만든다 — 물리식 뼈대 → 지연 보정 → 오차 구간.

    ① 기본 ETA      = 예측 시각 + AIS 잔여거리 ÷ 선속
    ② 지연 보정      DelayModel 이 시간 단위 보정값과 특성별 기여도를 낸다
    ③ 오차 구간      남은 항해 시간(리드타임)에 따라 넓어지는 구간. 늦은 쪽을 더 넓게 둔다(지연이 앞당김보다 흔함)

지연 보정 모델
    기본값은 계수를 공개한 선형 모델(LinearDelayModel)이다. 선형 모델의 특성 기여도는
    ‘계수 × 값’ 으로 정확히 분해되므로 SHAP 값과 같다 — 화면의 예측 근거 상위 3개로 그대로 쓴다.
    과거 지연 기록이 쌓이면 같은 인터페이스(DelayModel)로 LightGBM + SHAP 모델을 끼운다.

오차 구간 근거
    · 접안 6시간 이내   반폭 ≤ 0.5시간. 부산신항 도착 예측 논문 연구진 자문(서신, 2026-12) —
                        「접안 2~6시간 전이면 도착 시각을 0.5시간 미만 오차로 예측 가능, AIS 와 터미널
                        선석 계획을 함께 쓰면 더 정확」. 순서표(플러그 칸)를 확정하는 시점이 바로 이 구간이다.
    · 상한 3.25시간     멀리서 예측할 때의 평균 오차 약 3시간 14분(Yoon 외, 2023, 기능명세서 06 예측 여유).
    · 그 사이를 잇는 기울기(BAND_GROWTH_H_PER_H)와 6시간 이내의 하한(BAND_MIN_H)은 시연용 가정값이다.
      실측 도착 기록이 쌓이면 리드타임별 실제 오차 분위수로 바꾼다.

주의 — 지연 보정 계수도 시연용 가정값이다.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Protocol

from .contracts import EtaFactor, Vessel, VesselEta

MODEL_VERSION = "eta-linear-v0"

# ── 오차 구간 (늦은 쪽 반폭, 단위: 시간) ─────────────────────────────
# 리드타임 = AIS 잔여거리 ÷ 선속 (지금부터 도착까지 남은 항해 시간)
#
#   반폭
#   3.25 ┤                         ┌──────────  상한 (평균 오차 3h14m, Yoon 외 2023)
#        │                      ╱
#        │                   ╱       기울기 0.1 h/h (가정값)
#   0.50 ┤        ┌───────╱
#   0.25 ┤ ───╱                       0~6h: 0.25 → 0.5 직선 (자문 「2~6시간 전 0.5시간 미만」)
#        └────┴───────┴────────────── 리드타임(h)
#             0       6              33.5
#
# 이른 쪽은 늦은 쪽의 BAND_EARLY_RATIO 배로 좁게 둔다.
BAND_MIN_H = 0.25  # 리드타임 0 (이미 항내) — 도선 · 접안 작업 편차만 남는다고 봄 (가정값)
BAND_NEAR_H = 0.5  # 리드타임 6시간에서의 반폭 — 자문 「0.5시간 미만」의 상한
BAND_NEAR_LEAD_H = 6.0  # 「가까운 구간」의 끝 — 자문이 말한 2~6시간 전의 바깥 경계
BAND_GROWTH_H_PER_H = 0.1  # 6시간 밖에서 리드타임 1시간당 반폭 증가 (가정값)
BAND_CAP_H = 3.25  # 반폭 상한 — 평균 오차 약 3시간 14분을 넘지 않게
BAND_EARLY_RATIO = 0.6  # 이른 쪽 = 늦은 쪽 × 0.6 (가정값)


def band_half_width(lead_h: float) -> float:
    """
    리드타임(시간) → 늦은 쪽 오차 반폭(시간).

    6시간 이내는 0.25 → 0.5 로 직선 증가해 자문 범위(0.5시간 미만)를 넘지 않고,
    그 밖은 시간당 0.1 씩 넓어지다 3.25시간에서 멈춘다. 리드타임이 음수면(이미 지났으면) 0 으로 본다.
    """
    lead = max(0.0, lead_h)
    if lead <= BAND_NEAR_LEAD_H:
        return BAND_MIN_H + (BAND_NEAR_H - BAND_MIN_H) * lead / BAND_NEAR_LEAD_H
    return min(BAND_CAP_H, BAND_NEAR_H + BAND_GROWTH_H_PER_H * (lead - BAND_NEAR_LEAD_H))


class DelayModel(Protocol):
    """지연 보정 모델 인터페이스. 반환: (보정 시간, [(특성 이름, 기여 시간), ...])."""

    def predict(self, vessel: Vessel, base_eta: datetime) -> tuple[float, list[tuple[str, float]]]: ...


class LinearDelayModel:
    """
    계수 공개 선형 지연 모델 (가정 계수).

        보정(h) = 0.6 × 직전 항 출항 지연(h)
                + 0.15 × max(0, 14 − 선속(kn))        ← 느린 배는 접안 대기 · 도선 지연이 커진다고 봄
    """

    PREV_DELAY_COEF = 0.6
    SLOW_SPEED_REF_KN = 14.0
    SLOW_SPEED_COEF = 0.15

    def predict(self, vessel: Vessel, base_eta: datetime) -> tuple[float, list[tuple[str, float]]]:
        prev = self.PREV_DELAY_COEF * vessel.prev_port_delay_h
        slow = self.SLOW_SPEED_COEF * max(0.0, self.SLOW_SPEED_REF_KN - vessel.speed_kn)
        return prev + slow, [("직전 항 출항 지연", prev), ("선속 저하", slow)]


def predict_eta(vessel: Vessel, issued_at: datetime, model: DelayModel | None = None) -> VesselEta:
    """
    배 1척의 접안 시각 · 오차 구간 · 예측 근거.

    예측 근거(factors)는 스케줄 대비 얼마나 늦어지는지를 설명한다 — 물리식 차이(AIS 기준 도착이
    스케줄과 다른 만큼) + 지연 보정의 특성별 기여. 0 인 항목은 빼고 크기순 상위 3개만 남긴다.
    """
    model = model or LinearDelayModel()

    # ① 물리식 뼈대
    sail_h = vessel.remaining_nm / vessel.speed_kn if vessel.speed_kn > 0 else 0.0
    base_eta = issued_at + timedelta(hours=sail_h)

    # ② 지연 보정
    correction_h, contribs = model.predict(vessel, base_eta)
    eta = base_eta + timedelta(hours=correction_h)

    # ③ 오차 구간 — 리드타임은 물리식 항해 시간(sail_h)으로 잰다.
    #    지연 보정분은 넣지 않는다: 보정 자체가 불확실한 값이라 구간을 그만큼 또 넓히면 이중으로 잡힌다
    half = band_half_width(sail_h)
    eta_low = eta - timedelta(hours=half * BAND_EARLY_RATIO)
    eta_high = eta + timedelta(hours=half)

    physics_gap_h = (base_eta - vessel.schedule_eta).total_seconds() / 3600
    factors = [("AIS 위치 · 선속 기준 도착 차이", physics_gap_h), *contribs]
    top = sorted((f for f in factors if abs(f[1]) >= 0.05), key=lambda f: abs(f[1]), reverse=True)[:3]

    return VesselEta(
        vessel_id=vessel.vessel_id,
        eta=eta,
        eta_low=eta_low,
        eta_high=eta_high,
        factors=[EtaFactor(name=n, contribution_h=round(h, 2)) for n, h in top],
    )
