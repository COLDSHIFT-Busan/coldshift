"""
메모리 저장소.

Supabase 접속 정보가 없을 때 쓰는 시연판 저장소다. 메서드 이름 · 필드는 Supabase 테이블
(supabase/migrations/0001_init.sql)과 같게 두어, 나중에 같은 인터페이스의 DB 구현으로 바꾼다.

불변 기록 원칙
    schedules · settlements · audit_log 는 기존 항목을 고치지 않고 새 버전을 덧붙인다.
    예외는 ‘상태’ 전이(추천 → 승인 등)뿐이며, 그 전이도 audit_log 에 남긴다.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from coldshift_ai.hashing import sha256_hex

from .models import (
    AuditEntry,
    Distribution,
    ForecastRecord,
    Investor,
    ScheduleRecord,
    SettlementRecord,
    SubscriptionResult,
)


@dataclass
class Store:
    forecasts: dict[date, ForecastRecord] = field(default_factory=dict)
    schedules: dict[str, ScheduleRecord] = field(default_factory=dict)
    audit: list[AuditEntry] = field(default_factory=list)
    settlements: dict[str, list[SettlementRecord]] = field(default_factory=dict)
    investors: dict[str, Investor] = field(default_factory=dict)
    subscriptions: list[SubscriptionResult] = field(default_factory=list)
    distributions: list[Distribution] = field(default_factory=list)
    # 운영사가 바꾸는 값 (AD-02 · AD-03) — None 이면 config 기본값
    settings: dict[str, Any] = field(default_factory=dict)
    # 여러 요청이 동시에 순서표 · 청약을 바꾸지 않게 잠근다
    lock: threading.RLock = field(default_factory=threading.RLock)

    # ── 순서표 ──

    def schedules_of(self, day: date) -> list[ScheduleRecord]:
        return sorted((s for s in self.schedules.values() if s.date == day), key=lambda s: s.version)

    def latest_schedule(self, day: date) -> ScheduleRecord | None:
        items = self.schedules_of(day)
        return items[-1] if items else None

    def add_schedule(self, rec: ScheduleRecord) -> None:
        if rec.schedule_id in self.schedules:
            raise ValueError(f"이미 있는 순서표: {rec.schedule_id}")
        self.schedules[rec.schedule_id] = rec

    # ── 정산 ──

    def add_settlement(self, rec: SettlementRecord) -> None:
        versions = self.settlements.setdefault(rec.month, [])
        if versions and rec.version <= versions[-1].version:
            raise ValueError("정산은 새 버전으로만 추가할 수 있습니다")
        versions.append(rec)

    def latest_settlement(self, month: str) -> SettlementRecord | None:
        versions = self.settlements.get(month)
        return versions[-1] if versions else None

    def last_built_settlement(self) -> SettlementRecord | None:
        """월과 상관없이 가장 마지막에 만든 정산 — 새 정산 원본의 prev_hash 대상(정산 사슬)."""
        every = [r for versions in self.settlements.values() for r in versions]
        return max(every, key=lambda r: r.created_at) if every else None

    def confirmed_settlements(self) -> list[SettlementRecord]:
        out = []
        for versions in self.settlements.values():
            confirmed = [v for v in versions if v.status == "confirmed"]
            if confirmed:
                out.append(confirmed[-1])
        return sorted(out, key=lambda s: s.month)

    # ── 감사 기록 ──

    def log(self, entry: AuditEntry) -> None:
        """
        감사 기록을 덧붙이면서 해시 사슬을 잇는다.

        prev_hash = 직전 줄의 hash, hash = (hash 를 뺀 이 줄 전체)의 정규화 JSON SHA-256.
        store.lock 은 재진입 잠금(RLock)이라 이미 잡은 채로 불러도 된다.
        """
        with self.lock:
            entry.prev_hash = self.audit[-1].hash if self.audit else None
            entry.hash = _audit_hash(entry)
            self.audit.append(entry)

    def verify_audit(self) -> tuple[bool, int | None]:
        """
        사슬 점검 — 줄마다 (1) 자기 해시를 다시 계산해 같은지, (2) 직전 줄 해시를 제대로 가리키는지.
        반환: (정상 여부, 처음 어긋난 줄 번호)
        """
        prev: str | None = None
        for i, e in enumerate(self.audit):
            if e.prev_hash != prev or e.hash != _audit_hash(e):
                return False, i
            prev = e.hash
        return True, None


def _audit_hash(entry: AuditEntry) -> str:
    """감사 기록 한 줄의 해시 — hash 필드만 빼고 나머지(prev_hash 포함) 전체를 정규화해 SHA-256."""
    return sha256_hex(entry.model_dump(mode="json", exclude={"hash"}))


# 프로세스 하나에 저장소 하나. 테스트는 reset_store() 로 새로 만든다.
_store = Store()


def get_store() -> Store:
    return _store


def reset_store() -> Store:
    global _store
    _store = Store()
    return _store
