"""
시연 초기화 — 본선 3분 데모를 같은 상태에서 몇 번이고 다시 시작하기 위한 기능.

reset() 이 만드는 상태
    1. 내일(DEMO_DAY) 예측 · 기준선 · 추천 순서표 v1          → S-01 · S-02
    2. 가상 투자자 6명 청약 (보유 자격 등록 → 청약)             → 토큰 보유 분포
    3. 시연자 지갑(있으면) 본인 확인 + 1,000개 청약             → S-06 에서 내 배분이 보이게
    4. 지난달(DEMO_SETTLED_MONTH) 정산 생성 · 확정              → S-05 · S-07, 배분 스냅샷
    5. chain/deployments/devnet.json 의 mint 주소 · Memo tx 서명 다시 붙이기 (지문이 같을 때만)

가상 투자자 지갑은 실제 주소가 아닌 ‘DEMO-’ 접두어 문자열로 구분한다.
"""

from __future__ import annotations

from .. import config
from ..events import broker
from ..models import SubscriptionRequest
from ..store import Store, reset_store
from .investors import PRODUCT_ID, kyc_mock, subscribe
from .schedules import recalc, run_daily
from .chain import apply_deployment
from .settlement import build_settlement, confirm_settlement

# 가상 투자자 6명 × 9,000개 (1인 연간 한도 1억 원 = 10,000개 안쪽)
DEMO_INVESTORS = [f"DEMO-INVESTOR-{i:02d}" for i in range(1, 7)]
DEMO_INVESTOR_TOKENS = 9_000
PRESENTER_TOKENS = 1_000


def reset(wallet: str | None = None) -> Store:
    store = reset_store()

    run_daily(store, config.DEMO_DAY)

    for w in DEMO_INVESTORS:
        kyc_mock(store, w)
        subscribe(store, w, SubscriptionRequest(product_id=PRODUCT_ID, quantity=DEMO_INVESTOR_TOKENS))

    if wallet:
        kyc_mock(store, wallet)
        subscribe(store, wallet, SubscriptionRequest(product_id=PRODUCT_ID, quantity=PRESENTER_TOKENS))

    build_settlement(store, config.DEMO_SETTLED_MONTH)
    confirm_settlement(store, config.DEMO_SETTLED_MONTH, actor="system")
    apply_deployment(store)

    broker.publish("demo_reset", {"wallet": wallet})
    return store


def trigger_event(store: Store, event_id: str, actor: str):
    """시나리오에 정의된 시연 이벤트(접안 지연)를 일으켜 최신 순서표를 재계산한다."""
    from fastapi import HTTPException, status

    from ..sim import build_scenario

    scenario = build_scenario(config.DEMO_DAY)
    ev = next((e for e in scenario.demo_events if e.event_id == event_id), None)
    if ev is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"시연 이벤트가 없습니다: {event_id}")
    latest = store.latest_schedule(config.DEMO_DAY)
    if latest is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "순서표가 없습니다. 시연 초기화를 먼저 해 주세요")
    return recalc(store, latest.schedule_id, ev.vessel_id, ev.delay_minutes, config.DEMO_RECALC_HOUR, actor)
