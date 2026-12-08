"""
BE 설정 · 시연판 상수.

환경 변수로 바꿀 수 있는 값과, 근거 유무를 밝힌 시연용 가정값을 한곳에 모은다.
화면에 ‘가정값’ 으로 표시해야 하는 값은 SETTLEMENT_ASSUMPTIONS 에도 문장으로 남긴다.
"""

from __future__ import annotations

import os
from datetime import date

# ──────────────────────────────────────────────────────────────────────
# 실행 환경
# ──────────────────────────────────────────────────────────────────────

# FE 주소 (쉼표로 여러 개). 배포 시 Vercel 주소를 넣는다.
CORS_ORIGINS = [o.strip() for o in os.getenv("COLDSHIFT_CORS_ORIGINS", "http://localhost:3000").split(",") if o.strip()]

# 1 이면 매일 16:00 KST 에 내일 예측 · 순서표 작업(BE-03)을 돌린다. 시연판은 기동 시 한 번 돌리므로 기본 0
SCHEDULER_ENABLED = os.getenv("COLDSHIFT_SCHEDULER", "0") == "1"

# CP-SAT 사용 여부와 제한 시간. 무료 배포 서버처럼 CPU 가 약하면 0 으로 꺼서 규칙 기반만 쓴다
USE_MILP = os.getenv("COLDSHIFT_USE_MILP", "1") == "1"
SOLVER_TIME_LIMIT_S = float(os.getenv("COLDSHIFT_SOLVER_TIME_LIMIT_S", "5"))

# 모의 인증(X-Role · X-Wallet 머리글) 허용 여부. 머리글은 누구나 꾸밀 수 있으므로 시연 전용이다.
# 0 이면 모든 요청을 public 으로 본다 — 실인증(Supabase Auth JWT) 연동 전까지 공개 배포 시 끌 것
MOCK_AUTH = os.getenv("COLDSHIFT_MOCK_AUTH", "1") == "1"

# 시연 제어 경로(/demo/*) 노출 여부
DEMO_ENDPOINTS = os.getenv("COLDSHIFT_DEMO_ENDPOINTS", "1") == "1"

# 정산 원본 파일 보관 위치 (Supabase Storage 연동 전까지 로컬 폴더)
RECORDS_DIR = os.getenv("COLDSHIFT_RECORDS_DIR", os.path.join(os.path.dirname(__file__), "..", "data", "records"))

# ── 솔라나 Devnet ──
# 체인 RPC — tx 서명 등록 때 Memo 를 직접 읽어 대조한다
SOLANA_RPC = os.getenv("SOLANA_RPC", "https://api.devnet.solana.com")
# 1 이면 tx 서명 등록(POST /admin/settlements/{월}/tx) 때 체인에서 Memo 를 읽어 지문 · 루트 · finalized 를 확인한다.
# 오프라인 테스트에서만 0 으로 끈다
VERIFY_TX = os.getenv("COLDSHIFT_VERIFY_TX", "1") == "1"
# tx 서명 대조 때 「이 주소가 서명했는가」를 볼 운영자 공개키.
# 비워 두면 배포 기록(CHAIN_FILE)의 operator 값을 쓴다. 공개키라 비밀이 아니다
OPERATOR_PUBKEY = os.getenv("COLDSHIFT_OPERATOR", "")
# chain 스크립트가 남긴 공개 배포 기록(mint 주소 · Memo tx 서명). 시연 초기화 뒤 다시 붙인다
CHAIN_FILE = os.getenv(
    "COLDSHIFT_CHAIN_FILE",
    os.path.join(os.path.dirname(__file__), "..", "..", "chain", "deployments", "devnet.json"),
)

# ──────────────────────────────────────────────────────────────────────
# 시연 시나리오
# ──────────────────────────────────────────────────────────────────────

# 화면의 ‘내일’ — 전날 16:00 에 예측을 돌린 상태로 시연한다
DEMO_DAY = date(2026, 12, 10)

# 화면의 ‘지난달’ — 월 정산(S-05)과 투자자 배분(S-06)에 쓰는 달
DEMO_SETTLED_MONTH = "2026-11"

# 접안 지연 재계산 시점(시) — 당일 16:00 에 지연 소식이 들어온 것으로 시연
DEMO_RECALC_HOUR = 16

# ──────────────────────────────────────────────────────────────────────
# 정산 · 토큰 (전부 가정값)
# ──────────────────────────────────────────────────────────────────────

# 운영사 · 투자자 배분 비율 (AD-03) — 계약 미정, 피그마 화면 설계의 시연 가정값 53%
INVESTOR_SHARE = float(os.getenv("COLDSHIFT_INVESTOR_SHARE", "0.53"))

# 운영비 비율 — 절감액에서 먼저 떼는 몫. 근거 없음, 시연 가정값
OPEX_RATIO = float(os.getenv("COLDSHIFT_OPEX_RATIO", "0.10"))

# 설비 묶음 토큰 총 발행량 — 피그마 화면 설계의 시연 가정값
TOKEN_SUPPLY = 100_000

# 1조각 가격(원) — 근거 없음, 시연 가정값
TOKEN_PRICE_WON = 10_000

# 일반투자자 연간 투자 한도(원) — 기능명세서 IV-03 「입법예고안 기준 일반투자자 연 1억 원」
ANNUAL_LIMIT_WON = 100_000_000

# 실측 시뮬레이션 잡음(±비율) — 실제 계량 데이터 대신 쓰는 값이 매끈하지 않게
METER_NOISE = 0.02

SETTLEMENT_ASSUMPTIONS: list[str] = [
    f"투자자 배분 비율 {INVESTOR_SHARE:.0%} · 운영비 {OPEX_RATIO:.0%} 는 계약 미정 상태의 가정값",
    f"토큰 총 {TOKEN_SUPPLY:,}개 · 1조각 {TOKEN_PRICE_WON:,}원은 가정값",
    "실측 전력은 순서표를 따른 곡선에 ±2% 잡음을 더한 시뮬레이션 값",
    "기준선 도착 시각은 시연판에서 예측 접안 시각을 그대로 씀 (실서비스는 실제 접안 시각)",
    "수요반응 보상금은 배분 가능 여부 미확인으로 반영하지 않음",
]
