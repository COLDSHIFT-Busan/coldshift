"""
접안 시각 예측 (AI-01).

세 단계로 만든다 — 물리식 뼈대 → 지연 보정 → 오차 구간.

    ① 기본 ETA      = 예측 시각 + AIS 잔여거리 ÷ 선속
    ② 지연 보정      DelayModel 이 시간 단위 보정값과 특성별 기여도를 낸다
    ③ 오차 구간      잔여거리에 비례해 넓어지는 구간. 늦은 쪽을 더 넓게 둔다(지연이 앞당김보다 흔함)

지연 보정 모델
    기본값은 계수를 공개한 선형 모델(LinearDelayModel)이다. 선형 모델의 특성 기여도는
    ‘계수 × 값’ 으로 정확히 분해되므로 SHAP 값과 같다 — 화면의 예측 근거 상위 3개로 그대로 쓴다.
    과거 지연 기록이 쌓이면 같은 인터페이스(DelayModel)로 LightGBM + SHAP 모델을 끼운다.

주의 — 계수와 오차 구간 폭은 시연용 가정값이다. 상한 3.25시간은 도착 예측 평균 오차
약 3시간 14분(Yoon 외, 2023, 기능명세서 06 예측 여유)을 넘지 않게 둔 값이다.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Protocol

from .contracts import EtaFactor, Vessel, VesselEta

MODEL_VERSION = "eta-linear-v0"

# 오차 구간: 반폭(시간) = base + 잔여거리 / per_nm, 상한 cap. 이른 쪽은 early_ratio 배로 좁게.
BAND_BASE_H = 0.5
BAND_PER_NM = 200.0
BAND_CAP_H = 3.25
BAND_EARLY_RATIO = 0.6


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

    # ③ 오차 구간
    half = min(BAND_CAP_H, BAND_BASE_H + vessel.remaining_nm / BAND_PER_NM)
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
