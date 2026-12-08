"""
COLDSHIFT API 진입점.

실행
    cd be
    uvicorn app.main:app --reload

문서
    http://localhost:8000/docs   (Swagger, 자동 생성)

기동 시
    · 시연 초기화(COLDSHIFT_DEMO_RESET_ON_START=1, 기본) — 내일 순서표 · 지난달 정산을 바로 볼 수 있게
    · 일일 작업 스케줄러(COLDSHIFT_SCHEDULER=1) — 매일 16:00 KST 에 다음 날 예측 · 순서표 생성 (BE-03)
"""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from coldshift_ai.timeslots import KST

from . import config
from .routers import admin, finance, investor, system, terminal
from .services import demo
from .services.schedules import run_daily
from .store import get_store

log = logging.getLogger("coldshift")


def _daily_job() -> None:
    """16:00 작업 — ‘내일’ 하루 예측 · 기준선 · 추천 순서표 (BE-03 · OP-03)."""
    tomorrow = (datetime.now(KST) + timedelta(days=1)).date()
    rec = run_daily(get_store(), tomorrow)
    log.info("일일 작업 완료: %s", rec.schedule_id)


@asynccontextmanager
async def lifespan(_: FastAPI):
    if os.getenv("COLDSHIFT_DEMO_RESET_ON_START", "1") == "1":
        demo.reset()

    scheduler = None
    if config.SCHEDULER_ENABLED:
        from apscheduler.schedulers.background import BackgroundScheduler

        scheduler = BackgroundScheduler(timezone=KST)
        scheduler.add_job(_daily_job, "cron", hour=16, minute=0, id="daily")
        scheduler.start()
    try:
        yield
    finally:
        if scheduler is not None:
            scheduler.shutdown(wait=False)


app = FastAPI(
    title="COLDSHIFT API",
    version="0.3.0",
    description=(
        "냉동 컨테이너 피크 이동 · 절감 검증 · 토큰 배분 시연판 API.\n\n"
        "모의 인증: 요청 머리글 `X-Role`(terminal · investor · operator · public), 투자자는 `X-Wallet`. "
        "자세한 내용은 저장소 docs/api.md."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)

for r in (system.router, terminal.router, finance.router, investor.router, admin.router):
    app.include_router(r)
if config.DEMO_ENDPOINTS:  # 공개 배포에서는 COLDSHIFT_DEMO_ENDPOINTS=0 으로 숨긴다
    app.include_router(system.demo_router)
