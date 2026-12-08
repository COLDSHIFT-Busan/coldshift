"""
AI 테스트 공용 입력 — BE 가상 터미널에 기대지 않는 작은 합성 데이터.

배 2척(15:00 · 18:00 접안), 컨테이너 80대, 트랙터 2대. 18시 접안 배가 피크를 만들도록 짰다.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

import pytest

from coldshift_ai.contracts import (
    CargoClass,
    ForecastInput,
    Reefer,
    Tariff,
    TariffBand,
    Vessel,
    WeatherPoint,
    YardTruck,
)
from coldshift_ai.timeslots import KST, SLOTS_PER_DAY, hour_to_slot

DAY = date(2026, 12, 10)
ISSUED = datetime.combine(DAY - timedelta(days=1), time(16, 0), tzinfo=KST)


def _vessel(vid: str, hh: int, count: int, delay: float) -> Vessel:
    eta = datetime.combine(DAY, time(hh, 0), tzinfo=KST)
    hours = (eta - ISSUED).total_seconds() / 3600
    return Vessel(
        vessel_id=vid, name=vid, berth="B1", schedule_eta=eta,
        lat=34.0, lon=128.8, speed_kn=15.0, remaining_nm=15.0 * hours,
        prev_port_delay_h=delay, reefer_count=count,
    )


@pytest.fixture
def day() -> date:
    return DAY


@pytest.fixture
def vessels() -> list[Vessel]:
    return [_vessel("V1", 15, 30, 0.0), _vessel("V2", 18, 50, 0.0)]


@pytest.fixture
def reefers(vessels) -> list[Reefer]:
    out: list[Reefer] = []
    seq = 1
    for v in vessels:
        for k in range(v.reefer_count):
            sensitive = k % 10 == 0  # 10대 중 1대는 민감 화물
            out.append(
                Reefer(
                    reefer_id=f"R{seq:03d}", vessel_id=v.vessel_id, size_ft=40,
                    cargo_class=CargoClass.CHILLED if sensitive else CargoClass.FROZEN,
                    set_temp_c=2.0 if sensitive else -20.0,
                    tolerance_c=0.5 if sensitive else 2.0,
                    sensitive=sensitive, block="R1-01",
                    unplugged_minutes_max=30 if sensitive else 240,
                )
            )
            seq += 1
    return out


@pytest.fixture
def weather() -> list[WeatherPoint]:
    return [WeatherPoint(at=datetime.combine(DAY, time(h, 0), tzinfo=KST), temp_c=5.0) for h in range(24)]


@pytest.fixture
def trucks() -> list[YardTruck]:
    return [
        YardTruck(truck_id=f"T{i}", battery_kwh=300, soc_start=0.3, soc_required=0.9,
                  charger_kw=150, work_start_slot=hour_to_slot(20))
        for i in (1, 2)
    ]


@pytest.fixture
def tariff() -> Tariff:
    bands = []
    for s in range(SLOTS_PER_DAY):
        h = s // 4
        bands.append(TariffBand.PEAK if 18 <= h < 21 else TariffBand.OFF_PEAK if (h >= 22 or h < 8) else TariffBand.MID)
    return Tariff(
        effective_from=date(2026, 4, 16), band_by_slot=bands,
        energy_won_per_kwh={TariffBand.OFF_PEAK: 95, TariffBand.MID: 145, TariffBand.PEAK: 210},
        demand_won_per_kw=8320, peak_hours=(18, 21), assumed=True, source_note="테스트",
    )


@pytest.fixture
def base_load() -> list[float]:
    return [300.0] * SLOTS_PER_DAY


@pytest.fixture
def forecast_input(vessels, reefers, weather, trucks, base_load) -> ForecastInput:
    return ForecastInput(
        date=DAY, issued_at=ISSUED, vessels=vessels, reefers=reefers, weather=weather,
        base_load_kw=base_load, trucks=trucks, monthly_peak_kw=500.0,
    )
