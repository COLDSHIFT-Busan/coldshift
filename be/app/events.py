"""
실시간 알림 (SSE) — FE-04 재계산 배너, OP-03 피크 위험 알림.

구독자마다 asyncio.Queue 를 하나씩 두고, publish 가 모든 큐에 같은 이벤트를 넣는다.
순서표 서비스는 동기 함수라서 publish 는 어느 스레드에서 불러도 되게 만든다.
"""

from __future__ import annotations

import asyncio
import json
import threading
from datetime import datetime
from typing import Any, AsyncIterator

from coldshift_ai.timeslots import KST


class EventBroker:
    def __init__(self) -> None:
        self._subscribers: set[tuple[asyncio.AbstractEventLoop, asyncio.Queue]] = set()
        self._lock = threading.Lock()
        self.history: list[dict[str, Any]] = []  # 최근 이벤트 — 새로 붙은 화면이 놓친 알림을 받게

    def publish(self, kind: str, data: dict[str, Any]) -> dict[str, Any]:
        """이벤트 발행. kind 예) peak_risk · schedule_recalc · schedule_decision · settlement_confirmed"""
        event = {"kind": kind, "at": datetime.now(KST).isoformat(), "data": data}
        self.history = (self.history + [event])[-20:]
        with self._lock:
            targets = list(self._subscribers)
        for loop, queue in targets:
            # 다른 스레드에서 불려도 안전하게 이벤트 루프 쪽에서 넣는다
            loop.call_soon_threadsafe(queue.put_nowait, event)
        return event

    async def subscribe(self) -> AsyncIterator[dict[str, str]]:
        """sse-starlette 가 소비하는 이벤트 흐름. 연결이 끊기면 구독을 지운다."""
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue = asyncio.Queue()
        key = (loop, queue)
        with self._lock:
            self._subscribers.add(key)
        try:
            while True:
                event = await queue.get()
                yield {"event": event["kind"], "data": json.dumps(event, ensure_ascii=False)}
        finally:
            with self._lock:
                self._subscribers.discard(key)


broker = EventBroker()
