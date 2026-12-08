"""
‘들어오는 대로 꽂기’ 시뮬레이션 — forecast(AI-02)와 baseline(AI-03)이 같은 함수를 쓴다.

두 결과가 같은 식에서 나와야 ‘예측 곡선’ 과 ‘기준선’ 이 어긋나지 않는다.
차이는 입력뿐이다: forecast 는 예측 접안 시각, 월 정산 기준선은 실제 접안 시각.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

import numpy as np

from .contracts import Reefer, WeatherPoint, YardTruck
from .power import (
    reefer_profile,
    slot_temps,
    steady_kw,
    truck_baseline_slots,
    truck_curve,
    yard_arrival_slots,
)
from .timeslots import SLOTS_PER_DAY


@dataclass
class OnArrivalResult:
    """구성요소별 곡선(kW, 96칸) — 화면에서 쌓은 막대로 나눠 보여 줄 수 있게 분리해 둔다."""

    total: np.ndarray
    reefer: np.ndarray
    truck: np.ndarray
    base: np.ndarray
    arrivals: dict[str, int]


def plug_on_arrival(
    day: date,
    eta_by_vessel: dict[str, datetime],
    reefers: list[Reefer],
    weather: list[WeatherPoint],
    trucks: list[YardTruck],
    base_load_kw: list[float] | None,
) -> OnArrivalResult:
    """
    조정하지 않았을 때의 터미널 전력 곡선.

        리퍼      야드에 도착한 슬롯에 바로 꽂는다 (대기 0, 사전 냉각 없음)
        트랙터    작업 투입 직전까지 연속 충전한다
        그 밖     리퍼 외 터미널 부하를 그대로 더한다
    """
    temps = slot_temps(weather, day)
    arrivals = yard_arrival_slots(eta_by_vessel, reefers, day)

    reefer_curve = np.zeros(SLOTS_PER_DAY)
    for r in reefers:
        a = arrivals[r.reefer_id]
        prof = reefer_profile(r, steady_kw(r, temps), a, a)
        # 대기 0 이면 되갚을 에너지가 없으므로 None 이 나올 수 없다
        assert prof is not None
        reefer_curve += prof

    trucks_c = truck_curve(trucks, {t.truck_id: truck_baseline_slots(t) for t in trucks})
    base = np.array(base_load_kw, dtype=float) if base_load_kw is not None else np.zeros(SLOTS_PER_DAY)

    return OnArrivalResult(
        total=base + reefer_curve + trucks_c,
        reefer=reefer_curve,
        truck=trucks_c,
        base=base,
        arrivals=arrivals,
    )


def round_curve(curve: np.ndarray) -> list[float]:
    """출력용 곡선: 소수 3자리로 반올림한 리스트 (해시 · JSON 이 플랫폼마다 같게)."""
    return [round(float(x), 3) for x in curve]
