"""
순서표 최적화 (AI-04) — 혼합정수계획.

OR-Tools CP-SAT 으로 푼다. CP-SAT 은 정수 선형 모델을 받는 솔버라, 아래 식을
그대로 정수 계수로 바꿔 넣는다(전력 0.1 kW 단위).

결정 변수
    x[r,o] ∈ {0,1}   컨테이너 r 이 선택지 o 를 고르면 1   (Σ_o x[r,o] = 1)
    y[k,s] ∈ {0,1}   트랙터 k 가 슬롯 s 에 충전하면 1     (Σ_s y[k,s] = 필요 칸 수)
    E ≥ 0            당일 최대 전력이 이번 달 최대 전력을 넘는 양

전력
    L(t) = 기타 부하(t) + Σ_r Σ_o x[r,o]·P_ro(t) + Σ_k Σ_s y[k,s]·C_k·[s = t]

목적함수 (하루 비용, 원)
    min  Σ_t L(t) × 0.25h × 요금(t)  +  E × 기본요금 단가
    s.t. E ≥ L(t) − 이번 달 최대 전력   (모든 t)

모델 크기를 줄이기 위해 각 컨테이너의 첫 선택지(options[0])를 상수로 두고,
나머지 선택지는 ‘첫 선택지와의 차이’ 만 변수에 곱한다 — 차이는 도착~보상 끝 몇 칸에만 생긴다.
"""

from __future__ import annotations

import numpy as np

from ..contracts import Tariff
from ..cost import price_by_slot
from ..timeslots import SLOTS_PER_DAY
from .choices import Problem, Solution

# 전력 정수화 배율: 1 단위 = 0.1 kW
SCALE = 10
# 목적함수 정수화: 0.25h × (1/SCALE) × OBJ_MUL = 1 이 되도록 → 계수가 ‘요금(원/kWh)’ 정수 그대로
OBJ_MUL = 40


def solve_milp(
    problem: Problem,
    tariff: Tariff,
    monthly_peak_kw: float,
    time_limit_s: float,
    hint: Solution | None = None,
    workers: int = 8,
) -> tuple[Solution | None, str]:
    """
    Returns:
        (해, 상태 문자열). 제한 시간 안에 가능한 해가 없으면 (None, 상태).
    """
    from ortools.sat.python import cp_model  # 무거운 import 는 실제로 풀 때만

    price = np.rint(price_by_slot(tariff)).astype(int)
    demand = int(round(tariff.demand_won_per_kw))
    m = cp_model.CpModel()

    # L(t) 의 상수부와 변수항
    const = problem.base.copy()
    terms: list[list[tuple[object, int]]] = [[] for _ in range(SLOTS_PER_DAY)]
    obj_terms: list[tuple[object, int]] = []

    # ── 컨테이너 ──
    x_vars: list[list[object | None]] = []
    for i, rc in enumerate(problem.reefers):
        ref = rc.options[0].profile
        const += ref
        row: list[object | None] = [None]
        if len(rc.options) > 1:
            choose = []
            for k in range(1, len(rc.options)):
                v = m.NewBoolVar(f"x_{i}_{k}")
                choose.append(v)
                row.append(v)
                diff = np.rint((rc.options[k].profile - ref) * SCALE).astype(int)
                nz = np.nonzero(diff)[0]
                for t in nz:
                    terms[t].append((v, int(diff[t])))
                # 목적함수 계수: 이 선택지로 바꿨을 때 전력량 요금 변화
                #   + 미세 벌점(대기 칸 수 + 사전 냉각 1) — 비용이 같으면 ‘안 바꾸는’ 쪽을 고르게 해서
                #     절감 없는 조정이 순서표에 섞이지 않게 한다. 1 단위 = 0.025원이라 비용 순위에는 영향 없음
                opt = rc.options[k]
                nudge = (opt.plug_slot - rc.options[0].plug_slot) + (1 if opt.precool else 0)
                obj_terms.append((v, int(np.dot(diff[nz], price[nz])) + nudge))
            # options[0] 은 ‘아무것도 안 고름’ 으로 표현 → 최대 1개만
            m.AddAtMostOne(choose)
        x_vars.append(row)

    # ── 트랙터 ──
    y_vars: list[dict[int, object]] = []
    for j, tc in enumerate(problem.trucks):
        kw10 = int(round(tc.kw * SCALE))
        for s in tc.fixed_slots:
            const[s] += tc.kw
        row_y: dict[int, object] = {}
        for s in tc.allowed:
            v = m.NewBoolVar(f"y_{j}_{s}")
            row_y[s] = v
            terms[s].append((v, kw10))
            obj_terms.append((v, int(price[s]) * kw10))
        m.Add(sum(row_y.values()) == tc.need)
        y_vars.append(row_y)

    # ── 최대 전력 초과분 E ──
    const10 = np.rint(const * SCALE).astype(int)
    cap10 = int(round(monthly_peak_kw * SCALE))
    upper = int(const10.max()) + sum(abs(c) for t in terms for _, c in t)  # 느슨한 상한
    excess = m.NewIntVar(0, max(0, upper), "excess")
    for t in range(SLOTS_PER_DAY):
        expr = sum(v * c for v, c in terms[t]) + int(const10[t])
        m.Add(excess >= expr - cap10)

    # 목적함수 (상수항은 해에 영향이 없어 뺀다)
    # 기본요금: E[0.1kW] × 단가[원/kW] × 0.1 × OBJ_MUL  = E × 단가 × 4
    m.Minimize(sum(v * c for v, c in obj_terms) + excess * demand * (OBJ_MUL // SCALE))

    # ── 초기해 ──
    if hint is not None:
        for i, row in enumerate(x_vars):
            for k, v in enumerate(row):
                if v is not None:
                    m.AddHint(v, 1 if hint.reefer_pick[i] == k else 0)
        for j, row_y in enumerate(y_vars):
            picked = set(hint.truck_slots[j])
            for s, v in row_y.items():
                m.AddHint(v, 1 if s in picked else 0)

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(time_limit_s)
    solver.parameters.num_search_workers = workers
    solver.parameters.random_seed = 20261210
    status = solver.Solve(m)
    status_name = solver.StatusName(status)

    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return None, status_name

    pick: list[int] = []
    for row in x_vars:
        chosen = 0
        for k, v in enumerate(row):
            if v is not None and solver.Value(v):
                chosen = k
                break
        pick.append(chosen)
    slots = [sorted(s for s, v in row_y.items() if solver.Value(v)) for row_y in y_vars]
    return Solution(reefer_pick=pick, truck_slots=slots), status_name
