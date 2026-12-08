"""
관리자 API — S-08 (운영사 전용).

    GET  /admin/terminal                       터미널 · 설비 정보 (AD-01)
    GET  /admin/tariff · PUT /admin/tariff      요금표 · 시간대 (AD-02)
    GET  /admin/allocation · PUT                배분 비율 · 운영비 (AD-03)
    POST /admin/daily-run                       일일 작업 수동 실행 (BE-03)
    POST /admin/settlements/{month}/build       정산 초안 생성 (BE-06 · 07)
    POST /admin/settlements/{month}/confirm     정산 확정 · 배분 스냅샷 (AD-04)
    POST /admin/settlements/{month}/tx          체인 기록 tx 서명 등록 (BE-10)
    POST /admin/accounts/{wallet}/freeze        계정 동결 · 해제 (TK-05)
    POST /admin/product/mint                    발행된 토큰 mint 주소 등록 (BE-08)
    GET  /admin/audit                           감사 기록
    GET  /admin/audit/verify                    감사 기록 해시 사슬 점검

확정 · 동결처럼 되돌리기 어려운 작업은 FE 에서 확인 단계를 한 번 더 둔다(FE-12).
"""

from __future__ import annotations

from datetime import date
from datetime import date as Date

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from coldshift_ai.contracts import Tariff

from .. import config
from ..deps import Actor, require
from ..models import AuditEntry, AuditVerifyView, Investor, Role, SettlementRecord
from ..services import investors as inv_svc
from ..services import schedules as sch_svc
from ..services import settlement as st_svc
from ..sim import TerminalInfo, build_scenario
from ..store import Store, get_store

router = APIRouter(prefix="/admin", tags=["admin"])
operator_only = require(Role.OPERATOR)


class AllocationSettings(BaseModel):
    investor_share: float = Field(ge=0, le=1, description="투자자 몫 비율")
    opex_ratio: float = Field(ge=0, le=1, description="운영비 비율")


class DailyRunRequest(BaseModel):
    date: Date = config.DEMO_DAY
    force: bool = True


class TxRequest(BaseModel):
    signature: str = Field(min_length=32, max_length=128)


class FreezeRequest(BaseModel):
    frozen: bool


class MintRequest(BaseModel):
    mint: str = Field(min_length=32, max_length=64)


@router.get("/terminal", response_model=TerminalInfo)
def get_terminal(_: Actor = Depends(operator_only)):
    return build_scenario(config.DEMO_DAY).terminal


@router.get("/tariff", response_model=Tariff)
def get_tariff(_: Actor = Depends(operator_only), store: Store = Depends(get_store)):
    return store.settings.get("tariff") or build_scenario(config.DEMO_DAY).tariff


@router.put("/tariff", response_model=Tariff)
def put_tariff(body: Tariff, actor: Actor = Depends(operator_only), store: Store = Depends(get_store)):
    """다음 일일 작업부터 적용된다. 이미 만든 순서표는 바꾸지 않는다."""
    before = store.settings.get("tariff")
    store.settings["tariff"] = body
    store.log(AuditEntry(at=sch_svc._now(), actor=actor.name, action="tariff.update", target="tariff",
                         before=before.model_dump(mode="json") if before else None,
                         after=body.model_dump(mode="json")))
    return body


@router.get("/allocation", response_model=AllocationSettings)
def get_allocation(_: Actor = Depends(operator_only), store: Store = Depends(get_store)):
    return AllocationSettings(
        investor_share=store.settings.get("investor_share", config.INVESTOR_SHARE),
        opex_ratio=store.settings.get("opex_ratio", config.OPEX_RATIO),
    )


@router.put("/allocation", response_model=AllocationSettings)
def put_allocation(body: AllocationSettings, actor: Actor = Depends(operator_only),
                   store: Store = Depends(get_store)):
    """다음 정산 초안부터 적용된다. 확정된 정산은 바꾸지 않는다."""
    before = get_allocation(actor, store)
    store.settings["investor_share"] = body.investor_share
    store.settings["opex_ratio"] = body.opex_ratio
    store.log(AuditEntry(at=sch_svc._now(), actor=actor.name, action="allocation.update", target="allocation",
                         before=before.model_dump(), after=body.model_dump()))
    return body


@router.post("/daily-run")
def post_daily_run(body: DailyRunRequest, _: Actor = Depends(operator_only), store: Store = Depends(get_store)):
    rec = sch_svc.run_daily(store, body.date, force=body.force)
    return {"schedule_id": rec.schedule_id, "status": rec.status}


@router.post("/settlements/{month}/build", response_model=SettlementRecord)
def post_build(month: str, _: Actor = Depends(operator_only), store: Store = Depends(get_store)):
    return st_svc.build_settlement(store, month)


@router.post("/settlements/{month}/confirm", response_model=SettlementRecord)
def post_confirm(month: str, actor: Actor = Depends(operator_only), store: Store = Depends(get_store)):
    return st_svc.confirm_settlement(store, month, actor.name)


@router.post("/settlements/{month}/tx", response_model=SettlementRecord)
def post_tx(month: str, body: TxRequest, actor: Actor = Depends(operator_only), store: Store = Depends(get_store)):
    return st_svc.attach_tx(store, month, body.signature, actor.name)


@router.post("/accounts/{wallet}/freeze", response_model=Investor)
def post_freeze(wallet: str, body: FreezeRequest, actor: Actor = Depends(operator_only),
                store: Store = Depends(get_store)):
    return inv_svc.set_frozen(store, wallet, body.frozen, actor.name)


@router.get("/accounts", response_model=list[Investor])
def get_accounts(_: Actor = Depends(operator_only), store: Store = Depends(get_store)):
    return list(store.investors.values())


@router.post("/product/mint")
def post_mint(body: MintRequest, actor: Actor = Depends(operator_only), store: Store = Depends(get_store)):
    store.settings["mint"] = body.mint
    store.log(AuditEntry(at=sch_svc._now(), actor=actor.name, action="product.mint", target=inv_svc.PRODUCT_ID,
                         after={"mint": body.mint}))
    return {"product_id": inv_svc.PRODUCT_ID, "mint": body.mint}


@router.get("/audit/verify", response_model=AuditVerifyView)
def get_audit_verify(_: Actor = Depends(operator_only), store: Store = Depends(get_store)):
    """감사 기록 해시 사슬 점검 — 한 줄이라도 고치거나 빼면 그 자리부터 어긋난다."""
    ok, broken = store.verify_audit()
    return AuditVerifyView(ok=ok, count=len(store.audit), broken_at=broken,
                           head=store.audit[-1].hash if store.audit else None)


@router.get("/audit", response_model=list[AuditEntry])
def get_audit(limit: int = 100, _: Actor = Depends(operator_only), store: Store = Depends(get_store)):
    return store.audit[-limit:][::-1]
