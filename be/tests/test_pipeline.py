"""
시연 시나리오 통합 테스트 — 가상 터미널(BE-02) → forecast → baseline → optimize.

본선 시연 흐름(S-01 피크 위험 → S-02 순서표 → 재계산)이 실제 시드 데이터로 성립하는지 확인한다.
"""

from datetime import date, timedelta

from app.sim import build_scenario
from coldshift_ai import baseline, forecast, optimize
from coldshift_ai.contracts import Constraints, SolveMethod
from coldshift_ai.timeslots import hour_to_slot

DAY = date(2026, 12, 10)


def test_시연_1장면_내일_피크_위험이_뜬다():
    f = forecast(build_scenario(DAY).to_forecast_input())
    assert f.peak_risk is True
    assert hour_to_slot(18) <= f.peak_slot < hour_to_slot(21)


def test_기준선은_재현된다():
    s = build_scenario(DAY)
    f = forecast(s.to_forecast_input())
    assert baseline(s.to_baseline_input(f)).input_hash == baseline(s.to_baseline_input(f)).input_hash


def test_시연_2장면_순서표가_피크를_낮춘다():
    s = build_scenario(DAY)
    f = forecast(s.to_forecast_input())
    out = optimize(s.to_optimize_input(f, constraints=Constraints(solver_time_limit_s=10)))
    assert out.method in (SolveMethod.MILP, SolveMethod.RULE)
    assert out.summary.expected_peak_kw < out.summary.baseline_peak_kw
    assert out.summary.expected_cost_won < out.summary.baseline_cost_won
    assert len(out.schedule) == len(s.reefers)


def test_시연_3장면_접안_지연_재계산():
    s = build_scenario(DAY)
    f = forecast(s.to_forecast_input())
    first = optimize(s.to_optimize_input(f), use_milp=False)

    ev = s.demo_events[0]
    shift = timedelta(minutes=ev.delay_minutes)
    etas = [
        e.model_copy(update={"eta": e.eta + shift, "eta_low": e.eta_low + shift, "eta_high": e.eta_high + shift})
        if e.vessel_id == ev.vessel_id
        else e
        for e in f.vessel_eta
    ]
    fixed_until = hour_to_slot(16)
    second = optimize(
        s.to_optimize_input(
            f.model_copy(update={"vessel_eta": etas}), fixed_until=fixed_until, previous=first
        ),
        use_milp=False,
    )
    before = {i.reefer_id: i.plug_slot for i in first.schedule}
    changed = [i for i in second.schedule if i.plug_slot != before[i.reefer_id]]
    assert changed, "지연된 배의 컨테이너 순서가 바뀌어야 한다"
    assert all(before[i.reefer_id] > fixed_until for i in changed)
