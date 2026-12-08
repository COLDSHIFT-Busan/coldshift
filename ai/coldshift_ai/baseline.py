"""
baseline — 기준선 생성 (AI-03, SV-01).

‘조정하지 않았다면’ 쓸 전력 = 내려오는 대로 바로 꽂았을 때의 곡선.
정산 근거이므로 규칙 + 공개 계수로만 만들고, 산정식 · 계수 · 입력 해시를 함께 남겨
누구나 같은 입력으로 다시 계산해 대조할 수 있게 한다(S-05 · S-07).
"""

from __future__ import annotations

from .contracts import BaselineInput, BaselineOutput, BaselineRule
from .hashing import sha256_hex
from .power import eta_map, params_dict
from .simulate import plug_on_arrival, round_curve

FORMULA = (
    "기준선(t) = 리퍼 외 부하(t) + Σ_리퍼 P_r(t) + Σ_트랙터 C_k(t)\n"
    "  P_r(t) = (base_kw + kw_per_c × max(0, 외기온(t) − 설정 온도)) × 크기 계수"
    "  + 초기 냉각(꽂은 뒤 pulldown_slots 칸, pulldown_kw[등급])\n"
    "  꽂는 시각 = 야드 도착 시각 = 접안 + berth_setup_slots + 순번 ÷ discharge_per_slot (15분 칸)\n"
    "  C_k(t) = 작업 투입 직전 연속 충전, 칸당 (필요 충전량 ÷ 칸 수 ÷ 0.25h) kW"
)


def baseline_input_hash(inp: BaselineInput) -> str:
    """
    기준선 입력 해시.

    곡선에 영향을 주는 값만 담는다 — 규칙, 계수, 날짜, 배별 도착 시각, 리퍼 · 기온 · 트랙터 · 기타 부하.
    예측 근거(factors)나 오차 구간처럼 기준선에 쓰이지 않는 값은 빼서,
    설명 문구가 바뀌어도 해시가 흔들리지 않게 한다.
    """
    payload = {
        "rule": inp.rule.value,
        "params": params_dict(),
        "date": inp.forecast.date.isoformat(),
        "arrivals": {v.vessel_id: v.eta.isoformat() for v in inp.forecast.vessel_eta},
        "reefers": [r.model_dump(mode="json") for r in sorted(inp.reefers, key=lambda r: r.reefer_id)],
        "weather": [w.model_dump(mode="json") for w in sorted(inp.weather, key=lambda w: w.at)],
        "trucks": [t.model_dump(mode="json") for t in sorted(inp.trucks, key=lambda t: t.truck_id)],
        "base_load_kw": inp.base_load_kw,
    }
    return sha256_hex(payload)


def baseline(inp: BaselineInput) -> BaselineOutput:
    """기준선 곡선과 산정 기록."""
    if inp.rule is not BaselineRule.PLUG_ON_ARRIVAL:
        raise ValueError(f"지원하지 않는 기준선 규칙: {inp.rule}")

    sim = plug_on_arrival(
        day=inp.forecast.date,
        eta_by_vessel=eta_map(inp.forecast.vessel_eta),
        reefers=inp.reefers,
        weather=inp.weather,
        trucks=inp.trucks,
        base_load_kw=inp.base_load_kw,
    )
    return BaselineOutput(
        baseline_curve=round_curve(sim.total),
        rule=inp.rule,
        formula=FORMULA,
        input_hash=baseline_input_hash(inp),
        params=params_dict(),
    )
