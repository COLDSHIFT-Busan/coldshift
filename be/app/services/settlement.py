"""
정산 엔진 (BE-06) · 원본 고정 · 해시 (BE-07) · 월 정산 확정 (AD-04).

월 절감액 (SV-03)
    최대부하 시간 사용량 감소분 × 최대부하 요금                       peak_energy_won
  + 다른 시간대로 옮긴 사용량 × 그 시간대 요금 (차감, 보통 음수)        shifted_energy_cost_won
  + (기준선 월 최대 전력 − 실측 월 최대 전력) × 기본요금 단가            demand_won
  + 수요반응 보상금 (시연판 0)                                        dr_won

  옮긴 사용량은 사라지지 않고 다른 시간에 쓰이므로, 그 비용을 빼야 ‘실제로 아낀 돈’ 이 된다.
  명세서 SV-03 식의 두 항을 그대로 두고 차감 항을 하나 더 밝혀 적은 것이다.

배분 순서 (IV-05)
    절감 + 보상 → 운영비 → 남은 금액을 운영사 몫 · 투자자 몫으로 → 투자자 몫을 토큰 수대로

원본 고정
    기준선 · 실측 · 절감액 · 배분을 정규화 JSON 으로 만들어 그 바이트를 그대로 파일로 저장한다.
    파일 바이트의 SHA-256 = original_hash 이므로, 검증 화면(FE-11)에서 파일을 끌어 놓아
    브라우저가 계산한 해시와 바로 비교할 수 있다.

원본 v2 에서 더한 두 가지
    baseline.input_merkle_root  일별 기준선 입력 해시 30개를 머클 트리로 묶은 루트.
                                체인 Memo 에는 이 루트만 올리고, 하루치 포함 여부는 형제 해시 5개로 증명한다.
    prev_hash                   바로 앞에 만든 정산 원본(같은 달 이전 버전 또는 이전 달)의 해시.
                                정산끼리 사슬로 이어져, 중간 기록을 빼거나 바꾸면 뒤 기록과 어긋난다.

배분 중복 차단
    같은 (월 · 버전 · 지갑) 배분은 한 번만 만든다. DB 도 같은 묶음을 기본키로 막는다(0001_init.sql).
    체인 송금은 「배분 기록을 먼저 남기고 → 송금」 순서로 하고, 이미 기록된 묶음은 다시 보내지 않는다.
"""

from __future__ import annotations

import calendar
import os
import random
from dataclasses import dataclass
from datetime import date, datetime

import numpy as np
from fastapi import HTTPException, status

from coldshift_ai import baseline, forecast, optimize
from coldshift_ai.contracts import Tariff
from coldshift_ai.cost import peak_slots, price_by_slot
from coldshift_ai.hashing import canonical_json, merkle_root, sha256_hex
from coldshift_ai.timeslots import KST, SLOT_HOURS

from .. import config
from ..events import broker
from ..models import Allocation, AuditEntry, Distribution, SavingBreakdown, SettlementRecord
from ..sim import DEFAULT_SEED, build_scenario
from ..store import Store
from .chain import build_memo, verify_memo_tx

SCHEMA = "coldshift.settlement.v2"  # v2: 머클 루트 · prev_hash 추가


def _now() -> datetime:
    return datetime.now(KST)


# ──────────────────────────────────────────────────────────────────────
# 한 달 시뮬레이션 — 실측 계량 연동 전 (SV-02 시연판)
# ──────────────────────────────────────────────────────────────────────


@dataclass
class DayResult:
    day: date
    baseline: np.ndarray       # 96칸 kW
    actual: np.ndarray         # 96칸 kW (시뮬레이션 실측)
    input_hash: str
    formula: str
    params: dict
    tariff: Tariff
    terminal_id: str


_month_cache: dict[str, list[DayResult]] = {}


def simulate_month(month: str) -> list[DayResult]:
    """
    month(YYYY-MM)의 날마다 가상 터미널 → 예측 → 기준선 → 순서표(규칙 기반)를 돌리고,
    순서표 곡선에 ±METER_NOISE 잡음을 더해 ‘실측’ 으로 쓴다.

    날마다 시드를 바꿔 컨테이너 구성이 달라지게 한다. 같은 달은 항상 같은 결과다.
    """
    if month in _month_cache:
        return _month_cache[month]
    y, m = map(int, month.split("-"))
    days = calendar.monthrange(y, m)[1]
    out: list[DayResult] = []
    for d in range(1, days + 1):
        day = date(y, m, d)
        s = build_scenario(day, seed=DEFAULT_SEED + day.toordinal())
        f = forecast(s.to_forecast_input())
        b = baseline(s.to_baseline_input(f))
        o = optimize(s.to_optimize_input(f), use_milp=False)  # 한 달 30회 — 속도를 위해 규칙 기반

        rng = random.Random(day.toordinal())
        noise = np.array([1 + rng.uniform(-config.METER_NOISE, config.METER_NOISE) for _ in o.expected_curve])
        actual = np.round(np.array(o.expected_curve) * noise, 3)

        out.append(DayResult(day, np.array(b.baseline_curve), actual, b.input_hash, b.formula, b.params,
                             s.tariff, s.terminal.terminal_id))
    _month_cache[month] = out
    return out


# ──────────────────────────────────────────────────────────────────────
# 절감액 · 배분 계산
# ──────────────────────────────────────────────────────────────────────


def compute_saving(days: list[DayResult]) -> SavingBreakdown:
    tariff = days[0].tariff
    price = price_by_slot(tariff)
    peak = peak_slots(tariff)
    in_peak = np.zeros(len(price), dtype=bool)
    in_peak[peak.start : peak.stop] = True

    peak_won = 0.0
    shifted_won = 0.0
    for d in days:
        delta_kwh = (d.baseline - d.actual) * SLOT_HOURS  # 양수 = 줄인 사용량
        peak_won += float(np.dot(delta_kwh[in_peak], price[in_peak]))
        shifted_won += float(np.dot(delta_kwh[~in_peak], price[~in_peak]))

    base_max = max(float(d.baseline.max()) for d in days)
    act_max = max(float(d.actual.max()) for d in days)
    demand_won = max(0.0, base_max - act_max) * tariff.demand_won_per_kw

    peak_i, shifted_i, demand_i = int(round(peak_won)), int(round(shifted_won)), int(round(demand_won))
    return SavingBreakdown(
        peak_energy_won=peak_i,
        shifted_energy_cost_won=shifted_i,
        demand_won=demand_i,
        dr_won=0,
        total_won=peak_i + shifted_i + demand_i,
    )


def compute_allocation(gross_won: int, investor_share: float, opex_ratio: float) -> Allocation:
    """배분 순서대로 나눈다. 원 미만은 내림하고, 끝전은 운영사 몫에 남긴다."""
    gross = max(0, gross_won)
    opex = int(gross * opex_ratio)
    remaining = gross - opex
    investor = int(remaining * investor_share)
    operator = remaining - investor
    return Allocation(
        gross_won=gross,
        opex_won=opex,
        operator_won=operator,
        investor_won=investor,
        investor_share=investor_share,
        opex_ratio=opex_ratio,
        per_token_won=investor // config.TOKEN_SUPPLY,
    )


# ──────────────────────────────────────────────────────────────────────
# 정산 생성 · 원본 고정
# ──────────────────────────────────────────────────────────────────────


def build_settlement(store: Store, month: str) -> SettlementRecord:
    """month 의 정산 초안(draft)을 새 버전으로 만든다. 원본 파일과 해시를 함께 고정한다."""
    days = simulate_month(month)
    saving = compute_saving(days)
    share = store.settings.get("investor_share", config.INVESTOR_SHARE)
    opex = store.settings.get("opex_ratio", config.OPEX_RATIO)
    alloc = compute_allocation(saving.total_won, share, opex)

    prev = store.latest_settlement(month)
    version = prev.version + 1 if prev else 1
    # 정산 사슬 — 월과 상관없이 가장 마지막에 만든 정산 원본을 가리킨다(첫 정산은 None)
    last = store.last_built_settlement()
    prev_hash = last.original_hash if last else None
    input_hashes = [d.input_hash for d in days]
    input_root = merkle_root(input_hashes)
    tariff = days[0].tariff
    peak = peak_slots(tariff)

    def r3(a: np.ndarray) -> list[float]:
        return [round(float(x), 3) for x in a]

    # ── 해시 대상 원본 ──
    original = {
        "schema": SCHEMA,
        "month": month,
        "version": version,
        "prev_hash": prev_hash,
        "terminal_id": days[0].terminal_id,
        "tariff": tariff.model_dump(mode="json"),
        "baseline": {
            "rule": "plug_on_arrival",
            "formula": days[0].formula,
            "params": days[0].params,
            "input_merkle_root": input_root,
            "daily": [{"date": d.day.isoformat(), "input_hash": d.input_hash, "kw_15m": r3(d.baseline)} for d in days],
        },
        "actual": {
            "source": "simulation",
            "daily": [{"date": d.day.isoformat(), "kw_15m": r3(d.actual)} for d in days],
        },
        "saving": saving.model_dump(),
        "allocation": alloc.model_dump(),
    }
    text = canonical_json(original)
    digest = sha256_hex(original)

    os.makedirs(config.RECORDS_DIR, exist_ok=True)
    path = os.path.join(config.RECORDS_DIR, f"settlement_{month}_v{version}.json")
    # 정규화 문자열 그대로 저장 — 파일 바이트 해시 == original_hash
    with open(path, "w", encoding="utf-8", newline="") as fp:
        fp.write(text)

    daily = []
    for d in days:
        b_kwh = float(d.baseline.sum() * SLOT_HOURS)
        a_kwh = float(d.actual.sum() * SLOT_HOURS)
        p_shift = float((d.baseline[peak.start:peak.stop] - d.actual[peak.start:peak.stop]).sum() * SLOT_HOURS)
        daily.append({"date": d.day.isoformat(), "baseline_kwh": round(b_kwh, 1), "actual_kwh": round(a_kwh, 1),
                      "peak_shifted_kwh": round(p_shift, 1)})

    rec = SettlementRecord(
        month=month,
        version=version,
        status="draft",
        created_at=_now(),
        days=len(days),
        baseline_kwh=round(sum(x["baseline_kwh"] for x in daily), 1),
        actual_kwh=round(sum(x["actual_kwh"] for x in daily), 1),
        baseline_peak_kw=round(max(float(d.baseline.max()) for d in days), 3),
        actual_peak_kw=round(max(float(d.actual.max()) for d in days), 3),
        peak_shifted_kwh=round(sum(x["peak_shifted_kwh"] for x in daily), 1),
        saving=saving,
        allocation=alloc,
        baseline_formula=days[0].formula,
        baseline_params=days[0].params,
        baseline_input_hashes=input_hashes,
        baseline_merkle_root=input_root,
        prev_hash=prev_hash,
        original_hash=digest,
        original_path=path,
        daily=daily,
        assumptions=config.SETTLEMENT_ASSUMPTIONS,
    )
    store.add_settlement(rec)
    store.log(AuditEntry(at=_now(), actor="system", action="settlement.build", target=f"{month}-v{version}",
                         after={"total_won": saving.total_won, "hash": digest, "merkle_root": input_root,
                                "prev_hash": prev_hash}))
    return rec


def confirm_settlement(store: Store, month: str, actor: str) -> SettlementRecord:
    """
    월 정산 확정 (AD-04).

    최신 초안을 확정하고, 그 시점 보유량으로 투자자 배분 내역을 스냅샷한다(TK-04).
    체인 기록(Memo 해시 · 배분 트랜잭션)은 chain 스크립트가 tx 서명을 붙인다.
    """
    with store.lock:
        rec = store.latest_settlement(month)
        if rec is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"정산이 없습니다: {month}")
        if rec.status == "confirmed":
            raise HTTPException(status.HTTP_409_CONFLICT, "이미 확정된 정산입니다. 정정은 새 버전으로 만들어 주세요")

        rec.status = "confirmed"
        rec.confirmed_at = _now()

        # 이미 만든 (월 · 버전 · 지갑) 배분은 건너뛴다 — 확정이 두 번 불려도 두 번 지급되지 않게
        done = {(d.month, d.settlement_version, d.wallet) for d in store.distributions}
        for inv in store.investors.values():
            if inv.tokens <= 0 or (month, rec.version, inv.wallet) in done:
                continue
            store.distributions.append(Distribution(
                month=month,
                wallet=inv.wallet,
                tokens_held=inv.tokens,
                amount_won=rec.allocation.per_token_won * inv.tokens,
                settlement_version=rec.version,
                original_hash=rec.original_hash,
                tx_signature=rec.tx_signature,
            ))

        store.log(AuditEntry(at=_now(), actor=actor, action="settlement.confirm", target=f"{month}-v{rec.version}",
                             after={"hash": rec.original_hash, "investor_won": rec.allocation.investor_won}))

    broker.publish("settlement_confirmed", {"month": month, "version": rec.version, "hash": rec.original_hash})
    return rec


def attach_tx(store: Store, month: str, signature: str, actor: str) -> SettlementRecord:
    """
    체인 스크립트가 Memo 기록 뒤 tx 서명을 붙인다 (BE-10). 서명은 한 번만 붙일 수 있다.

    넘겨받은 서명을 그대로 믿지 않는다 — config.VERIFY_TX 가 켜져 있으면 체인에서 트랜잭션을 직접 읽어
    finalized 여부와 Memo 본문(월 · 버전 · 원본 지문 · 머클 루트)을 확인한 뒤에만 붙인다(services/chain.py).
    """
    rec = store.latest_settlement(month)
    if rec is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"정산이 없습니다: {month}")
    if rec.status != "confirmed":
        raise HTTPException(status.HTTP_409_CONFLICT, "확정된 정산에만 체인 기록을 붙일 수 있습니다")
    slot = None
    if config.VERIFY_TX:
        # 네트워크 호출은 잠금 밖에서 — 다른 요청을 붙잡지 않도록
        slot = verify_memo_tx(signature, build_memo(rec.month, rec.version, rec.original_hash, rec.baseline_merkle_root))

    with store.lock:
        if store.latest_settlement(month) is not rec:
            raise HTTPException(status.HTTP_409_CONFLICT, "확인하는 사이 새 버전이 생겼습니다. 다시 기록하세요")
        if rec.tx_signature:
            raise HTTPException(status.HTTP_409_CONFLICT, "이미 tx 서명이 있습니다")
        rec.tx_signature = signature
        for dist in store.distributions:
            if dist.month == month and dist.settlement_version == rec.version:
                dist.tx_signature = signature
        store.log(AuditEntry(at=_now(), actor=actor, action="settlement.tx", target=f"{month}-v{rec.version}",
                             after={"tx": signature, "slot": slot, "verified": config.VERIFY_TX}))
    return rec
