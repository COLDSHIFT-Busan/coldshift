"""
AI 엔진 테스트 — forecast · baseline · optimize 의 핵심 약속을 확인한다.

    · 전력 모델: 꽂기를 미뤄도 하루 에너지는 줄지 않는다(옮겨질 뿐)
    · 기준선: 예측 곡선과 같은 식, 입력이 같으면 해시도 같다
    · 순서표: 안전 제약(대기 상한 · 민감 화물)을 절대 넘지 않고, 비용은 기준선보다 낮다
    · 부분 재계산: 이미 꽂은 컨테이너는 그대로, 새 결정은 고정 시점 이후에만
"""

from __future__ import annotations

from datetime import timedelta

import numpy as np
import pytest

from coldshift_ai import baseline, forecast, optimize
from coldshift_ai.contracts import BaselineInput, Constraints, OptimizeInput, SolveMethod, VesselEta
from coldshift_ai.power import max_wait_slots, reefer_profile, slot_temps, steady_kw
from coldshift_ai.timeslots import SLOT_HOURS, hour_to_slot


# ── forecast ─────────────────────────────────────────────────────────


def test_오차_구간은_예측을_감싼다(forecast_input):
    f = forecast(forecast_input)
    for e in f.vessel_eta:
        assert e.eta_low < e.eta < e.eta_high
        assert len(e.factors) <= 3


def test_직전_항_지연이_있으면_늦게_예측하고_근거로_남긴다(forecast_input):
    forecast_input.vessels[1].prev_port_delay_h = 2.0
    e = forecast(forecast_input).vessel_eta[1]
    assert e.eta - forecast_input.vessels[1].schedule_eta == timedelta(hours=1.2)
    assert e.factors[0].name == "직전 항 출항 지연"


def test_18시_접안_배가_피크_위험을_만든다(forecast_input):
    f = forecast(forecast_input)
    assert f.peak_risk is True
    assert hour_to_slot(18) <= f.peak_slot < hour_to_slot(21)


# ── 전력 모델 ─────────────────────────────────────────────────────────


def test_꽂기를_미뤄도_하루_에너지는_같다(reefers, weather, day):
    r = reefers[1]
    steady = steady_kw(r, slot_temps(weather, day))
    now = reefer_profile(r, steady, 40, 40)
    later = reefer_profile(r, steady, 40, 48)
    assert now is not None and later is not None
    assert np.isclose(now.sum() * SLOT_HOURS, later.sum() * SLOT_HOURS)
    assert later[40:48].sum() == 0  # 기다리는 동안은 0


def test_민감_화물은_대기_상한_0(reefers):
    sensitive = next(r for r in reefers if r.sensitive)
    assert max_wait_slots(sensitive, 120, 0.5, 0) == 0


# ── baseline ─────────────────────────────────────────────────────────


def _baseline_input(f, fi, **kw):
    return BaselineInput(
        forecast=f, reefers=fi.reefers, weather=fi.weather, trucks=fi.trucks, base_load_kw=fi.base_load_kw, **kw
    )


def test_기준선은_예측_곡선과_같은_식(forecast_input):
    f = forecast(forecast_input)
    assert baseline(_baseline_input(f, forecast_input)).baseline_curve == f.load_curve


def test_입력이_같으면_해시가_같고_바뀌면_다르다(forecast_input):
    f = forecast(forecast_input)
    h1 = baseline(_baseline_input(f, forecast_input)).input_hash
    h2 = baseline(_baseline_input(f, forecast_input)).input_hash
    forecast_input.reefers[0].set_temp_c = -25.0
    h3 = baseline(_baseline_input(f, forecast_input)).input_hash
    assert h1 == h2 != h3


def test_산정_기록에_계수가_공개된다(forecast_input):
    out = baseline(_baseline_input(forecast(forecast_input), forecast_input))
    assert out.params["params_version"] and "kw_per_c" in out.params and out.formula


# ── optimize ─────────────────────────────────────────────────────────


def _optimize_input(fi, tariff, **kw):
    f = forecast(fi)
    return OptimizeInput(
        forecast=f, reefers=fi.reefers, trucks=fi.trucks, weather=fi.weather, tariff=tariff,
        base_load_kw=fi.base_load_kw, monthly_peak_kw=fi.monthly_peak_kw, **kw,
    )


@pytest.mark.parametrize("use_milp", [False, True])
def test_순서표는_안전_제약을_지킨다(forecast_input, tariff, use_milp):
    inp = _optimize_input(forecast_input, tariff, constraints=Constraints(solver_time_limit_s=5))
    out = optimize(inp, use_milp=use_milp)
    by_id = {r.reefer_id: r for r in forecast_input.reefers}
    for item in out.schedule:
        r = by_id[item.reefer_id]
        assert item.plug_slot >= item.arrival_slot
        assert item.delay_minutes <= min(inp.constraints.max_wait_minutes, r.unplugged_minutes_max)
        if r.sensitive:
            assert item.delay_minutes == 0 and not item.precool


@pytest.mark.parametrize("use_milp", [False, True])
def test_순서표는_비용과_피크를_줄인다(forecast_input, tariff, use_milp):
    out = optimize(_optimize_input(forecast_input, tariff), use_milp=use_milp)
    s = out.summary
    assert s.expected_cost_won < s.baseline_cost_won
    assert s.expected_peak_kw < s.baseline_peak_kw
    assert s.shifted_kwh > 0


def test_MILP는_규칙_기반보다_나쁘지_않다(forecast_input, tariff):
    inp = _optimize_input(forecast_input, tariff)
    rule = optimize(inp, use_milp=False)
    milp = optimize(inp, use_milp=True)
    assert milp.summary.expected_cost_won <= rule.summary.expected_cost_won
    assert milp.method in (SolveMethod.MILP, SolveMethod.RULE)


def test_트랙터는_투입_전_필요한_칸만큼_9_15시에_충전한다(forecast_input, tariff):
    out = optimize(_optimize_input(forecast_input, tariff), use_milp=False)
    for t in forecast_input.trucks:
        slots = [c.slot for c in out.charge if c.truck_id == t.truck_id]
        need_kwh = (t.soc_required - t.soc_start) * t.battery_kwh
        assert len(slots) * t.charger_kw * SLOT_HOURS >= need_kwh
        assert all(hour_to_slot(9) <= s < hour_to_slot(15) for s in slots)


def test_조정_사유가_바뀐_항목마다_있다(forecast_input, tariff):
    out = optimize(_optimize_input(forecast_input, tariff), use_milp=False)
    changed = {i.reefer_id for i in out.schedule if i.delay_minutes > 0 or i.precool}
    explained = {r.target_id for r in out.reasons if r.action in ("delay", "precool")}
    assert changed == explained


# ── 부분 재계산 (AI-05) ──────────────────────────────────────────────


def test_접안_지연_시_꽂은_컨테이너는_고정하고_나머지만_다시_푼다(forecast_input, tariff):
    inp = _optimize_input(forecast_input, tariff)
    first = optimize(inp, use_milp=False)

    # V2 접안이 2시간 늦어짐 → 17:00 시점에 재계산
    delayed: list[VesselEta] = []
    for e in inp.forecast.vessel_eta:
        if e.vessel_id == "V2":
            shift = timedelta(hours=2)
            e = e.model_copy(update={"eta": e.eta + shift, "eta_low": e.eta_low + shift, "eta_high": e.eta_high + shift})
        delayed.append(e)
    fixed_until = hour_to_slot(17)
    re_inp = inp.model_copy(
        update={
            "forecast": inp.forecast.model_copy(update={"vessel_eta": delayed}),
            "fixed_until": fixed_until,
            "previous": first,
        }
    )
    second = optimize(re_inp, use_milp=False)

    before = {i.reefer_id: i for i in first.schedule}
    for item in second.schedule:
        prev = before[item.reefer_id]
        if prev.plug_slot <= fixed_until:
            assert item.plug_slot == prev.plug_slot  # 이미 꽂은 것은 그대로
        else:
            assert item.plug_slot > fixed_until  # 과거에 꽂을 수는 없다


# ── 접안 예측 오차 구간 (리드타임별) ─────────────────────────────────


@pytest.mark.parametrize("lead_h", [0.0, 2.0, 4.0, 6.0])
def test_접안_6시간_이내_오차_반폭은_0_5시간_이하(lead_h):
    """자문 근거 — 접안 2~6시간 전 도착 예측 오차는 0.5시간 미만"""
    from coldshift_ai.eta import band_half_width

    assert band_half_width(lead_h) <= 0.5


def test_오차_반폭은_리드타임에_따라_넓어지고_상한에서_멈춘다():
    from coldshift_ai.eta import BAND_CAP_H, band_half_width

    widths = [band_half_width(h) for h in (0, 3, 6, 12, 24, 48, 96)]
    assert widths == sorted(widths)  # 단조 증가
    assert band_half_width(96) == BAND_CAP_H  # 멀리서는 평균 오차 상한
    assert band_half_width(-1) == band_half_width(0)  # 이미 지난 리드타임은 0 으로
