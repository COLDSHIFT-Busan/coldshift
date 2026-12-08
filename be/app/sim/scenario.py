"""
가상 터미널 시나리오 모델.

terminal.py 가 만드는 ‘내일 하루’ 묶음의 형태를 정의한다.
AI 입력(ForecastInput · OptimizeInput)은 이 모델에서 필요한 필드만 골라 만든다.
"""

from __future__ import annotations

from datetime import date as Date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from coldshift_ai.contracts import (
    BaselineInput,
    Curve96,
    ForecastInput,
    ForecastOutput,
    OptimizeInput,
    Reefer,
    Tariff,
    Vessel,
    WeatherPoint,
    YardTruck,
)


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TerminalInfo(_Model):
    """터미널 기본 정보 (AD-01 에서 등록하는 값의 시연판 기본값)."""

    terminal_id: str
    name: str
    plug_count: int = Field(description="냉동 플러그 수 — PNIT 공개 수치 2,289구")
    contract_kw: float = Field(description="계약전력(kW) — 가정값")
    monthly_peak_kw: float = Field(description="이번 달 지금까지 최대 전력(kW) — 가정값")


class DemoEvent(_Model):
    """시연 중 버튼 하나로 발생시키는 이벤트 (FE-04 재계산 배너)."""

    event_id: str
    vessel_id: str
    kind: Literal["eta_delay"]
    delay_minutes: int = Field(description="접안 지연(분)")
    note: str


class Scenario(_Model):
    date: Date = Field(description="대상 날짜(내일)")
    generated_at: datetime = Field(description="생성 기준 시각 — 전날 16:00")
    seed: int
    terminal: TerminalInfo
    vessels: list[Vessel]
    reefers: list[Reefer]
    weather: list[WeatherPoint]
    trucks: list[YardTruck]
    base_load_kw: Curve96 = Field(description="리퍼 외 터미널 부하 96칸(kW)")
    tariff: Tariff
    demo_events: list[DemoEvent]
    assumptions: list[str] = Field(description="가정값 목록 — 화면 모서리 ‘시연판’ 표시와 함께 노출")

    def to_optimize_input(self, forecast: ForecastOutput, **kwargs) -> OptimizeInput:
        """forecast 결과와 함께 AI optimize 호출용 입력을 만든다. kwargs 는 constraints · fixed_until 등."""
        return OptimizeInput(
            forecast=forecast,
            reefers=self.reefers,
            trucks=self.trucks,
            weather=self.weather,
            tariff=self.tariff,
            base_load_kw=self.base_load_kw,
            monthly_peak_kw=self.terminal.monthly_peak_kw,
            **kwargs,
        )

    def to_baseline_input(self, forecast: ForecastOutput) -> BaselineInput:
        """forecast 결과(또는 실제 접안 시각을 넣은 같은 형태)로 기준선 입력을 만든다."""
        return BaselineInput(
            forecast=forecast,
            reefers=self.reefers,
            weather=self.weather,
            trucks=self.trucks,
            base_load_kw=self.base_load_kw,
        )

    def to_forecast_input(self) -> ForecastInput:
        """AI forecast 호출용 입력으로 변환한다."""
        return ForecastInput(
            date=self.date,
            issued_at=self.generated_at,
            vessels=self.vessels,
            reefers=self.reefers,
            weather=self.weather,
            base_load_kw=self.base_load_kw,
            trucks=self.trucks,
            monthly_peak_kw=self.terminal.monthly_peak_kw,
        )
