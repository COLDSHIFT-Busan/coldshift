"""
순서표 선택지 생성 — 안전 원칙을 ‘선택지에서 아예 빼는’ 방식으로 강제한다.

컨테이너마다 가능한 (꽂는 슬롯, 사전 냉각 여부) 조합을 미리 만들고, 각 조합의 96칸 전력을
계산해 둔다. 최적화(MILP)와 규칙 기반은 이 목록 안에서만 고른다. 따라서
    · 대기 상한 · 온도 상한을 넘는 조합      → 선택지에 없음
    · 민감 화물                              → ‘도착 즉시 꽂기’ 하나뿐
    · 하루 안에 대기 보상을 끝내지 못하는 조합 → 선택지에 없음
이 되어, 목적함수 가중치와 무관하게 안전 원칙이 깨질 수 없다(AI 명세서 원칙).

부분 재계산(AI-05)
    fixed_until 이전에 이미 꽂은 컨테이너와 이미 지난 충전 칸은 기존 결정으로 고정한다.
    아직 꽂지 않은 컨테이너는 fixed_until 다음 칸부터만 꽂을 수 있다.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ..contracts import OptimizeInput, OptimizeOutput, Reefer, YardTruck
from ..power import (
    coast_slots,
    eta_map,
    max_wait_slots,
    precool_eligible,
    reefer_profile,
    slot_temps,
    steady_kw,
    truck_baseline_slots,
    truck_need,
    truck_window,
    yard_arrival_slots,
)
from ..timeslots import SLOTS_PER_DAY


@dataclass
class Option:
    """컨테이너 1대의 선택지 하나."""

    plug_slot: int
    precool: bool
    profile: np.ndarray  # 96칸 kW


@dataclass
class ReeferChoice:
    reefer: Reefer
    arrival: int                 # 예측 접안 기준 야드 도착 슬롯
    max_wait: int                # 허용 대기 칸 수 (안전 상한)
    coast: int                   # 사전 냉각 시 감속 칸 수 (0 = 불가)
    baseline: np.ndarray         # 기준선 프로파일 (도착 즉시 꽂기)
    options: list[Option]        # options[0] = 가장 이른 꽂기 · 사전 냉각 없음
    fixed: bool = False          # 부분 재계산에서 고정된 컨테이너


@dataclass
class TruckChoice:
    truck: YardTruck
    kw: float                    # 칸당 충전 전력
    need: int                    # 새로 골라야 할 충전 칸 수
    allowed: list[int]           # 고를 수 있는 슬롯
    fixed_slots: list[int] = field(default_factory=list)  # 이미 지난(고정된) 충전 칸
    baseline_slots: list[int] = field(default_factory=list)


@dataclass
class Problem:
    """최적화 문제 한 벌 — 규칙 기반과 MILP 가 같은 객체를 받는다."""

    base: np.ndarray
    reefers: list[ReeferChoice]
    trucks: list[TruckChoice]


def build_problem(inp: OptimizeInput) -> Problem:
    """OptimizeInput → 선택지 목록."""
    day = inp.forecast.date
    c = inp.constraints
    temps = slot_temps(inp.weather, day)

    arrivals = yard_arrival_slots(eta_map(inp.forecast.vessel_eta, "eta"), inp.reefers, day)
    if c.robust_to_eta_error:
        # 일찍 도착하면 그만큼 더 오래 기다리게 되므로, 그 칸 수를 대기 상한에서 미리 뺀다
        early_arr = yard_arrival_slots(eta_map(inp.forecast.vessel_eta, "eta_low"), inp.reefers, day)
    else:
        early_arr = arrivals

    prev_plug = _previous_plugs(inp.previous)
    fixed_until = inp.fixed_until

    reefer_choices: list[ReeferChoice] = []
    for r in inp.reefers:
        steady = steady_kw(r, temps)
        arrival = arrivals[r.reefer_id]
        early = max(0, arrival - early_arr[r.reefer_id])
        wait = max_wait_slots(r, c.max_wait_minutes, c.precool_margin_c, early)
        coast = coast_slots(r, c.precool_margin_c) if not r.sensitive else 0
        base_prof = reefer_profile(r, steady, arrival, arrival)
        assert base_prof is not None

        # ── 부분 재계산: 이미 꽂은 컨테이너는 기존 결정 그대로 ──
        prev = prev_plug.get(r.reefer_id)
        if fixed_until is not None and prev is not None and prev[0] <= fixed_until:
            p_plug, p_arrival, p_precool = prev
            prof = reefer_profile(r, steady, p_arrival, p_plug, coast if p_precool else 0)
            if prof is None:  # 계수 변경 등으로 재현이 안 되면 사전 냉각 없이 고정
                prof = reefer_profile(r, steady, p_arrival, p_plug)
            assert prof is not None
            reefer_choices.append(
                ReeferChoice(r, p_arrival, wait, coast, base_prof, [Option(p_plug, p_precool, prof)], fixed=True)
            )
            continue

        # ── 꽂을 수 있는 가장 이른 칸: 도착 칸, 재계산이면 fixed_until 다음 칸 ──
        earliest = arrival if fixed_until is None else min(SLOTS_PER_DAY - 1, max(arrival, fixed_until + 1))
        latest = max(earliest, arrival + wait)

        options: list[Option] = []
        for plug in range(earliest, min(latest, SLOTS_PER_DAY - 1) + 1):
            prof = reefer_profile(r, steady, arrival, plug)
            if prof is None:
                break  # 더 미루면 대기 보상을 하루 안에 못 끝낸다
            options.append(Option(plug, False, prof))
            if coast > 0 and precool_eligible(r, plug):
                pc = reefer_profile(r, steady, arrival, plug, coast)
                if pc is not None:
                    options.append(Option(plug, True, pc))

        if not options:
            # earliest 칸에서도 대기 보상이 넘치는 극단 상황 — 도착 칸에 꽂는 기준선으로 둔다
            options = [Option(arrival, False, base_prof)]

        reefer_choices.append(ReeferChoice(r, arrival, wait, coast, base_prof, options))

    truck_choices = [_truck_choice(t, inp.previous, fixed_until) for t in inp.trucks]

    base = np.array(inp.base_load_kw, dtype=float) if inp.base_load_kw is not None else np.zeros(SLOTS_PER_DAY)
    return Problem(base=base, reefers=reefer_choices, trucks=truck_choices)


def _previous_plugs(prev: OptimizeOutput | None) -> dict[str, tuple[int, int, bool]]:
    """기존 순서표 → {reefer_id: (꽂은 칸, 도착 칸, 사전 냉각)}."""
    if prev is None:
        return {}
    return {p.reefer_id: (p.plug_slot, p.arrival_slot, p.precool) for p in prev.schedule}


def _truck_choice(truck: YardTruck, prev: OptimizeOutput | None, fixed_until: int | None) -> TruckChoice:
    n, kw = truck_need(truck)
    baseline_slots = truck_baseline_slots(truck)

    done: list[int] = []
    floor = 0
    if fixed_until is not None and prev is not None:
        done = sorted(c.slot for c in prev.charge if c.truck_id == truck.truck_id and c.slot <= fixed_until)
        floor = fixed_until + 1
    need = max(0, n - len(done))

    # 기본은 9~15시 창. 재계산이 15시 넘어 들어와 창이 모자라면 투입 직전까지 넓힌다
    allowed = [s for s in truck_window(truck) if s >= floor]
    if len(allowed) < need:
        extra = [s for s in range(floor, truck.work_start_slot) if s not in allowed]
        allowed = sorted(allowed + extra)
    # 그래도 모자라면 가능한 칸을 모두 쓴다 (투입 시각 부족분은 BE 가 경고)
    need = min(need, len(allowed))
    return TruckChoice(truck, kw, need, allowed, done, baseline_slots)


# ──────────────────────────────────────────────────────────────────────
# 곡선 · 해 표현
# ──────────────────────────────────────────────────────────────────────


@dataclass
class Solution:
    """선택 결과: 컨테이너별 선택지 번호, 트랙터별 새로 고른 충전 칸."""

    reefer_pick: list[int]               # Problem.reefers 와 같은 순서, options 인덱스
    truck_slots: list[list[int]]         # Problem.trucks 와 같은 순서


def curve_of(problem: Problem, sol: Solution) -> np.ndarray:
    """해 → 96칸 예상 전력(kW)."""
    total = problem.base.copy()
    for rc, k in zip(problem.reefers, sol.reefer_pick):
        total += rc.options[k].profile
    for tc, slots in zip(problem.trucks, sol.truck_slots):
        for s in [*tc.fixed_slots, *slots]:
            total[s] += tc.kw
    return total


def baseline_curve_of(problem: Problem) -> np.ndarray:
    """조정하지 않았을 때(도착 즉시 꽂기 · 작업 직전 충전)의 96칸 전력(kW)."""
    total = problem.base.copy()
    for rc in problem.reefers:
        total += rc.baseline
    for tc in problem.trucks:
        for s in tc.baseline_slots:
            total[s] += tc.kw
    return total
