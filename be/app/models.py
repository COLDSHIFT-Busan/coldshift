"""
BE 저장 · 응답 모델.

DB 테이블(BE 명세서 03 데이터 모델)과 1:1 로 대응한다. 시연판은 메모리 저장소(store.py)에 두고,
Supabase 연결 시 같은 필드로 supabase/migrations/0001_init.sql 의 테이블에 넣는다.

금액은 모두 원 단위 정수(int) — DB 에서는 numeric. 실수형 금액은 쓰지 않는다.
"""

from __future__ import annotations

from datetime import date as Date
from datetime import datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from coldshift_ai.contracts import BaselineOutput, ForecastOutput, OptimizeInput, OptimizeOutput


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ──────────────────────────────────────────────────────────────────────
# 권한
# ──────────────────────────────────────────────────────────────────────


class Role(str, Enum):
    """역할 4종 (BE-12). 시연판은 요청 머리글 X-Role 로 고른다(모의 인증)."""

    TERMINAL = "terminal"   # 터미널 담당자
    INVESTOR = "investor"   # 투자자
    OPERATOR = "operator"   # COLDSHIFT 운영사
    PUBLIC = "public"       # 누구나 (조회)


class Me(_Model):
    role: Role
    wallet: str | None
    tabs: list[str] = Field(description="이 역할에 보여 줄 탭 — FE-01 역할 전환")
    demo: bool = Field(description="시연판 여부 — 화면 모서리 표시")
    demo_notes: list[str]


# ──────────────────────────────────────────────────────────────────────
# 예측 · 순서표
# ──────────────────────────────────────────────────────────────────────


class ForecastRecord(_Model):
    """forecasts — 날짜별 예측 (전날 16:00 생성)."""

    date: Date
    created_at: datetime
    forecast: ForecastOutput
    baseline: BaselineOutput


class ScheduleStatus(str, Enum):
    RECOMMENDED = "recommended"  # 추천 — 승인 대기
    APPROVED = "approved"        # 승인 — 이때부터 부하를 옮긴다
    REJECTED = "rejected"        # 반려
    SUPERSEDED = "superseded"    # 재계산으로 새 버전이 나와 대체됨


class Decision(_Model):
    action: Literal["approve", "modify", "reject"]
    actor: str
    at: datetime
    comment: str | None = None


class ScheduleRecord(_Model):
    """schedules — 순서표 버전. 고치지 않고 새 버전으로 쌓는다."""

    schedule_id: str
    date: Date
    version: int
    status: ScheduleStatus
    created_at: datetime
    trigger: str = Field(description="생성 이유 — daily(일일 작업) · recalc(접안 변경) · modify(담당자 수정)")
    supersedes: str | None = None
    changed_ids: list[str] = Field(default_factory=list, description="이전 버전과 달라진 컨테이너 · 트랙터 ID — FE-04 강조")
    decision: Decision | None = None
    input: OptimizeInput
    output: OptimizeOutput


class AuditEntry(_Model):
    """
    audit_log — 누가 · 언제 · 무엇을 · 이전 값 · 새 값. 추가만 한다.

    해시 사슬: 줄마다 직전 줄의 해시(prev_hash)를 품고, 자기 내용 + prev_hash 로 hash 를 만든다.
    가운데 한 줄을 고치거나 지우거나 끼워 넣으면 그 뒤 사슬이 모두 어긋나 GET /admin/audit/verify 로 드러난다.
    prev_hash · hash 는 Store.log 가 채운다 — 호출하는 쪽은 비워 둔다.
    """

    at: datetime
    actor: str
    action: str
    target: str
    before: Any = None
    after: Any = None
    prev_hash: str | None = Field(default=None, description="직전 감사 기록의 hash — 첫 줄은 없음")
    hash: str | None = Field(default=None, description="이 줄(hash 제외 전체)의 정규화 JSON SHA-256")


# ──────────────────────────────────────────────────────────────────────
# 정산
# ──────────────────────────────────────────────────────────────────────


class SavingBreakdown(_Model):
    """월 절감액 분해 (SV-03 · SV-04). 모두 원."""

    peak_energy_won: int = Field(description="최대부하 시간 사용량 감소분 × 최대부하 요금")
    shifted_energy_cost_won: int = Field(description="다른 시간대로 옮긴 사용량의 요금 (차감, 음수)")
    demand_won: int = Field(description="월 최대 전력 감소분 × 기본요금 단가")
    dr_won: int = Field(description="수요반응 보상금 — 시연판 미반영 0")
    total_won: int


class Allocation(_Model):
    """배분 순서 (IV-05): 절감 + 보상 → 운영비 → 운영사 몫 → 투자자 몫."""

    gross_won: int
    opex_won: int
    operator_won: int
    investor_won: int
    investor_share: float
    opex_ratio: float
    per_token_won: int = Field(description="토큰 1개당 배분액 (원, 내림)")


class SettlementRecord(_Model):
    """settlements — 월 정산. 고치지 않고 새 버전으로 쌓는다."""

    month: str = Field(description="YYYY-MM")
    version: int
    status: Literal["draft", "confirmed"]
    created_at: datetime
    confirmed_at: datetime | None = None
    days: int
    baseline_kwh: float
    actual_kwh: float
    baseline_peak_kw: float
    actual_peak_kw: float
    peak_shifted_kwh: float
    saving: SavingBreakdown
    allocation: Allocation
    baseline_formula: str
    baseline_params: dict[str, float | str]
    baseline_input_hashes: list[str] = Field(description="일별 기준선 입력 해시")
    baseline_merkle_root: str = Field(description="일별 기준선 입력 해시의 머클 루트 — 체인 Memo 에 함께 기록")
    prev_hash: str | None = Field(default=None, description="바로 앞에 만든 정산 원본의 해시 — 정산끼리 사슬로 잇는다")
    original_hash: str = Field(description="정산 원본 정규화 JSON 의 SHA-256")
    original_path: str = Field(description="원본 파일 주소")
    tx_signature: str | None = Field(default=None, description="솔라나 Memo 트랜잭션 서명 — 체인 기록 전에는 없음")
    daily: list[dict[str, Any]] = Field(description="일별 요약 — 날짜 · 기준선 kWh · 실측 kWh · 절감액")
    assumptions: list[str]


class RecordView(_Model):
    """GET /records/{month} — 누구나 대조용."""

    month: str
    version: int
    original_hash: str
    original_url: str
    baseline_merkle_root: str
    prev_hash: str | None
    tx_signature: str | None
    explorer_url: str | None


class MerkleProofView(_Model):
    """GET /records/{month}/proof — 하루치 기준선 입력이 그 달 정산에 포함됐다는 증명."""

    month: str
    version: int
    date: str
    leaf: str = Field(description="그날 기준선 입력 해시")
    index: int
    proof: list[dict[str, str]] = Field(description="아래층부터 형제 해시 · 붙는 쪽(left/right)")
    root: str


class AuditVerifyView(_Model):
    """GET /admin/audit/verify — 감사 기록 해시 사슬 점검 결과."""

    ok: bool
    count: int
    broken_at: int | None = Field(default=None, description="처음 어긋난 줄 번호(0부터) — 정상이면 없음")
    head: str | None = Field(default=None, description="마지막 줄 해시")


# ──────────────────────────────────────────────────────────────────────
# 투자자 · 상품
# ──────────────────────────────────────────────────────────────────────


class Investor(_Model):
    """보유 자격 목록 + 보유 현황 (holdings). 실명 등 개인정보는 저장하지 않는다."""

    wallet: str
    kyc_verified: bool
    kyc_at: datetime | None = None
    frozen: bool = False
    tokens: int = 0
    invested_this_year_won: int = 0


class Product(_Model):
    product_id: str
    name: str
    mint: str | None = Field(description="Token-2022 mint 주소 — 발행 전에는 없음")
    facilities: list[str]
    token_supply: int
    token_price_won: int
    tokens_available: int
    last_month: str | None
    last_month_yield_pct: float | None = Field(description="지난달 정산 수익률(%) = 토큰당 배분 ÷ 1조각 가격")
    shifted_kwh_total: float = Field(description="누적 이동 kWh (확정된 정산 합)")
    contract_url: str | None = None
    methodology_url: str | None = None


class SubscriptionRequest(_Model):
    product_id: str
    quantity: int = Field(gt=0)
    signature: str | None = Field(default=None, description="지갑 서명 — 시연판은 선택")


class SubscriptionResult(_Model):
    subscription_id: str
    wallet: str
    product_id: str
    quantity: int
    amount_won: int
    status: Literal["allocated", "rejected"]
    reason: str | None = None
    at: datetime


class Distribution(_Model):
    """월별 배분 내역 — 정산 확정 시점 보유량 스냅샷 기준."""

    month: str
    wallet: str
    tokens_held: int
    amount_won: int
    settlement_version: int
    original_hash: str
    tx_signature: str | None


class Portfolio(_Model):
    wallet: str
    tokens: int
    invested_won: int
    cumulative_distribution_won: int
    shifted_kwh_share: float = Field(description="내 보유 비율만큼의 누적 이동 kWh")
    frozen: bool
