"""
터미널 담당자 API — S-01 내일 예측 · 선박 위치, S-02 순서표, FE-04 재계산.

    GET  /forecasts/{date}
    GET  /vessels/positions
    GET  /schedules?date=
    GET  /schedules/{id}
    POST /schedules/{id}/decision
    POST /schedules/{id}/recalc
"""

from __future__ import annotations

from datetime import date
from datetime import date as Date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from coldshift_ai.contracts import CargoClass, ForecastOutput, OptimizeOutput, Tariff

from .. import config
from ..deps import Actor, require
from ..models import Decision, Role, ScheduleStatus
from ..services import schedules as svc
from ..services.vessels import PositionsView, positions
from ..sim import build_scenario
from ..store import Store, get_store

router = APIRouter(tags=["terminal"])
terminal_only = require(Role.TERMINAL)


# ──────────────────────────────────────────────────────────────────────
# 응답 모델
# ──────────────────────────────────────────────────────────────────────


class VesselBrief(BaseModel):
    vessel_id: str
    name: str
    berth: str
    schedule_eta: str
    reefer_count: int


class ForecastView(BaseModel):
    """S-01 한 화면에 필요한 값."""

    date: Date
    created_at: str
    forecast: ForecastOutput
    vessels: list[VesselBrief]
    monthly_peak_kw: float
    peak_hours: tuple[int, int]
    schedule_id: str | None
    schedule_status: ScheduleStatus | None
    assumptions: list[str]


class ScheduleItem(BaseModel):
    """순서표 표의 한 줄 — 컨테이너 정보와 결정을 합쳐 FE 가 따로 조인하지 않게."""

    reefer_id: str
    vessel_id: str
    cargo_class: CargoClass
    set_temp_c: float
    tolerance_c: float
    sensitive: bool
    block: str
    arrival_slot: int
    plug_slot: int
    delay_minutes: int
    precool: bool
    changed: bool


class ScheduleSummary(BaseModel):
    schedule_id: str
    version: int
    status: ScheduleStatus
    trigger: str
    created_at: str
    method: str
    expected_peak_kw: float
    expected_cost_won: int


class ScheduleView(BaseModel):
    """S-02 한 화면에 필요한 값."""

    schedule_id: str
    date: Date
    version: int
    status: ScheduleStatus
    trigger: str
    created_at: str
    supersedes: str | None
    decision: Decision | None
    is_latest: bool
    changed_ids: list[str]
    baseline_curve: list[float]
    output: OptimizeOutput
    items: list[ScheduleItem]
    tariff: Tariff
    monthly_peak_kw: float
    fixed_until: int | None


class ChangeItem(BaseModel):
    reefer_id: str
    plug_slot: int = Field(ge=0, lt=96)
    precool: bool = False


class DecisionRequest(BaseModel):
    action: Literal["approve", "modify", "reject"]
    comment: str | None = None
    changes: list[ChangeItem] = Field(default_factory=list, description="action=modify 일 때 바꿀 항목")


class RecalcRequest(BaseModel):
    vessel_id: str
    delay_minutes: int = Field(ge=-720, le=720, description="양수 = 늦어짐")
    at_hour: int = Field(default=config.DEMO_RECALC_HOUR, ge=0, le=23, description="이 시각 이전 구간은 고정")


# ──────────────────────────────────────────────────────────────────────
# 라우트
# ──────────────────────────────────────────────────────────────────────


def _forecast_record(store: Store, day: date):
    rec = store.forecasts.get(day)
    if rec is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "내일 예측은 전날 16:00 에 생성됩니다")
    return rec


def _summary(rec) -> ScheduleSummary:
    return ScheduleSummary(
        schedule_id=rec.schedule_id, version=rec.version, status=rec.status, trigger=rec.trigger,
        created_at=rec.created_at.isoformat(), method=rec.output.method.value,
        expected_peak_kw=rec.output.summary.expected_peak_kw,
        expected_cost_won=rec.output.summary.expected_cost_won,
    )


@router.get("/forecasts/{day}", response_model=ForecastView)
def get_forecast(day: date, _: Actor = Depends(terminal_only), store: Store = Depends(get_store)):
    """S-01 · OP-01~03 — 배별 접안 예측, 15분 전력 곡선, 피크 위험."""
    rec = _forecast_record(store, day)
    scenario = build_scenario(day)
    latest = store.latest_schedule(day)
    tariff = store.settings.get("tariff") or scenario.tariff
    return ForecastView(
        date=day,
        created_at=rec.created_at.isoformat(),
        forecast=rec.forecast,
        vessels=[VesselBrief(vessel_id=v.vessel_id, name=v.name, berth=v.berth,
                             schedule_eta=v.schedule_eta.isoformat(), reefer_count=v.reefer_count)
                 for v in scenario.vessels],
        monthly_peak_kw=scenario.terminal.monthly_peak_kw,
        peak_hours=tariff.peak_hours,
        schedule_id=latest.schedule_id if latest else None,
        schedule_status=latest.status if latest else None,
        assumptions=scenario.assumptions,
    )


@router.get("/vessels/positions", response_model=PositionsView)
def get_positions(day: date = Query(default=config.DEMO_DAY, alias="date"), _: Actor = Depends(terminal_only),
                  store: Store = Depends(get_store)):
    """S-01 「지도」 탭 — 배 위치 · 지나온 항적 · 남은 경로 · 예측 도착."""
    rec = _forecast_record(store, day)
    scenario = build_scenario(day)
    return positions(scenario.vessels, rec.forecast.vessel_eta, scenario.generated_at)


@router.get("/schedules", response_model=list[ScheduleSummary])
def list_schedules(day: date = Query(default=config.DEMO_DAY, alias="date"), _: Actor = Depends(terminal_only),
                   store: Store = Depends(get_store)):
    """날짜별 순서표 버전 목록 (최신이 마지막)."""
    return [_summary(s) for s in store.schedules_of(day)]


@router.get("/schedules/{schedule_id}", response_model=ScheduleView)
def get_schedule(schedule_id: str, _: Actor = Depends(terminal_only), store: Store = Depends(get_store)):
    """S-02 · OP-04~06 — 추천 순서표, 기준선 대비 곡선, 조정 사유."""
    rec = svc.get_schedule(store, schedule_id)
    reefers = {r.reefer_id: r for r in rec.input.reefers}
    changed = set(rec.changed_ids)
    items = []
    for p in rec.output.schedule:
        r = reefers[p.reefer_id]
        items.append(ScheduleItem(
            reefer_id=p.reefer_id, vessel_id=r.vessel_id, cargo_class=r.cargo_class, set_temp_c=r.set_temp_c,
            tolerance_c=r.tolerance_c, sensitive=r.sensitive, block=r.block, arrival_slot=p.arrival_slot,
            plug_slot=p.plug_slot, delay_minutes=p.delay_minutes, precool=p.precool, changed=p.reefer_id in changed,
        ))
    latest = store.latest_schedule(rec.date)
    return ScheduleView(
        schedule_id=rec.schedule_id, date=rec.date, version=rec.version, status=rec.status, trigger=rec.trigger,
        created_at=rec.created_at.isoformat(), supersedes=rec.supersedes, decision=rec.decision,
        is_latest=latest is not None and latest.schedule_id == rec.schedule_id,
        changed_ids=rec.changed_ids,
        baseline_curve=svc.refresh_forecast(rec.input.forecast, rec.input).load_curve,
        output=rec.output, items=items, tariff=rec.input.tariff,
        monthly_peak_kw=rec.input.monthly_peak_kw, fixed_until=rec.input.fixed_until,
    )


@router.post("/schedules/{schedule_id}/decision", response_model=ScheduleSummary)
def post_decision(schedule_id: str, body: DecisionRequest, actor: Actor = Depends(terminal_only),
                  store: Store = Depends(get_store)):
    """OP-05 — 승인 · 수정 · 반려. 수정은 안전 제약 검사 뒤 새 버전(승인 상태)으로 만든다."""
    changes = {c.reefer_id: (c.plug_slot, c.precool) for c in body.changes}
    return _summary(svc.decide(store, schedule_id, body.action, actor.name, body.comment, changes))


@router.post("/schedules/{schedule_id}/recalc", response_model=ScheduleSummary)
def post_recalc(schedule_id: str, body: RecalcRequest, actor: Actor = Depends(terminal_only),
                store: Store = Depends(get_store)):
    """OP-06 — 접안 변경 반영 재계산. 새 버전은 재승인이 필요하다."""
    return _summary(svc.recalc(store, schedule_id, body.vessel_id, body.delay_minutes, body.at_hour, actor.name))
