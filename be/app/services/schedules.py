"""
일일 작업(BE-03) · 순서표 승인(BE-04) · 재계산(BE-05).

순서표 상태 흐름
    recommended ──승인──▶ approved
         │   └──반려──▶ rejected
         ├──수정──▶ (새 버전) approved          ← 수정안도 안전 제약 검사를 통과해야 한다
         └──접안 변경──▶ (새 버전) recommended   ← 기존 버전은 superseded, 재승인 필요

원칙
    · 승인 전에는 부하를 옮기지 않는다 — 실행 상태로 넘어가는 유일한 길은 승인
    · 순서표는 고치지 않고 새 버전으로 쌓는다
    · 모든 결정 · 수정 · 재계산은 audit_log 에 남긴다
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from fastapi import HTTPException, status

from coldshift_ai import baseline, forecast, optimize
from coldshift_ai.contracts import BaselineInput, Constraints, ForecastOutput, OptimizeInput, OptimizeOutput
from coldshift_ai.optimize import ModificationError, apply_modifications
from coldshift_ai.timeslots import KST, hour_to_slot

from .. import config
from ..events import broker
from ..models import AuditEntry, Decision, ForecastRecord, ScheduleRecord, ScheduleStatus
from ..sim import Scenario, build_scenario
from ..store import Store


def _now() -> datetime:
    return datetime.now(KST)


def _schedule_id(day: date, version: int) -> str:
    return f"SCH-{day:%Y%m%d}-v{version}"


# ──────────────────────────────────────────────────────────────────────
# 일일 작업 (BE-03)
# ──────────────────────────────────────────────────────────────────────


def run_daily(store: Store, day: date, scenario: Scenario | None = None, force: bool = False) -> ScheduleRecord:
    """
    내일 하루 작업: forecast → baseline → optimize → 저장 → 피크 위험 알림.

    같은 날짜에 이미 순서표가 있으면 force=True 일 때만 다시 만든다(새 버전).
    """
    with store.lock:
        existing = store.latest_schedule(day)
        if existing and not force:
            return existing

        s = scenario or build_scenario(day)
        if "tariff" in store.settings:  # 운영사가 등록한 요금표(AD-02)가 있으면 그것을 쓴다
            s = s.model_copy(update={"tariff": store.settings["tariff"]})
        f = forecast(s.to_forecast_input())
        b = baseline(s.to_baseline_input(f))
        store.forecasts[day] = ForecastRecord(date=day, created_at=_now(), forecast=f, baseline=b)

        inp = s.to_optimize_input(f, constraints=Constraints(solver_time_limit_s=config.SOLVER_TIME_LIMIT_S))
        out = optimize(inp, use_milp=config.USE_MILP)

        version = (existing.version + 1) if existing else 1
        if existing:
            existing.status = ScheduleStatus.SUPERSEDED
        rec = ScheduleRecord(
            schedule_id=_schedule_id(day, version),
            date=day,
            version=version,
            status=ScheduleStatus.RECOMMENDED,
            created_at=_now(),
            trigger="daily",
            supersedes=existing.schedule_id if existing else None,
            input=inp,
            output=out,
        )
        store.add_schedule(rec)
        store.log(AuditEntry(at=_now(), actor="system", action="schedule.create", target=rec.schedule_id,
                             after={"method": out.method.value, "summary": out.summary.model_dump()}))

    if f.peak_risk:
        broker.publish("peak_risk", {
            "date": day.isoformat(),
            "peak_slot": f.peak_slot,
            "peak_kw": f.peak_kw,
            "schedule_id": rec.schedule_id,
        })
    return rec


# ──────────────────────────────────────────────────────────────────────
# 조회
# ──────────────────────────────────────────────────────────────────────


def get_schedule(store: Store, schedule_id: str) -> ScheduleRecord:
    rec = store.schedules.get(schedule_id)
    if rec is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"순서표가 없습니다: {schedule_id}")
    return rec


def diff_ids(before: OptimizeOutput, after: OptimizeOutput) -> list[str]:
    """두 순서표에서 달라진 컨테이너 · 트랙터 ID — 화면에서 바뀐 칸만 강조한다(FE-04)."""
    old = {p.reefer_id: (p.plug_slot, p.precool) for p in before.schedule}
    changed = [p.reefer_id for p in after.schedule if old.get(p.reefer_id) != (p.plug_slot, p.precool)]

    def slots(out: OptimizeOutput) -> dict[str, set[int]]:
        m: dict[str, set[int]] = {}
        for c in out.charge:
            m.setdefault(c.truck_id, set()).add(c.slot)
        return m

    a, b = slots(before), slots(after)
    changed += sorted(t for t in set(a) | set(b) if a.get(t) != b.get(t))
    return changed


def _require_latest(store: Store, rec: ScheduleRecord) -> None:
    latest = store.latest_schedule(rec.date)
    if latest is None or latest.schedule_id != rec.schedule_id:
        raise HTTPException(status.HTTP_409_CONFLICT, "최신 버전이 아닙니다. 새 순서표를 확인해 주세요")


# ──────────────────────────────────────────────────────────────────────
# 승인 · 수정 · 반려 (BE-04)
# ──────────────────────────────────────────────────────────────────────


def decide(
    store: Store,
    schedule_id: str,
    action: str,
    actor: str,
    comment: str | None = None,
    changes: dict[str, tuple[int, bool]] | None = None,
) -> ScheduleRecord:
    """담당자 결정. 추천 상태의 최신 버전만 결정할 수 있다."""
    with store.lock:
        rec = get_schedule(store, schedule_id)
        _require_latest(store, rec)
        if rec.status is not ScheduleStatus.RECOMMENDED:
            raise HTTPException(status.HTTP_409_CONFLICT, f"이미 처리된 순서표입니다 ({rec.status.value})")

        if action not in ("approve", "modify", "reject"):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"알 수 없는 결정: {action}")
        decision = Decision(action=action, actor=actor, at=_now(), comment=comment)  # type: ignore[arg-type]

        if action == "approve":
            rec.status, rec.decision = ScheduleStatus.APPROVED, decision
            result = rec
        elif action == "reject":
            if not comment:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "반려 사유를 적어 주세요")
            rec.status, rec.decision = ScheduleStatus.REJECTED, decision
            result = rec
        else:  # modify
            if not changes:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "수정할 항목이 없습니다")
            try:
                new_out = apply_modifications(rec.input, rec.output, changes)
            except ModificationError as e:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e))
            rec.status = ScheduleStatus.SUPERSEDED
            result = ScheduleRecord(
                schedule_id=_schedule_id(rec.date, rec.version + 1),
                date=rec.date,
                version=rec.version + 1,
                status=ScheduleStatus.APPROVED,
                created_at=_now(),
                trigger="modify",
                supersedes=rec.schedule_id,
                changed_ids=diff_ids(rec.output, new_out),
                decision=decision,
                input=rec.input,
                output=new_out,
            )
            store.add_schedule(result)

        store.log(AuditEntry(
            at=decision.at, actor=actor, action=f"schedule.{action}", target=rec.schedule_id,
            before={"status": "recommended"},
            after={"status": result.status.value, "schedule_id": result.schedule_id,
                   "changes": {k: list(v) for k, v in (changes or {}).items()}, "comment": comment},
        ))

    broker.publish("schedule_decision", {"schedule_id": result.schedule_id, "action": action,
                                         "status": result.status.value})
    return result


# ──────────────────────────────────────────────────────────────────────
# 접안 변경 재계산 (BE-05)
# ──────────────────────────────────────────────────────────────────────


def _shift_eta(f: ForecastOutput, vessel_id: str, minutes: int) -> ForecastOutput:
    if vessel_id not in {e.vessel_id for e in f.vessel_eta}:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"선박이 없습니다: {vessel_id}")
    shift = timedelta(minutes=minutes)
    etas = [
        e.model_copy(update={"eta": e.eta + shift, "eta_low": e.eta_low + shift, "eta_high": e.eta_high + shift})
        if e.vessel_id == vessel_id
        else e
        for e in f.vessel_eta
    ]
    return f.model_copy(update={"vessel_eta": etas})


def recalc(
    store: Store, schedule_id: str, vessel_id: str, delay_minutes: int, at_hour: int, actor: str
) -> ScheduleRecord:
    """
    접안 시각이 바뀌었을 때 남은 구간만 다시 푼다(AI-05).

    at_hour 시각 이전 칸(이미 실행된 구간)은 기존 결정으로 고정한다.
    새 버전은 ‘추천’ 상태로 만들어 재승인을 받는다.
    """
    with store.lock:
        rec = get_schedule(store, schedule_id)
        _require_latest(store, rec)
        if rec.status is ScheduleStatus.REJECTED:
            raise HTTPException(status.HTTP_409_CONFLICT, "반려된 순서표입니다. 일일 작업을 다시 돌려 주세요")

        new_forecast = _shift_eta(rec.input.forecast, vessel_id, delay_minutes)
        fixed_until = max(0, hour_to_slot(at_hour) - 1)
        new_inp = rec.input.model_copy(update={
            "forecast": new_forecast,
            "fixed_until": fixed_until,
            "previous": rec.output,
        })
        new_out = optimize(new_inp, use_milp=config.USE_MILP)

        rec.status = ScheduleStatus.SUPERSEDED
        new_rec = ScheduleRecord(
            schedule_id=_schedule_id(rec.date, rec.version + 1),
            date=rec.date,
            version=rec.version + 1,
            status=ScheduleStatus.RECOMMENDED,
            created_at=_now(),
            trigger="recalc",
            supersedes=rec.schedule_id,
            changed_ids=diff_ids(rec.output, new_out),
            # 이전 해는 supersedes 로 추적한다 — 버전마다 이전 해를 중첩 저장하지 않게
            input=new_inp.model_copy(update={"previous": None}),
            output=new_out,
        )
        store.add_schedule(new_rec)

        # 예측 화면(S-01)도 바뀐 접안 시각 · 곡선으로 갱신
        fr = store.forecasts.get(rec.date)
        if fr is not None:
            store.forecasts[rec.date] = fr.model_copy(update={"forecast": refresh_forecast(new_forecast, new_inp)})

        store.log(AuditEntry(
            at=_now(), actor=actor, action="schedule.recalc", target=new_rec.schedule_id,
            before={"schedule_id": rec.schedule_id},
            after={"vessel_id": vessel_id, "delay_minutes": delay_minutes, "fixed_until": fixed_until,
                   "changed": len(new_rec.changed_ids)},
        ))

    broker.publish("schedule_recalc", {
        "schedule_id": new_rec.schedule_id,
        "previous_id": rec.schedule_id,
        "vessel_id": vessel_id,
        "delay_minutes": delay_minutes,
        "changed_count": len(new_rec.changed_ids),
    })
    return new_rec


def refresh_forecast(f: ForecastOutput, inp: OptimizeInput) -> ForecastOutput:
    """바뀐 접안 시각으로 ‘들어오는 대로 꽂기’ 곡선 · 피크를 다시 계산한다(기준선과 같은 식)."""
    b = baseline(BaselineInput(forecast=f, reefers=inp.reefers, weather=inp.weather,
                               trucks=inp.trucks, base_load_kw=inp.base_load_kw))
    curve = b.baseline_curve
    peak = range(hour_to_slot(18), hour_to_slot(21))
    peak_slot = max(peak, key=lambda t: curve[t])
    return f.model_copy(update={
        "load_curve": curve,
        "peak_slot": peak_slot,
        "peak_kw": curve[peak_slot],
        "peak_risk": curve[peak_slot] > inp.monthly_peak_kw,
    })
