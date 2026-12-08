"""
조정 사유 (AI-09) — 컨테이너 · 트랙터마다 ‘왜 옮겼는지’ 를 적는다.

S-02 순서표 화면에서 항목을 누르면 보여 주는 문장과 숫자다.
    constraint   걸린 제약 또는 조정 근거 (사람이 읽는 문장)
    shifted_kw   최대부하 시간 평균 전력이 기준선보다 얼마나 줄었는지(kW)
    saved_won    그 항목 하나만 바꿨을 때 전력량 요금 차이(원)

saved_won 은 항목별 전력량 요금 차이만 센다. 기본요금 절감은 여러 항목이 함께 만든 결과라
항목 하나에 나눠 붙일 수 없으므로 요약(summary)에서만 보여 준다.
"""

from __future__ import annotations

import numpy as np

from ..contracts import CargoClass, Constraints, Reason, Tariff
from ..cost import energy_cost_won, peak_slots
from ..timeslots import SLOT_MINUTES, slot_to_time
from .choices import Problem, Solution

_CARGO_NAME = {
    CargoClass.FROZEN: "냉동",
    CargoClass.CHILLED: "냉장",
    CargoClass.TROPICAL: "열대",
}


def _peak_mean(profile: np.ndarray, tariff: Tariff) -> float:
    rng = peak_slots(tariff)
    return float(profile[rng.start : rng.stop].mean())


def _hhmm(slot: int) -> str:
    return slot_to_time(slot).strftime("%H:%M")


def _ranges(slots: list[int]) -> str:
    """연속 슬롯을 ‘09:00~10:30’ 꼴로 묶는다."""
    if not slots:
        return "-"
    slots = sorted(slots)
    parts: list[str] = []
    start = prev = slots[0]
    for s in slots[1:] + [None]:  # type: ignore[list-item]
        if s is not None and s == prev + 1:
            prev = s
            continue
        end_min = (prev + 1) * SLOT_MINUTES
        parts.append(f"{_hhmm(start)}~{end_min // 60:02d}:{end_min % 60:02d}")
        if s is not None:
            start = prev = s
    return ", ".join(parts)


def build_reasons(
    problem: Problem, sol: Solution, tariff: Tariff, c: Constraints, monthly_peak_kw: float
) -> list[Reason]:
    reasons: list[Reason] = []

    for rc, k in zip(problem.reefers, sol.reefer_pick):
        opt = rc.options[k]
        if opt.plug_slot == rc.arrival and not opt.precool:
            continue  # 바꾸지 않은 컨테이너
        r = rc.reefer
        label = f"{_CARGO_NAME[r.cargo_class]} {r.set_temp_c:+.0f}°C ±{r.tolerance_c:g}°C"
        delay_min = (opt.plug_slot - rc.arrival) * SLOT_MINUTES

        if opt.precool:
            text = (
                f"{label} · 허용 범위에서 {c.precool_margin_c:g}°C 여유를 남기고 17시에 미리 냉각 → "
                f"18시부터 {rc.coast * SLOT_MINUTES}분 감속 운전"
            )
            action = "precool"
        else:
            text = (
                f"{label} · 대기 상한 {rc.max_wait * SLOT_MINUTES}분 중 {delay_min}분 사용 → "
                f"{_hhmm(rc.arrival)} 도착, {_hhmm(opt.plug_slot)} 꽂기"
            )
            action = "delay"

        if opt.precool and delay_min > 0:
            text += f" (꽂기 {delay_min}분 미룸)"

        shifted = round(_peak_mean(rc.baseline, tariff) - _peak_mean(opt.profile, tariff), 3)
        saved = int(round(energy_cost_won(rc.baseline, tariff) - energy_cost_won(opt.profile, tariff)))
        if shifted <= 0 and saved <= 0:
            # 전력량 요금은 같지만, 같은 시각에 몰린 부하를 흩어 월 최대 전력 초과를 막은 조정
            text += f" · 이번 달 최대 전력 {monthly_peak_kw:,.0f} kW 초과를 막기 위한 분산"

        reasons.append(
            Reason(target_id=r.reefer_id, action=action, constraint=text, shifted_kw=shifted, saved_won=saved)
        )

    for tc, slots in zip(problem.trucks, sol.truck_slots):
        chosen = sorted([*tc.fixed_slots, *slots])
        if chosen == sorted(tc.baseline_slots):
            continue
        base = np.zeros(len(problem.base))
        new = np.zeros(len(problem.base))
        base[tc.baseline_slots] = tc.kw
        new[chosen] = tc.kw
        t = tc.truck
        reasons.append(
            Reason(
                target_id=t.truck_id,
                action="charge_shift",
                constraint=(
                    f"{_hhmm(t.work_start_slot)} 투입 전 {t.soc_required:.0%} 충전 완료 조건 · "
                    f"{_ranges(tc.baseline_slots)} → {_ranges(chosen)} 충전"
                ),
                shifted_kw=round(_peak_mean(base, tariff) - _peak_mean(new, tariff), 3),
                saved_won=int(round(energy_cost_won(base, tariff) - energy_cost_won(new, tariff))),
            )
        )

    reasons.sort(key=lambda x: x.saved_won, reverse=True)
    return reasons
