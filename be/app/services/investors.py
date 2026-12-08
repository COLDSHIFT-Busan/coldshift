"""
청약 · 보유 자격 (BE-11) · 투자자 조회 (IV-01 ~ 06).

보유 자격 목록
    모의 본인 확인을 마친 지갑만 등록한다. 온체인에서는 Transfer Hook 이 같은 목록을 검사한다(TK-02 · 03).

청약 검사 순서 — 앞에서 걸리면 그 사유로 거절
    ① 본인 확인   ② 계정 동결   ③ 남은 수량   ④ 연간 한도(일반투자자 1억 원, IV-03)
거절도 기록으로 남겨 화면에서 사유를 보여 준다.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import HTTPException, status

from coldshift_ai.timeslots import KST

from .. import config
from ..models import (
    AuditEntry,
    Distribution,
    Investor,
    Portfolio,
    Product,
    SubscriptionRequest,
    SubscriptionResult,
)
from ..store import Store

PRODUCT_ID = "CS-T-DEMO-01"
PRODUCT_NAME = "COLDSHIFT 가상 터미널 설비 묶음 #1"
FACILITIES = ["리퍼 전력 제어 장치 (냉동 플러그 2,289구)", "야드트랙터 충전 일정 제어", "계량 · 기록 장치"]


def _now() -> datetime:
    return datetime.now(KST)


# ──────────────────────────────────────────────────────────────────────
# 본인 확인 · 동결
# ──────────────────────────────────────────────────────────────────────


def kyc_mock(store: Store, wallet: str) -> Investor:
    """모의 본인 확인 → 보유 자격 목록 등록. 실명 등은 받지도 저장하지도 않는다."""
    with store.lock:
        inv = store.investors.get(wallet) or Investor(wallet=wallet, kyc_verified=False)
        if not inv.kyc_verified:
            inv.kyc_verified, inv.kyc_at = True, _now()
            store.log(AuditEntry(at=inv.kyc_at, actor=f"investor:{wallet}", action="kyc.mock", target=wallet,
                                 after={"kyc_verified": True}))
        store.investors[wallet] = inv
        return inv


def get_investor(store: Store, wallet: str) -> Investor:
    return store.investors.get(wallet) or Investor(wallet=wallet, kyc_verified=False)


def set_frozen(store: Store, wallet: str, frozen: bool, actor: str) -> Investor:
    """계정 동결 · 해제 (TK-05). 온체인 freeze 는 chain 스크립트가 같은 목록으로 실행한다."""
    with store.lock:
        inv = store.investors.get(wallet)
        if inv is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"등록되지 않은 지갑: {wallet}")
        before = inv.frozen
        inv.frozen = frozen
        store.log(AuditEntry(at=_now(), actor=actor, action="account.freeze" if frozen else "account.unfreeze",
                             target=wallet, before={"frozen": before}, after={"frozen": frozen}))
        return inv


# ──────────────────────────────────────────────────────────────────────
# 상품 · 청약
# ──────────────────────────────────────────────────────────────────────


def tokens_sold(store: Store) -> int:
    return sum(i.tokens for i in store.investors.values())


def product(store: Store) -> Product:
    confirmed = store.confirmed_settlements()
    last = confirmed[-1] if confirmed else None
    return Product(
        product_id=PRODUCT_ID,
        name=PRODUCT_NAME,
        mint=store.settings.get("mint"),  # type: ignore[arg-type]  # chain 발행 뒤 채움
        facilities=FACILITIES,
        token_supply=config.TOKEN_SUPPLY,
        token_price_won=config.TOKEN_PRICE_WON,
        tokens_available=config.TOKEN_SUPPLY - tokens_sold(store),
        last_month=last.month if last else None,
        last_month_yield_pct=round(last.allocation.per_token_won / config.TOKEN_PRICE_WON * 100, 3) if last else None,
        shifted_kwh_total=round(sum(s.peak_shifted_kwh for s in confirmed), 1),
        contract_url=None,
        methodology_url="/docs/methodology",
    )


def subscribe(store: Store, wallet: str, req: SubscriptionRequest) -> SubscriptionResult:
    with store.lock:
        if req.product_id != PRODUCT_ID:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"상품이 없습니다: {req.product_id}")
        inv = get_investor(store, wallet)
        amount = req.quantity * config.TOKEN_PRICE_WON
        available = config.TOKEN_SUPPLY - tokens_sold(store)
        remaining_limit = config.ANNUAL_LIMIT_WON - inv.invested_this_year_won

        reason = None
        if not inv.kyc_verified:
            reason = "본인 확인을 마친 지갑만 청약할 수 있습니다"
        elif inv.frozen:
            reason = "동결된 계정입니다"
        elif req.quantity > available:
            reason = f"남은 수량({available:,}개)을 넘었습니다"
        elif amount > remaining_limit:
            reason = (f"연간 투자 한도 1억 원을 넘습니다 — 남은 한도 {max(0, remaining_limit):,}원, "
                      f"청약 금액 {amount:,}원")

        result = SubscriptionResult(
            subscription_id=f"SUB-{uuid.uuid4().hex[:10]}",
            wallet=wallet,
            product_id=req.product_id,
            quantity=req.quantity,
            amount_won=amount,
            status="rejected" if reason else "allocated",
            reason=reason,
            at=_now(),
        )
        if not reason:
            inv.tokens += req.quantity
            inv.invested_this_year_won += amount
            store.investors[wallet] = inv
        store.subscriptions.append(result)
        store.log(AuditEntry(at=result.at, actor=f"investor:{wallet}", action=f"subscription.{result.status}",
                             target=result.subscription_id, after=result.model_dump(mode="json")))
        return result


# ──────────────────────────────────────────────────────────────────────
# 보유 · 배분
# ──────────────────────────────────────────────────────────────────────


def distributions_of(store: Store, wallet: str) -> list[Distribution]:
    """지갑의 월별 배분. 같은 달이 정정돼 여러 버전이 확정됐으면 최신 확정 버전만 센다(이중 지급 방지).

    이전 버전의 배분 행은 지우지 않고(추가 전용) 집계에서만 뺀다.
    """
    latest: dict[str, int] = {}
    for d in store.distributions:
        latest[d.month] = max(latest.get(d.month, 0), d.settlement_version)
    return sorted((d for d in store.distributions if d.wallet == wallet and d.settlement_version == latest[d.month]),
                  key=lambda d: d.month)


def portfolio(store: Store, wallet: str) -> Portfolio:
    inv = get_investor(store, wallet)
    shifted_total = sum(s.peak_shifted_kwh for s in store.confirmed_settlements())
    return Portfolio(
        wallet=wallet,
        tokens=inv.tokens,
        invested_won=sum(s.amount_won for s in store.subscriptions if s.wallet == wallet and s.status == "allocated"),
        cumulative_distribution_won=sum(d.amount_won for d in distributions_of(store, wallet)),
        shifted_kwh_share=round(shifted_total * inv.tokens / config.TOKEN_SUPPLY, 1),
        frozen=inv.frozen,
    )
