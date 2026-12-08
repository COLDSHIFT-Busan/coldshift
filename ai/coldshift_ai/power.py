"""
리퍼 전력 모델 (AI-02) · 하역 도착 · 야드트랙터 충전.

정산 근거(기준선)에 그대로 쓰이므로 블랙박스 모델을 쓰지 않는다.
모든 계수는 PARAMS 에 모아 공개하고, 기준선 산정 기록(params)에 함께 남긴다.

리퍼 1대의 15분 평균 전력
    정상 운전   P_ss(t) = (a + b · max(0, T_out(t) − T_set)) · k_size
    초기 냉각   꽂은 직후 pulldown_slots 칸 동안 + pulldown_kw[등급]
    대기 보상   꽂지 않고 기다린 동안 못 쓴 에너지(= 기다린 칸들의 P_ss 합 × 0.25h)를
                꽂은 뒤 최대 출력(max_kw) 안에서 되갚는다 → 꽂기를 미뤄도 에너지는 줄지 않고 ‘옮겨질’ 뿐
    사전 냉각   17~18시에 허용 범위 안쪽까지 더 식혀 두고, 18시부터 coast 칸 동안
                coast_factor 배로 감속 운전. 감속으로 아낀 에너지 × precool_overhead 를 17~18시에 미리 쓴다

주의 — 계수는 시연용 가정값이다. 실증 단계에서 계량 데이터로 회귀해 교체한다(계수 공개 원칙 유지).
"""

from __future__ import annotations

import math
from datetime import date, datetime

import numpy as np

from .contracts import CargoClass, Reefer, VesselEta, WeatherPoint, YardTruck
from .timeslots import SLOT_HOURS, SLOTS_PER_DAY, datetime_to_slot, hour_to_slot

# 계수 버전 — 계수를 바꾸면 반드시 올린다(기준선 재현성)
PARAMS_VERSION = "reefer-power-v0"

# ──────────────────────────────────────────────────────────────────────
# 계수 (전부 가정값, 공개)
# ──────────────────────────────────────────────────────────────────────

PARAMS: dict[str, float] = {
    # 정상 운전: 40ft 기준 팬 · 제어부 기본 소비(kW)와 온도차 1 °C 당 증가분(kW/°C)
    "base_kw": 1.2,
    "kw_per_c": 0.11,
    # 20ft 는 40ft 대비 비율
    "size20_factor": 0.7,
    # 리퍼 1대 최대 출력(kW) — 대기 보상 시 이 값을 넘지 않는다
    "max_kw": 12.0,
    # 초기 냉각 지속 칸 수 (4칸 = 1시간)
    "pulldown_slots": 4,
    # 하역: 접안 뒤 첫 컨테이너가 야드에 닿기까지 걸리는 칸 수, 한 칸당 하역 대수
    "berth_setup_slots": 2,
    "discharge_per_slot": 25,
    # 사전 냉각: 감속 운전 시 출력 비율, 미리 식히는 데 드는 에너지 할증
    "coast_factor": 0.3,
    "precool_overhead": 1.1,
    # 사전 냉각을 하는 시간대 시작 · 끝(시)
    "precool_start_hour": 17,
    "precool_end_hour": 18,
    # 야드트랙터 충전 이동 시간대(시) — 기능명세서 OP-04 「충전을 낮(9~15시)으로 옮긴다」
    "truck_shift_start_hour": 9,
    "truck_shift_end_hour": 15,
}

# 등급별 초기 냉각 추가 부하(kW)
PULLDOWN_KW: dict[CargoClass, float] = {
    CargoClass.FROZEN: 4.0,
    CargoClass.CHILLED: 2.5,
    CargoClass.TROPICAL: 2.0,
}

# 전원 없이 기다릴 때 내부 온도 상승 속도(°C/h) — 대기 상한의 온도 근거
UNPLUGGED_RISE_C_PER_H: dict[CargoClass, float] = {
    CargoClass.FROZEN: 0.4,
    CargoClass.CHILLED: 0.6,
    CargoClass.TROPICAL: 0.6,
}

# 감속 운전 중 온도 상승 속도(°C/h) — 사전 냉각 지속 시간의 근거
COAST_RISE_C_PER_H: dict[CargoClass, float] = {
    CargoClass.FROZEN: 0.5,
    CargoClass.CHILLED: 0.5,
    CargoClass.TROPICAL: 0.5,
}


def params_dict() -> dict[str, float | str]:
    """기준선 산정 기록에 남길 계수 전체를 평평한 사전으로 만든다."""
    out: dict[str, float | str] = {"params_version": PARAMS_VERSION}
    out.update({k: float(v) for k, v in PARAMS.items()})
    for name, table in (
        ("pulldown_kw", PULLDOWN_KW),
        ("unplugged_rise_c_per_h", UNPLUGGED_RISE_C_PER_H),
        ("coast_rise_c_per_h", COAST_RISE_C_PER_H),
    ):
        for cls, v in table.items():
            out[f"{name}.{cls.value}"] = float(v)
    return out


# ──────────────────────────────────────────────────────────────────────
# 기온
# ──────────────────────────────────────────────────────────────────────


def slot_temps(weather: list[WeatherPoint], day: date) -> np.ndarray:
    """
    시간별 기온 예보 → 96칸 기온(°C).

    정시 값 사이는 선형 보간하고, 범위 밖은 가장 가까운 값으로 채운다.
    """
    if not weather:
        raise ValueError("기온 예보가 비어 있습니다")
    pts = sorted(weather, key=lambda w: w.at)
    xs = np.array([datetime_to_slot(w.at, day) for w in pts], dtype=float)
    ys = np.array([w.temp_c for w in pts], dtype=float)
    return np.interp(np.arange(SLOTS_PER_DAY, dtype=float), xs, ys)


# ──────────────────────────────────────────────────────────────────────
# 리퍼 전력 프로파일
# ──────────────────────────────────────────────────────────────────────


def steady_kw(reefer: Reefer, temps: np.ndarray) -> np.ndarray:
    """정상 운전 전력 96칸(kW). 외기가 설정 온도보다 낮으면 온도차 항은 0 (가열 운전은 모델 밖)."""
    diff = np.maximum(0.0, temps - reefer.set_temp_c)
    size = 1.0 if reefer.size_ft == 40 else PARAMS["size20_factor"]
    return (PARAMS["base_kw"] + PARAMS["kw_per_c"] * diff) * size


def coast_slots(reefer: Reefer, margin_c: float) -> int:
    """
    사전 냉각 뒤 감속 운전을 버틸 수 있는 칸 수.

    허용 편차에서 여유(margin)를 뺀 만큼 미리 더 식히고, 감속 중 온도 상승 속도로 나눈다.
    최대부하 시간(12칸)을 넘지 않는다.
    """
    depth = reefer.tolerance_c - margin_c
    if depth <= 0:
        return 0
    hours = depth / COAST_RISE_C_PER_H[reefer.cargo_class]
    peak_len = hour_to_slot(21) - hour_to_slot(18)
    return max(0, min(peak_len, math.floor(hours / SLOT_HOURS)))


def reefer_profile(
    reefer: Reefer,
    steady: np.ndarray,
    arrival_slot: int,
    plug_slot: int,
    precool_coast: int = 0,
) -> np.ndarray | None:
    """
    리퍼 1대의 하루 전력 96칸(kW).

    Args:
        steady:        steady_kw() 결과
        arrival_slot:  야드 도착 슬롯 (이때부터 전력이 필요)
        plug_slot:     실제로 꽂는 슬롯 (≥ arrival_slot)
        precool_coast: 0 이면 사전 냉각 안 함, 양수면 18시부터 감속 운전할 칸 수

    Returns:
        96칸 배열. 대기 보상 에너지를 그날 안에 다 되갚지 못하면 None (그 선택지는 버린다 —
        하루 경계 밖으로 에너지를 밀어 내 ‘줄인 것처럼’ 보이는 착시를 막기 위함)
    """
    if plug_slot < arrival_slot:
        raise ValueError("꽂는 슬롯이 도착 슬롯보다 이를 수 없습니다")

    p = np.zeros(SLOTS_PER_DAY)
    p[plug_slot:] = steady[plug_slot:]

    # 초기 냉각
    pd_end = min(SLOTS_PER_DAY, plug_slot + int(PARAMS["pulldown_slots"]))
    p[plug_slot:pd_end] += PULLDOWN_KW[reefer.cargo_class]

    # 대기 보상: 기다린 칸들의 정상 운전 에너지(kWh)를 최대 출력 안에서 되갚는다
    owed_kwh = float(steady[arrival_slot:plug_slot].sum()) * SLOT_HOURS
    t = plug_slot
    while owed_kwh > 1e-9 and t < SLOTS_PER_DAY:
        headroom_kw = max(0.0, PARAMS["max_kw"] - p[t])
        take_kwh = min(headroom_kw * SLOT_HOURS, owed_kwh)
        p[t] += take_kwh / SLOT_HOURS
        owed_kwh -= take_kwh
        t += 1
    if owed_kwh > 1e-9:
        return None

    # 사전 냉각
    if precool_coast > 0:
        pc_start = hour_to_slot(int(PARAMS["precool_start_hour"]))
        pc_end = hour_to_slot(int(PARAMS["precool_end_hour"]))
        coast = range(pc_end, pc_end + precool_coast)
        saved_kwh = float(sum(p[c] * (1 - PARAMS["coast_factor"]) for c in coast)) * SLOT_HOURS
        for c in coast:
            p[c] *= PARAMS["coast_factor"]
        extra_kw = saved_kwh * PARAMS["precool_overhead"] / ((pc_end - pc_start) * SLOT_HOURS)
        p[pc_start:pc_end] += extra_kw
        if np.any(p > PARAMS["max_kw"] + 1e-9):
            return None

    return p


def precool_eligible(reefer: Reefer, plug_slot: int) -> bool:
    """사전 냉각 대상: 민감 화물이 아니고, 17시 전에 초기 냉각까지 끝난 컨테이너."""
    pc_start = hour_to_slot(int(PARAMS["precool_start_hour"]))
    return (not reefer.sensitive) and plug_slot + int(PARAMS["pulldown_slots"]) <= pc_start


def max_wait_slots(reefer: Reefer, max_wait_minutes: int, margin_c: float, early_slots: int) -> int:
    """
    도착 뒤 꽂지 않고 기다릴 수 있는 최대 칸 수 — 안전 원칙의 제약식.

    세 상한 중 가장 작은 값
        ① 운영 상한        Constraints.max_wait_minutes
        ② 화물 상한        Reefer.unplugged_minutes_max
        ③ 온도 상한        (허용 편차 − 여유) ÷ 무전원 온도 상승 속도
    에서, 예측보다 일찍 도착할 수 있는 칸 수(early_slots)만큼 뺀다.
    민감 화물은 0 — 도착 즉시 꽂는다.
    """
    if reefer.sensitive:
        return 0
    temp_minutes = max(0.0, reefer.tolerance_c - margin_c) / UNPLUGGED_RISE_C_PER_H[reefer.cargo_class] * 60
    limit = min(max_wait_minutes, reefer.unplugged_minutes_max, temp_minutes)
    return max(0, math.floor(limit / 15) - early_slots)


# ──────────────────────────────────────────────────────────────────────
# 하역 도착
# ──────────────────────────────────────────────────────────────────────


def yard_arrival_slots(
    eta_by_vessel: dict[str, datetime], reefers: list[Reefer], day: date
) -> dict[str, int]:
    """
    선박 접안 시각 → 컨테이너별 야드 도착 슬롯.

    접안 뒤 berth_setup_slots 칸이 지나면 하역을 시작하고, 한 칸에 discharge_per_slot 대씩
    reefer_id 순서로 내린다고 본다. 하루 범위를 벗어나면 끝 슬롯으로 자른다.
    """
    setup = int(PARAMS["berth_setup_slots"])
    rate = int(PARAMS["discharge_per_slot"])
    counters: dict[str, int] = {}
    out: dict[str, int] = {}
    for r in sorted(reefers, key=lambda x: x.reefer_id):
        eta = eta_by_vessel.get(r.vessel_id)
        if eta is None:
            raise ValueError(f"{r.reefer_id}: 선박 {r.vessel_id} 의 접안 시각이 없습니다")
        k = counters.get(r.vessel_id, 0)
        counters[r.vessel_id] = k + 1
        slot = datetime_to_slot(eta, day) + setup + k // rate
        out[r.reefer_id] = min(SLOTS_PER_DAY - 1, slot)
    return out


def eta_map(vessel_eta: list[VesselEta], which: str = "eta") -> dict[str, datetime]:
    """VesselEta 목록 → {vessel_id: 시각}. which = eta | eta_low | eta_high."""
    return {v.vessel_id: getattr(v, which) for v in vessel_eta}


# ──────────────────────────────────────────────────────────────────────
# 야드트랙터
# ──────────────────────────────────────────────────────────────────────


def truck_need(truck: YardTruck) -> tuple[int, float]:
    """
    필요 충전 칸 수와 칸당 전력(kW).

    필요 에너지를 충전기 출력으로 나눠 칸 수를 올림하고, 칸마다 같은 전력으로 나눠 충전한다
    (마지막 칸만 덜 채우는 대신 고르게 펴서 곡선이 계단처럼 튀지 않게).
    """
    need_kwh = max(0.0, truck.soc_required - truck.soc_start) * truck.battery_kwh
    if need_kwh <= 0:
        return 0, 0.0
    n = math.ceil(need_kwh / (truck.charger_kw * SLOT_HOURS))
    return n, need_kwh / (n * SLOT_HOURS)


def truck_baseline_slots(truck: YardTruck) -> list[int]:
    """기준 관행: 작업 투입 직전까지 연속 충전 (예: 20:00 투입, 6칸 → 18:30~20:00)."""
    n, _ = truck_need(truck)
    start = max(0, truck.work_start_slot - n)
    return list(range(start, truck.work_start_slot))


def truck_window(truck: YardTruck) -> range:
    """
    순서표가 충전을 옮길 슬롯 범위: 9~15시 (OP-04).
    투입 시각이 15시보다 이르면 투입 직전까지로 줄인다.
    """
    start = hour_to_slot(int(PARAMS["truck_shift_start_hour"]))
    end = min(hour_to_slot(int(PARAMS["truck_shift_end_hour"])), truck.work_start_slot)
    return range(start, max(start, end))


def truck_curve(trucks: list[YardTruck], slots_by_truck: dict[str, list[int]]) -> np.ndarray:
    """트랙터별 충전 슬롯 → 96칸 충전 전력 합(kW)."""
    curve = np.zeros(SLOTS_PER_DAY)
    for t in trucks:
        _, kw = truck_need(t)
        for s in slots_by_truck.get(t.truck_id, []):
            curve[s] += kw
    return curve
