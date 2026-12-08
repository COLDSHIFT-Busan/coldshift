"""
규칙 기반 순서표 — MILP 대체 경로이자 MILP 의 초기해.

AI 명세서 02 「대체 경로」: 정해진 시간 안에 해가 나오지 않으면 규칙 기반 결과를 내고
화면에 ‘규칙 기반’ 으로 표시한다.

규칙
    1. 트랙터: 충전 가능 칸 중 요금이 싸고 부하가 낮은 칸부터 필요한 만큼 채운다
    2. 컨테이너: 모두 ‘가장 이른 꽂기’ 에서 시작해, 대기 여유가 큰 화물부터 한 대씩
       하루 비용을 가장 많이 줄이는 선택지로 바꾼다 (passes 번 반복)
"""

from __future__ import annotations

import numpy as np

from ..contracts import Tariff
from ..cost import price_by_slot
from ..timeslots import SLOT_HOURS
from .choices import Problem, Solution, curve_of


def solve_rule(problem: Problem, tariff: Tariff, monthly_peak_kw: float, passes: int = 2) -> Solution:
    price = price_by_slot(tariff)
    demand = tariff.demand_won_per_kw

    sol = Solution(reefer_pick=[0] * len(problem.reefers), truck_slots=[[] for _ in problem.trucks])
    load = curve_of(problem, sol)

    # 1. 트랙터 — 한 칸씩 고르며 부하를 갱신해, 여러 대가 같은 칸에 몰리지 않게 한다
    for i, tc in enumerate(problem.trucks):
        chosen: list[int] = []
        for _ in range(tc.need):
            candidates = [s for s in tc.allowed if s not in chosen]
            best = min(candidates, key=lambda s: (price[s], load[s]))
            chosen.append(best)
            load[best] += tc.kw
        sol.truck_slots[i] = sorted(chosen)

    # 2. 컨테이너 — 대기 여유가 큰 순서
    order = sorted(
        (i for i, rc in enumerate(problem.reefers) if len(rc.options) > 1),
        key=lambda i: problem.reefers[i].max_wait,
        reverse=True,
    )

    def day_cost(curve: np.ndarray) -> float:
        return float(np.dot(curve, price) * SLOT_HOURS) + max(0.0, float(curve.max()) - monthly_peak_kw) * demand

    for _ in range(passes):
        improved = False
        for i in order:
            rc = problem.reefers[i]
            current = rc.options[sol.reefer_pick[i]].profile
            without = load - current
            best_k, best_cost = sol.reefer_pick[i], day_cost(load)
            for k, opt in enumerate(rc.options):
                c = day_cost(without + opt.profile)
                if c < best_cost - 1e-6:
                    best_k, best_cost = k, c
            if best_k != sol.reefer_pick[i]:
                sol.reefer_pick[i] = best_k
                load = without + rc.options[best_k].profile
                improved = True
        if not improved:
            break

    return sol
