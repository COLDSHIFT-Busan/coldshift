"""
투자자 API — S-06 투자자 앱.

    POST /kyc/mock          모의 본인 확인 → 보유 자격 등록 (IV-01)
    GET  /investors/me      보유 자격 상태
    GET  /products          상품 카드 (IV-02)
    POST /subscriptions     청약 (IV-03)
    GET  /portfolio         보유 현황 (IV-04)
    GET  /distributions     월별 배분 내역 · 근거 (IV-05 · 06)

모든 요청에 X-Role: investor, X-Wallet: <지갑 주소> 머리글이 필요하다(상품 조회는 지갑 없이 가능).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from ..deps import Actor, require, require_wallet
from ..models import Distribution, Investor, Portfolio, Product, Role, SubscriptionRequest, SubscriptionResult
from ..services import investors as svc
from ..store import Store, get_store

router = APIRouter(tags=["investor"])


@router.post("/kyc/mock", response_model=Investor)
def post_kyc(actor: Actor = Depends(require_wallet), store: Store = Depends(get_store)):
    return svc.kyc_mock(store, actor.wallet)  # type: ignore[arg-type]


@router.get("/investors/me", response_model=Investor)
def get_me(actor: Actor = Depends(require_wallet), store: Store = Depends(get_store)):
    return svc.get_investor(store, actor.wallet)  # type: ignore[arg-type]


@router.get("/products", response_model=list[Product])
def get_products(_: Actor = Depends(require(Role.INVESTOR)), store: Store = Depends(get_store)):
    return [svc.product(store)]


@router.post("/subscriptions", response_model=SubscriptionResult)
def post_subscription(body: SubscriptionRequest, actor: Actor = Depends(require_wallet),
                      store: Store = Depends(get_store)):
    """한도 · 자격 검사 결과를 그대로 돌려준다. 거절도 200 으로 내려 화면에서 사유를 보여 준다."""
    return svc.subscribe(store, actor.wallet, body)  # type: ignore[arg-type]


@router.get("/portfolio", response_model=Portfolio)
def get_portfolio(actor: Actor = Depends(require_wallet), store: Store = Depends(get_store)):
    return svc.portfolio(store, actor.wallet)  # type: ignore[arg-type]


@router.get("/distributions", response_model=list[Distribution])
def get_distributions(actor: Actor = Depends(require_wallet), store: Store = Depends(get_store)):
    return svc.distributions_of(store, actor.wallet)  # type: ignore[arg-type]
