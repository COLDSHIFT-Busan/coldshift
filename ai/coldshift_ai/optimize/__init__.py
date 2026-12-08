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
from .choices import Problem, Solution, baseline_curve_of, build_problem, curve_of
from .reasons import build_reasons
from .rule import solve_rule

__all__ = ["ModificationError", "apply_modifications", "assemble_output", "optimize"]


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

    return assemble_output(inp, problem, sol, method, status)


class ModificationError(ValueError):
    """담당자 수정안이 안전 원칙을 어길 때. message 를 그대로 화면에 보여 준다."""


def apply_modifications(
    inp: OptimizeInput, current: OptimizeOutput, changes: dict[str, tuple[int, bool]]
) -> OptimizeOutput:
    """
    담당자 수정(OP-05 ‘수정’) 반영.

    Args:
        current: 지금 순서표
        changes: {reefer_id: (꽂는 슬롯, 사전 냉각)}

    수정안도 optimize 와 같은 선택지 목록 안에서만 허용한다 — 대기 상한 · 민감 화물 · 온도 제약을
    넘는 수정은 ModificationError 로 거부된다. 반영 뒤 예상 곡선 · 사유 · 요약을 다시 계산한다.
    """
    problem = build_problem(inp)
    picked = {p.reefer_id: (p.plug_slot, p.precool) for p in current.schedule}
    picked.update(changes)

    picks: list[int] = []
    for rc in problem.reefers:
        want = picked.get(rc.reefer.reefer_id, (rc.options[0].plug_slot, False))
        idx = next(
            (i for i, o in enumerate(rc.options) if (o.plug_slot, o.precool) == want),
            None,
        )
        if idx is None:
            if rc.reefer.reefer_id in changes:
                r = rc.reefer
                limit = rc.max_wait * SLOT_MINUTES
                raise ModificationError(
                    f"{r.reefer_id}: 허용되지 않는 조정입니다 "
                    f"(도착 슬롯 {rc.arrival}, 대기 상한 {limit}분, 민감 화물 {'예' if r.sensitive else '아니오'})"
                )
            idx = 0  # 기존 해가 선택지 밖이면(계수 변경 등) 가장 이른 꽂기로 둔다
        picks.append(idx)

    by_truck: dict[str, list[int]] = {}
    for c in current.charge:
        by_truck.setdefault(c.truck_id, []).append(c.slot)
    truck_slots = [
        sorted(s for s in by_truck.get(tc.truck.truck_id, []) if s not in tc.fixed_slots) for tc in problem.trucks
    ]

    sol = Solution(reefer_pick=picks, truck_slots=truck_slots)
    return assemble_output(inp, problem, sol, current.method, "MODIFIED")


def assemble_output(
    inp: OptimizeInput, problem: Problem, sol: Solution, method: SolveMethod, status: str
) -> OptimizeOutput:
    """선택 결과 → OptimizeOutput (순서표 · 충전 칸 · 예상 곡선 · 사유 · 요약)."""
    tariff, cap = inp.tariff, inp.monthly_peak_kw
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
