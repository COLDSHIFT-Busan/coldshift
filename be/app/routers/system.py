"""
공통 API — 상태 · 역할 · 실시간 알림 · 시연 제어.

    GET  /health
    GET  /me                         역할별 탭 (FE-01)
    GET  /events                     SSE — 피크 위험 · 재계산 · 결정 · 정산 확정
    GET  /events/recent              최근 알림 (새로 연 화면이 놓친 것)
    POST /demo/reset                 시연 초기화
    POST /demo/events/{event_id}     시연 이벤트 (접안 지연 → 재계산)
    GET  /dev/scenario/{date}        가상 터미널 시나리오 원본
"""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse

from coldshift_ai import __version__ as ai_version

from .. import config
from ..deps import Actor, get_actor, require
from ..events import broker
from ..models import Me, Role
from ..services import demo
from ..sim import DEFAULT_SEED, Scenario, build_scenario
from ..store import Store, get_store

router = APIRouter(tags=["system"])

# 역할별 탭 — 권한 없는 화면은 탭에서 숨긴다
TABS: dict[Role, list[str]] = {
    Role.TERMINAL: ["forecast", "schedule", "yard", "verify"],
    Role.INVESTOR: ["investor", "settlement", "verify"],
    Role.OPERATOR: ["forecast", "schedule", "yard", "settlement", "investor", "verify", "admin"],
    Role.PUBLIC: ["verify"],
}

DEMO_NOTES = ["가상 데이터", "Solana Devnet", "모의 본인 확인"]


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "ai_version": ai_version}


@router.get("/me", response_model=Me)
def get_me(actor: Actor = Depends(get_actor)):
    return Me(role=actor.role, wallet=actor.wallet, tabs=TABS[actor.role], demo=True, demo_notes=DEMO_NOTES)


@router.get("/events")
async def events():
    """SSE 스트림. 브라우저 EventSource 로 받는다(FE-04)."""
    return EventSourceResponse(broker.subscribe(), ping=15)


@router.get("/events/recent")
def recent_events():
    return broker.history[::-1]


class ResetRequest(BaseModel):
    wallet: str | None = None


demo_router = APIRouter(prefix="/demo", tags=["demo"])


@demo_router.post("/reset")
def post_reset(body: ResetRequest | None = None, _: Actor = Depends(require(Role.OPERATOR))):
    """시연 초기화 — 내일 순서표 v1, 투자자 보유, 지난달 정산 확정 상태로 되돌린다."""
    store = demo.reset(body.wallet if body else None)
    latest = store.latest_schedule(config.DEMO_DAY)
    return {
        "day": config.DEMO_DAY.isoformat(),
        "schedule_id": latest.schedule_id if latest else None,
        "settled_month": config.DEMO_SETTLED_MONTH,
        "wallet": body.wallet if body else None,
    }


@demo_router.post("/events/{event_id}")
def post_demo_event(event_id: str, actor: Actor = Depends(require(Role.TERMINAL)), store: Store = Depends(get_store)):
    rec = demo.trigger_event(store, event_id, actor.name)
    return {"schedule_id": rec.schedule_id, "supersedes": rec.supersedes, "changed_count": len(rec.changed_ids)}


@router.get("/dev/scenario/{day}", response_model=Scenario, tags=["dev"])
def get_scenario(day: date, seed: int = Query(DEFAULT_SEED, description="난수 시드")) -> Scenario:
    """가상 터미널 시나리오 원본 (개발용). 같은 날짜 · 시드면 항상 같은 값."""
    return build_scenario(day, seed)
