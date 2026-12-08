"""
forecast — 접안 예측(AI-01) + 시간별 전력 곡선(AI-02) + 피크 위험(OP-03).

BE 일일 작업(BE-03)이 전날 16:00 에 호출한다.
"""

from __future__ import annotations

import numpy as np

from .contracts import ForecastInput, ForecastOutput
from .eta import MODEL_VERSION as ETA_VERSION
from .eta import DelayModel, predict_eta
from .power import PARAMS_VERSION, eta_map
from .simulate import plug_on_arrival, round_curve
from .timeslots import slot_range

# 최대부하 시간 — 기능명세서 OP-03 (18~21시). 요금표 없이도 피크 위험을 판정하기 위해 고정값으로 둔다.
PEAK_HOURS = (18, 21)

# 월 최대 전력을 모를 때의 판정: 최대부하 시간 최고점이 하루 최고점의 이 비율 이상이면 위험
FALLBACK_RISK_RATIO = 0.95


def forecast(inp: ForecastInput, delay_model: DelayModel | None = None) -> ForecastOutput:
    """
    내일 하루 예측.

    Returns:
        vessel_eta  배별 예상 접안 · 오차 구간 · 예측 근거
        load_curve  예측 접안대로 들어와 바로 꽂았을 때의 96칸 kW 곡선
        peak_risk   최대부하 시간 최고점이 이번 달 최대 전력을 넘는지
    """
    etas = [predict_eta(v, inp.issued_at, delay_model) for v in inp.vessels]

    sim = plug_on_arrival(
        day=inp.date,
        eta_by_vessel=eta_map(etas),
        reefers=inp.reefers,
        weather=inp.weather,
        trucks=inp.trucks,
        base_load_kw=inp.base_load_kw,
    )

    peak = slot_range(*PEAK_HOURS)
    window = sim.total[peak.start : peak.stop]
    peak_slot = peak.start + int(np.argmax(window))
    peak_kw = float(window.max())

    if inp.monthly_peak_kw is not None:
        risk = peak_kw > inp.monthly_peak_kw
    else:
        risk = peak_kw >= FALLBACK_RISK_RATIO * float(sim.total.max())

    return ForecastOutput(
        date=inp.date,
        vessel_eta=etas,
        load_curve=round_curve(sim.total),
        peak_risk=risk,
        peak_slot=peak_slot,
        peak_kw=round(peak_kw, 3),
        model_version=f"{ETA_VERSION}+{PARAMS_VERSION}",
    )
