"""
AI ↔ BE 데이터 계약.

AI 명세서 v0.1 「04 BE와 주고받는 값」을 Pydantic 모델로 옮긴 것이다.
AI 는 상태를 갖지 않는다 — BE 가 아래 입력 모델을 만들어 함수를 호출하고,
돌려받은 출력 모델을 DB 에 저장한다.

    호출        BE → AI 입력                         AI → BE 출력
    ─────────  ───────────────────────────────────  ─────────────────────────────────
    forecast    ForecastInput                        ForecastOutput
    baseline    BaselineInput                        BaselineOutput
    optimize    OptimizeInput                        OptimizeOutput
    estimate    EstimateInput                        EstimateOutput

단위 규약 (모든 필드 공통)
    전력      kW          에너지   kWh
    온도      °C          금액     원(정수)
    거리      해리(nm)     속도     노트(kn)
    곡선      96칸 리스트, 인덱스 = 15분 슬롯 번호 (timeslots.py 참고)
    시각      timezone 이 붙은 datetime (KST)
"""

from __future__ import annotations

from datetime import date as Date, datetime
from enum import Enum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from .timeslots import SLOTS_PER_DAY

# ──────────────────────────────────────────────────────────────────────
# 공통 타입
# ──────────────────────────────────────────────────────────────────────

# 하루 96칸 전력 곡선(kW). 길이를 스키마에서 강제해 슬롯 어긋남을 막는다.
Curve96 = Annotated[list[float], Field(min_length=SLOTS_PER_DAY, max_length=SLOTS_PER_DAY)]

# 슬롯 번호 0~95
Slot = Annotated[int, Field(ge=0, lt=SLOTS_PER_DAY)]


class _Model(BaseModel):
    """모든 계약 모델의 부모. 정의되지 않은 필드가 들어오면 거부한다."""

    model_config = ConfigDict(extra="forbid")


# ──────────────────────────────────────────────────────────────────────
# 도메인 입력 — 가상 터미널(BE-02)이 만들고 AI 가 읽는 값
# ──────────────────────────────────────────────────────────────────────


class Vessel(_Model):
    """접안 예정 선박 1척. 선석 스케줄 + AIS 위치를 합친 값."""

    vessel_id: str = Field(description="선박 ID, 예) VSL-01")
    name: str = Field(description="표시용 선박명 (시연판은 가상 이름)")
    berth: str = Field(description="배정 선석, 예) B2")
    schedule_eta: datetime = Field(description="선석 스케줄상 접안 예정 시각")
    # ── AIS (시연판은 가상값) ──
    lat: float = Field(description="현재 위도")
    lon: float = Field(description="현재 경도")
    speed_kn: float = Field(ge=0, description="현재 선속(노트)")
    remaining_nm: float = Field(ge=0, description="부두까지 남은 항로 거리(해리)")
    # ── 지연 보정용 특성 (AI-01 LightGBM 입력 후보) ──
    prev_port_delay_h: float = Field(description="직전 항 출항 지연(시간), 양수 = 늦음")
    reefer_count: int = Field(ge=0, description="이 배에서 내릴 냉동 컨테이너 수")


class CargoClass(str, Enum):
    """화물 온도 등급. 설정 온도 대역으로 나눈다."""

    FROZEN = "frozen"    # 냉동  (-18 °C 이하)
    CHILLED = "chilled"  # 냉장  (-2 ~ 8 °C)
    TROPICAL = "tropical"  # 열대 과일 등 (10 °C 이상)


class Reefer(_Model):
    """냉동 컨테이너 1대."""

    reefer_id: str = Field(description="컨테이너 ID, 예) RF-0001")
    vessel_id: str = Field(description="싣고 오는 선박 ID")
    size_ft: int = Field(description="컨테이너 길이 20 또는 40 (피트)")
    cargo_class: CargoClass
    set_temp_c: float = Field(description="설정 온도(°C)")
    tolerance_c: float = Field(gt=0, description="허용 편차(± °C)")
    sensitive: bool = Field(description="민감 화물 여부 — True 면 도착 즉시 꽂고 최적화에서 제외")
    block: str = Field(description="야드 블록 위치, 예) R2-07")
    unplugged_minutes_max: int = Field(
        ge=0, description="전원 없이 버틸 수 있는 최대 대기 시간(분) — 순서표 대기 상한"
    )


class WeatherPoint(_Model):
    """시간별 기온 예보 1점."""

    at: datetime = Field(description="예보 시각(정시)")
    temp_c: float = Field(description="외기온(°C)")


class YardTruck(_Model):
    """전기 야드트랙터 1대."""

    truck_id: str = Field(description="트랙터 ID, 예) TR-01")
    battery_kwh: float = Field(gt=0, description="배터리 용량(kWh)")
    soc_start: float = Field(ge=0, le=1, description="작업 전날 마감 시점 충전율(0~1)")
    soc_required: float = Field(ge=0, le=1, description="작업 투입 시 필요한 충전율(0~1)")
    charger_kw: float = Field(gt=0, description="충전기 출력(kW)")
    work_start_slot: Slot = Field(description="작업 투입 슬롯 — 이 전에 충전을 끝내야 한다")


class TariffBand(str, Enum):
    """시간대 구분."""

    OFF_PEAK = "off_peak"  # 경부하
    MID = "mid"            # 중간부하
    PEAK = "peak"          # 최대부하


class Tariff(_Model):
    """
    전기요금표.

    값은 관리자 화면(AD-02)에서 등록한다. 시연판 기본값은 가정값이므로
    assumed=True 로 표시하고, 실제 요금표 확인 뒤 교체한다.
    """

    effective_from: Date = Field(description="적용 시작일")
    band_by_slot: list[TariffBand] = Field(
        min_length=SLOTS_PER_DAY, max_length=SLOTS_PER_DAY, description="슬롯별 시간대 구분(96칸)"
    )
    energy_won_per_kwh: dict[TariffBand, float] = Field(description="시간대별 전력량 요금(원/kWh)")
    demand_won_per_kw: float = Field(description="기본요금 단가(원/kW·월)")
    peak_hours: tuple[int, int] = Field(description="최대부하 시간 [시작 시, 끝 시)")
    assumed: bool = Field(description="True = 시연용 가정값")
    source_note: str = Field(description="출처 또는 가정 설명")


# ──────────────────────────────────────────────────────────────────────
# forecast — AI-01 접안 예측 + AI-02 전력 곡선
# ──────────────────────────────────────────────────────────────────────


class ForecastInput(_Model):
    date: Date = Field(description="예측 대상 날짜(내일)")
    issued_at: datetime = Field(description="예측 실행 시각 — AIS 위치 · 선속을 잰 시점 (보통 전날 16:00)")
    vessels: list[Vessel]
    reefers: list[Reefer]
    weather: list[WeatherPoint]
    base_load_kw: Curve96 | None = Field(
        default=None, description="리퍼 외 터미널 부하(크레인 · 조명 등). 없으면 0 으로 본다"
    )
    trucks: list[YardTruck] = Field(
        default_factory=list, description="전기 야드트랙터 — 기준 관행(작업 직전 충전) 부하를 곡선에 더한다"
    )
    monthly_peak_kw: float | None = Field(
        default=None, ge=0, description="이번 달 지금까지 최대 전력(kW) — 피크 위험 판정 기준"
    )


class EtaFactor(_Model):
    """예측 근거 1개 (SHAP 기여도 상위 3개를 화면에 보여 준다)."""

    name: str = Field(description="특성 이름, 예) 직전 항 출항 지연")
    contribution_h: float = Field(description="지연 기여(시간), 양수 = 늦어지는 쪽")


class VesselEta(_Model):
    vessel_id: str
    eta: datetime = Field(description="예상 접안 시각(점추정)")
    eta_low: datetime = Field(description="오차 구간 이른 쪽")
    eta_high: datetime = Field(description="오차 구간 늦은 쪽 — 순서표 여유 계산에 사용")
    factors: list[EtaFactor] = Field(default_factory=list, max_length=3)


class ForecastOutput(_Model):
    date: Date
    vessel_eta: list[VesselEta]
    load_curve: Curve96 = Field(description="‘들어오는 대로 꽂았을 때’ 터미널 전체 kW 곡선")
    peak_risk: bool = Field(description="최대부하 시간에 월 최대 전력을 넘길 위험")
    peak_slot: Slot = Field(description="최대부하 시간 안에서 전력이 가장 높은 슬롯 — 배지 위치")
    peak_kw: float = Field(description="그 슬롯의 전력(kW)")
    model_version: str = Field(description="예측에 쓴 모델 이름 · 버전")


# ──────────────────────────────────────────────────────────────────────
# baseline — AI-03 기준선
# ──────────────────────────────────────────────────────────────────────


class BaselineRule(str, Enum):
    """기준선 산정 규칙. 정산 근거이므로 규칙 기반만 허용한다."""

    PLUG_ON_ARRIVAL = "plug_on_arrival"  # 내려오는 대로 바로 꽂기


class BaselineInput(_Model):
    """
    기준선 입력.

    forecast.vessel_eta 의 eta 를 도착 시각으로 쓴다. 월 정산 때는 BE 가 같은 형태에
    ‘실제 접안 시각’ 을 넣어 호출한다 — 기준선은 예측이 아니라 실제 도착으로 확정해야 하므로.
    """

    forecast: ForecastOutput
    reefers: list[Reefer]
    weather: list[WeatherPoint]
    trucks: list[YardTruck] = Field(default_factory=list)
    base_load_kw: Curve96 | None = None
    rule: BaselineRule = BaselineRule.PLUG_ON_ARRIVAL


class BaselineOutput(_Model):
    baseline_curve: Curve96
    rule: BaselineRule
    formula: str = Field(description="사람이 읽을 수 있는 산정식 — S-05 · S-07 에 그대로 노출")
    input_hash: str = Field(description="입력값 정규화 JSON 의 SHA-256 — 누구나 재계산 가능")
    params: dict[str, float | str] = Field(description="산정식에 들어간 계수 · 가정값 — 화면에 그대로 노출")


# ──────────────────────────────────────────────────────────────────────
# optimize — AI-04 순서표 최적화 · AI-05 부분 재계산 · AI-09 조정 사유
# ──────────────────────────────────────────────────────────────────────


class Constraints(_Model):
    """안전 원칙. 목적함수 가중치가 아니라 제약식으로 들어간다."""

    max_wait_minutes: int = Field(default=120, ge=0, description="꽂기 전 대기 상한(분)")
    precool_margin_c: float = Field(
        default=0.5, ge=0, description="사전 냉각 시 허용 범위 안쪽으로 남겨 둘 여유(°C)"
    )
    robust_to_eta_error: bool = Field(
        default=True,
        description=(
            "접안 오차 구간 안 어디에 도착해도 안전 제약을 지키도록 풀기. "
            "일찍 오면(eta_low) 더 오래 기다리므로 대기 상한을 eta_low 기준으로 검사하고, "
            "늦게 오면(eta_high) 계획 슬롯에 아직 없으므로 도착 즉시 꽂는다(대기 0)"
        ),
    )
    solver_time_limit_s: float = Field(default=10.0, gt=0, description="MILP 제한 시간 — 넘으면 규칙 기반 대체")


class OptimizeInput(_Model):
    forecast: ForecastOutput
    reefers: list[Reefer]
    trucks: list[YardTruck]
    weather: list[WeatherPoint]
    tariff: Tariff
    constraints: Constraints = Field(default_factory=Constraints)
    base_load_kw: Curve96 | None = Field(default=None, description="리퍼 외 터미널 부하(kW)")
    monthly_peak_kw: float = Field(ge=0, description="이번 달 지금까지의 최대 전력(kW)")
    fixed_until: Slot | None = Field(
        default=None, description="부분 재계산(AI-05): 이 슬롯까지는 기존 결정을 고정"
    )
    previous: OptimizeOutput | None = Field(default=None, description="부분 재계산 시 기존 순서표")


class PlugItem(_Model):
    reefer_id: str
    arrival_slot: Slot = Field(description="야드 도착(하역 완료) 예상 슬롯")
    plug_slot: Slot = Field(description="꽂는 슬롯")
    delay_minutes: int = Field(ge=0, description="도착 뒤 꽂기까지 기다리는 시간(분)")
    precool: bool = Field(description="최대부하 시간 전에 미리 식히는지")


class ChargeItem(_Model):
    truck_id: str
    slot: Slot = Field(description="충전 슬롯")


class SolveMethod(str, Enum):
    MILP = "milp"
    RULE = "rule"  # 시간 초과 · 해 없음 시 대체 — 화면에 ‘규칙 기반’ 표시


class Reason(_Model):
    """컨테이너(또는 트랙터)별 조정 사유 — S-02 에 그대로 보여 준다."""

    target_id: str = Field(description="reefer_id 또는 truck_id")
    action: str = Field(description="조정 종류 — delay(꽂기 미룸) · precool(미리 식힘) · charge_shift(충전 이동)")
    constraint: str = Field(description="걸린 제약 또는 조정 이유")
    shifted_kw: float = Field(description="최대부하 시간에서 옮긴 전력(kW)")
    saved_won: int = Field(description="예상 절감액(원)")


class OptimizeSummary(_Model):
    """기준선 대비 순서표 효과 요약 — S-02 상단 숫자."""

    baseline_cost_won: int = Field(
        description="기준선(바로 꽂기 · 작업 직전 충전)의 하루 비용(원) = 전력량 요금 + 이번 달 최대 전력 초과분 기본요금"
    )
    expected_cost_won: int = Field(description="순서표를 따랐을 때 하루 비용(원), 같은 식")
    baseline_peak_kw: float = Field(description="기준선 최대부하 시간 최대 전력(kW)")
    expected_peak_kw: float = Field(description="순서표 최대부하 시간 최대 전력(kW)")
    shifted_kwh: float = Field(description="최대부하 시간 밖으로 옮긴 사용량(kWh)")
    solver_status: str = Field(description="풀이 상태 — OPTIMAL · FEASIBLE · RULE 등")


class OptimizeOutput(_Model):
    schedule: list[PlugItem]
    charge: list[ChargeItem]
    method: SolveMethod
    expected_curve: Curve96 = Field(description="순서표를 따랐을 때 예상 kW 곡선")
    reasons: list[Reason]
    summary: OptimizeSummary


# 자기 자신(OptimizeOutput)을 참조하므로 정의가 끝난 뒤 다시 해석한다.
OptimizeInput.model_rebuild()


# ──────────────────────────────────────────────────────────────────────
# estimate — AI-07 도입 전 추정 (선택)
# ──────────────────────────────────────────────────────────────────────


class EstimateInput(_Model):
    plug_count: int = Field(gt=0, description="냉동 플러그 수")
    contract_kw: float = Field(gt=0, description="계약전력(kW)")
    runs: int = Field(default=100, ge=1, le=10_000, description="시뮬레이션 반복 횟수")


class EstimateOutput(_Model):
    saving_low: int = Field(description="연 절감액 하한(원)")
    saving_high: int = Field(description="연 절감액 상한(원)")
    assumptions: list[str] = Field(description="계산에 쓴 가정 목록 — 화면에 그대로 노출")
