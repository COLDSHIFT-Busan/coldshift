"""
COLDSHIFT API 진입점.

실행
    cd be
    uvicorn app.main:app --reload

문서
    http://localhost:8000/docs   (Swagger, 자동 생성)

1단계에서는 상태 확인과 가상 터미널 시나리오 조회만 연다.
BE 명세서 「02 API」의 업무 API 는 3단계에서 라우터별로 추가한다.
"""

from __future__ import annotations

from datetime import date

from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware

from coldshift_ai import __version__ as ai_version

from .sim import DEFAULT_SEED, Scenario, build_scenario

app = FastAPI(
    title="COLDSHIFT API",
    version="0.1.0",
    description="냉동 컨테이너 피크 이동 · 절감 검증 · 토큰 배분 시연판 API",
)

# FE 개발 서버(Next.js 기본 3000 포트)에서 호출할 수 있게 허용.
# 배포 시에는 실제 FE 주소만 남긴다.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    """서버 · AI 패키지 버전 확인."""
    return {"status": "ok", "ai_version": ai_version}


@app.get("/dev/scenario/{day}", response_model=Scenario, tags=["dev"])
def get_scenario(day: date, seed: int = Query(DEFAULT_SEED, description="난수 시드")) -> Scenario:
    """
    가상 터미널 시나리오 조회 (개발용).

    FE 가 실제 API 완성 전에 화면을 그릴 때, AI 개발 시 입력을 확인할 때 쓴다.
    같은 날짜 · 시드면 항상 같은 값을 돌려준다.
    """
    return build_scenario(day, seed)
