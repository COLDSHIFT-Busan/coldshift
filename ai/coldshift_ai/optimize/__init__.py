"""
optimize — 순서표 최적화(AI-04) · 부분 재계산(AI-05) · 조정 사유(AI-09).

흐름
    1. 선택지 생성        choices.build_problem   안전 원칙을 만족하는 조합만 만든다
    2. 규칙 기반 해        rule.solve_rule         대체 경로 겸 MILP 초기해
    3. MILP               milp.solve_milp         제한 시간 안에 더 나은 해를 찾는다
    4. 결과 선택           MILP 해가 없거나 규칙 기반보다 나쁘면 규칙 기반을 쓴다(method=rule)
    5. 조정 사유 · 요약    reasons.build_reasons
"""

from __future__ import annotations

from ..contracts import (
    ChargeItem,
    OptimizeInput,
    OptimizeOutput,
    OptimizeSummary,
    PlugItem,
    SolveMethod,
)
from ..cost import day_cost_won, peak_energy_kwh, peak_slots
from ..simulate import round_curve
from ..timeslots import SLOT_MINUTES
from .choices import baseline_curve_of, build_problem, curve_of
from .reasons import build_reasons
from .rule import solve_rule

__all__ = ["optimize"]


def optimize(inp: OptimizeInput, use_milp: bool = True) -> OptimizeOutput:
    """
    추천 순서표를 만든다.

    Args:
        use_milp: False 면 규칙 기반만 쓴다 (테스트 · 솔버 없는 환경)
    """
    problem = build_problem(inp)
    tariff, cap = inp.tariff, inp.monthly_peak_kw

    rule_sol = solve_rule(problem, tariff, cap)
    rule_cost = day_cost_won(curve_of(problem, rule_sol), tariff, cap)
    sol, method, status = rule_sol, SolveMethod.RULE, "RULE"

    if use_milp:
        try:
            from .milp import solve_milp

            milp_sol, status_name = solve_milp(
                problem, tariff, cap, inp.constraints.solver_time_limit_s, hint=rule_sol
            )
        except ImportError:
            milp_sol, status_name = None, "SOLVER_UNAVAILABLE"
        if milp_sol is not None and day_cost_won(curve_of(problem, milp_sol), tariff, cap) <= rule_cost + 1e-6:
            sol, method, status = milp_sol, SolveMethod.MILP, status_name
        else:
            status = f"RULE ({status_name})"

    expected = curve_of(problem, sol)
    baseline = baseline_curve_of(problem)
    peak = peak_slots(tariff)

    schedule = [
        PlugItem(
            reefer_id=rc.reefer.reefer_id,
            arrival_slot=rc.arrival,
            plug_slot=rc.options[k].plug_slot,
            delay_minutes=max(0, rc.options[k].plug_slot - rc.arrival) * SLOT_MINUTES,
            precool=rc.options[k].precool,
        )
        for rc, k in zip(problem.reefers, sol.reefer_pick)
    ]
    charge = [
        ChargeItem(truck_id=tc.truck.truck_id, slot=s)
        for tc, slots in zip(problem.trucks, sol.truck_slots)
        for s in sorted([*tc.fixed_slots, *slots])
    ]

    summary = OptimizeSummary(
        baseline_cost_won=int(round(day_cost_won(baseline, tariff, cap))),
        expected_cost_won=int(round(day_cost_won(expected, tariff, cap))),
        baseline_peak_kw=round(float(baseline[peak.start : peak.stop].max()), 3),
        expected_peak_kw=round(float(expected[peak.start : peak.stop].max()), 3),
        shifted_kwh=round(peak_energy_kwh(baseline, tariff) - peak_energy_kwh(expected, tariff), 3),
        solver_status=status,
    )

    return OptimizeOutput(
        schedule=schedule,
        charge=charge,
        method=method,
        expected_curve=round_curve(expected),
        reasons=build_reasons(problem, sol, tariff, inp.constraints, cap),
        summary=summary,
    )
