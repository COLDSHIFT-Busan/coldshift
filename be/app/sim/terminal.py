"""
가상 터미널 (BE-02).

본선 시연에 쓸 ‘내일 하루’ 시나리오를 만든다. 실제 터미널 연동 전까지
AI · BE · FE 가 모두 이 시나리오 하나를 공통 입력으로 쓴다.

같은 날짜 · 같은 시드면 항상 같은 결과가 나온다(결정적 생성).
그래야 기준선 input_hash 와 정산 원본 해시가 재현된다.

근거가 있는 값과 가정값을 구분한다
    근거 있음   냉동 플러그 2,289구 (PNIT 공개 수치, 기능명세서 05 데이터 항목)
                최대부하 시간 18~21시 · 충전 이동 시간 9~15시 (기능명세서 OP-03 · OP-04)
    가정값      선박 · 컨테이너 · 기온 · 트랙터 · 요금 단가 · 계약전력 · 리퍼 외 부하
                → ASSUMPTIONS 에 모아 두고 시나리오 JSON 과 화면에 함께 내보낸다
"""

from __future__ import annotations

import math
import random
from datetime import date, datetime, time, timedelta

from coldshift_ai.contracts import (
    CargoClass,
    Reefer,
    Tariff,
    TariffBand,
    Vessel,
    WeatherPoint,
    YardTruck,
)
from coldshift_ai.timeslots import KST, SLOT_MINUTES, SLOTS_PER_DAY, hour_to_slot

from .scenario import DemoEvent, Scenario, TerminalInfo

# 기본 난수 시드. 바꾸면 컨테이너 구성이 달라지므로 시연 직전에는 고정해 둔다.
DEFAULT_SEED = 20261210

# 부산신항 대략 위치(지도 중심). 가상 항적의 기준점으로만 쓴다.
PORT_LAT = 35.075
PORT_LON = 128.830

# 시나리오 기준 시각 — ‘전날 16:00’ 에 예측을 돌린다 (OP-03)
FORECAST_RUN_HOUR = 16

# 화면 · 문서에 그대로 노출할 가정 목록
ASSUMPTIONS: list[str] = [
    "선박 6척 · 선박명 · 접안 시각 · 위치는 시연용 가상값",
    "컨테이너 화물 구성(냉동 55% · 냉장 35% · 열대 10%)과 설정 온도는 가상값",
    "기온은 12월 부산 날씨를 흉내 낸 가상 곡선 (기상청 예보 연동 전)",
    "전기요금 단가 · 시간대 경계(최대부하 18~21시 제외)는 가정값 — 실제 요금표 확인 후 교체",
    "계약전력 · 리퍼 외 터미널 부하 · 이번 달 최대 전력은 가정값",
    "전기 야드트랙터 8대 · 배터리 · 충전기 출력은 가정값",
]


# ──────────────────────────────────────────────────────────────────────
# 선박
# ──────────────────────────────────────────────────────────────────────

# (ID, 표시명, 선석, 스케줄 접안 시:분, 선속 kn, 접근 방위°, 직전 항 지연 h, 냉동 컨테이너 수)
#
# 접안 시각을 16~20시에 몰아 두어 ‘들어오는 대로 꽂으면’ 19시 전후에
# 피크가 생기도록 설계했다 — 시연 1장면 「내일 19시 피크 위험」.
# 방위는 부두에서 본 배의 방향(북=0°, 시계 방향). 남해 · 대한해협 쪽에서 들어온다.
_VESSEL_TABLE: list[tuple[str, str, str, tuple[int, int], float, float, float, int]] = [
    ("VSL-01", "MV GARAM",   "B1", (6, 30),  15.0, 200.0,  0.0, 120),
    ("VSL-02", "MV NURI",    "B2", (11, 0),  14.5, 185.0,  0.5,  90),
    ("VSL-03", "MV HAEON",   "B3", (16, 30), 16.0, 170.0,  1.2, 210),
    ("VSL-04", "MV BITSAEM", "B1", (18, 0),  15.5, 150.0,  0.3, 260),
    ("VSL-05", "MV SORA",    "B2", (19, 30), 14.0, 210.0,  2.0, 180),
    ("VSL-06", "MV DAON",    "B4", (22, 0),  13.5, 140.0, -0.2, 140),
]


def _offset_position(distance_nm: float, bearing_deg: float) -> tuple[float, float]:
    """
    부두에서 방위 · 거리만큼 떨어진 위경도.

    1해리 ≈ 위도 1분(1/60°) 근사를 쓴다. 수백 해리 이내 시연용 지도에는 충분하다.
    """
    rad = math.radians(bearing_deg)
    dlat = distance_nm * math.cos(rad) / 60.0
    dlon = distance_nm * math.sin(rad) / (60.0 * math.cos(math.radians(PORT_LAT)))
    return round(PORT_LAT + dlat, 5), round(PORT_LON + dlon, 5)


def _build_vessels(day: date, now: datetime) -> list[Vessel]:
    vessels: list[Vessel] = []
    for vid, name, berth, (hh, mm), speed, bearing, delay, count in _VESSEL_TABLE:
        eta = datetime.combine(day, time(hh, mm), tzinfo=KST)
        # 남은 거리 = 선속 × (스케줄 접안까지 남은 시간). 스케줄대로 온다고 가정한 위치다.
        # 지연 보정(AI-01)은 이 위치 · 선속 · 직전 항 지연으로 다시 계산한다.
        hours_left = max(0.0, (eta - now).total_seconds() / 3600)
        remaining = round(speed * hours_left, 1)
        lat, lon = _offset_position(remaining, bearing)
        vessels.append(
            Vessel(
                vessel_id=vid,
                name=name,
                berth=berth,
                schedule_eta=eta,
                lat=lat,
                lon=lon,
                speed_kn=speed,
                remaining_nm=remaining,
                prev_port_delay_h=delay,
                reefer_count=count,
            )
        )
    return vessels


# ──────────────────────────────────────────────────────────────────────
# 냉동 컨테이너
# ──────────────────────────────────────────────────────────────────────

# 화물 등급별 (설정 온도 후보, 허용 편차 후보, 전원 없이 버티는 시간 분)
_CARGO_PROFILE: dict[CargoClass, tuple[list[float], list[float], int]] = {
    CargoClass.FROZEN: ([-25.0, -20.0, -18.0], [2.0], 240),
    CargoClass.CHILLED: ([-1.0, 0.0, 2.0, 4.0, 5.0], [1.0, 1.0, 0.5], 120),
    CargoClass.TROPICAL: ([12.0, 13.0, 14.0], [1.0], 90),
}

# 민감 화물은 대기 상한을 짧게 둔다 — 사실상 도착 즉시 꽂는다
_SENSITIVE_WAIT_MINUTES = 30

# 야드 냉동 블록: R1~R4, 각 블록 20열
_YARD_BLOCKS = [f"R{b}-{row:02d}" for b in range(1, 5) for row in range(1, 21)]


def _pick_cargo(rng: random.Random) -> CargoClass:
    r = rng.random()
    if r < 0.55:
        return CargoClass.FROZEN
    if r < 0.90:
        return CargoClass.CHILLED
    return CargoClass.TROPICAL


def _build_reefers(vessels: list[Vessel], rng: random.Random) -> list[Reefer]:
    reefers: list[Reefer] = []
    seq = 1
    for v in vessels:
        for _ in range(v.reefer_count):
            cargo = _pick_cargo(rng)
            temps, tols, wait_max = _CARGO_PROFILE[cargo]
            tol = rng.choice(tols)
            # 민감 화물 정의: 허용 편차 0.5 °C 이하 냉장, 또는 열대 과일
            sensitive = tol <= 0.5 or cargo is CargoClass.TROPICAL
            reefers.append(
                Reefer(
                    reefer_id=f"RF-{seq:04d}",
                    vessel_id=v.vessel_id,
                    size_ft=40 if rng.random() < 0.8 else 20,
                    cargo_class=cargo,
                    set_temp_c=rng.choice(temps),
                    tolerance_c=tol,
                    sensitive=sensitive,
                    block=rng.choice(_YARD_BLOCKS),
                    unplugged_minutes_max=_SENSITIVE_WAIT_MINUTES if sensitive else wait_max,
                )
            )
            seq += 1
    return reefers


# ──────────────────────────────────────────────────────────────────────
# 기온 · 트랙터 · 리퍼 외 부하 · 요금표
# ──────────────────────────────────────────────────────────────────────

# 가상 기온 곡선 파라미터: 05시 최저, 15시 최고
_TEMP_MIN_C, _TEMP_MAX_C = 2.0, 9.0
_TEMP_MIN_HOUR, _TEMP_MAX_HOUR = 5, 15


def _temp_at(hour: int) -> float:
    """
    hour 시의 가상 기온.

    05→15시(10시간) 동안 반코사인으로 오르고, 15→다음 날 05시(14시간) 동안 내려간다.
    """
    mid = (_TEMP_MIN_C + _TEMP_MAX_C) / 2
    amp = (_TEMP_MAX_C - _TEMP_MIN_C) / 2
    if _TEMP_MIN_HOUR <= hour <= _TEMP_MAX_HOUR:
        progress = (hour - _TEMP_MIN_HOUR) / (_TEMP_MAX_HOUR - _TEMP_MIN_HOUR)
        return mid - amp * math.cos(progress * math.pi)
    since_peak = (hour - _TEMP_MAX_HOUR) % 24
    return mid + amp * math.cos(since_peak / 14 * math.pi)


def _build_weather(day: date) -> list[WeatherPoint]:
    """시간별 기온 24점(가상). 기상청 단기예보 연동(BE-01) 전까지 쓰는 자리표시 값."""
    return [
        WeatherPoint(at=datetime.combine(day, time(h, 0), tzinfo=KST), temp_c=round(_temp_at(h), 1))
        for h in range(24)
    ]


def _build_trucks(rng: random.Random) -> list[YardTruck]:
    """
    야간 작업조 전기 야드트랙터 8대 (가정값).

    20:00 에 투입되므로 그 전에 충전을 끝내야 한다. 기준 관행은 투입 직전
    (18:30 전후 ~ 20:00) 연속 충전이고, 순서표는 이를 9~15시로 옮긴다(OP-04).
    """
    return [
        YardTruck(
            truck_id=f"TR-{i:02d}",
            battery_kwh=350.0,
            soc_start=round(rng.uniform(0.20, 0.40), 2),
            soc_required=0.90,
            charger_kw=150.0,
            work_start_slot=hour_to_slot(20),
        )
        for i in range(1, 9)
    ]


def _build_base_load() -> list[float]:
    """
    리퍼를 뺀 터미널 부하(크레인 · 조명 · 건물) 96칸, 가정값.
    주간 작업(07~19시) 1,800 kW, 야간 1,300 kW, 17~07시 조명 +250 kW.
    """
    curve: list[float] = []
    for slot in range(SLOTS_PER_DAY):
        hour = slot * SLOT_MINUTES // 60
        kw = 1800.0 if 7 <= hour < 19 else 1300.0
        if hour >= 17 or hour < 7:
            kw += 250.0
        curve.append(kw)
    return curve


def build_tariff(effective_from: date) -> Tariff:
    """
    전기요금표 (가정값).

    근거 있는 값은 최대부하 시간 18~21시뿐이다(기능명세서 OP-03).
    경부하 · 중간부하 경계와 모든 단가는 가정값이며 AD-02 관리자 화면에서 교체한다.
    """
    peak = (18, 21)
    bands: list[TariffBand] = []
    for slot in range(SLOTS_PER_DAY):
        hour = slot * SLOT_MINUTES // 60
        if peak[0] <= hour < peak[1]:
            bands.append(TariffBand.PEAK)
        elif hour >= 22 or hour < 8:
            bands.append(TariffBand.OFF_PEAK)
        else:
            bands.append(TariffBand.MID)
    return Tariff(
        effective_from=effective_from,
        band_by_slot=bands,
        energy_won_per_kwh={
            TariffBand.OFF_PEAK: 95.0,
            TariffBand.MID: 145.0,
            TariffBand.PEAK: 210.0,
        },
        demand_won_per_kw=8320.0,
        peak_hours=peak,
        assumed=True,
        source_note="가정값 — 한전 산업용(을) 2026.4.16 개편 요금표 확인 후 교체 (최대부하 18~21시만 명세 근거)",
    )


# ──────────────────────────────────────────────────────────────────────
# 시나리오 조립
# ──────────────────────────────────────────────────────────────────────


def build_scenario(day: date, seed: int = DEFAULT_SEED) -> Scenario:
    """
    `day` 하루를 위한 가상 터미널 시나리오를 만든다.

    Args:
        day:  예측 · 순서표 대상 날짜(‘내일’)
        seed: 난수 시드. 같은 값이면 같은 시나리오

    Returns:
        Scenario — AI forecast 입력과 정산 · 화면에 필요한 값을 모두 담는다
    """
    rng = random.Random(seed)
    # 예측 실행 시각 = 전날 16:00
    now = datetime.combine(day - timedelta(days=1), time(FORECAST_RUN_HOUR, 0), tzinfo=KST)

    vessels = _build_vessels(day, now)
    reefers = _build_reefers(vessels, rng)

    return Scenario(
        date=day,
        generated_at=now,
        seed=seed,
        terminal=TerminalInfo(
            terminal_id="T-DEMO",
            name="가상 터미널 (부산신항 공개 수치 기반)",
            plug_count=2289,
            contract_kw=6000.0,
            monthly_peak_kw=4700.0,
        ),
        vessels=vessels,
        reefers=reefers,
        weather=_build_weather(day),
        trucks=_build_trucks(rng),
        base_load_kw=_build_base_load(),
        tariff=build_tariff(date(2026, 4, 16)),
        demo_events=[
            # 시연 3장면: 한 척 접안이 늦어짐 → 부분 재계산(OP-06 · AI-05)
            DemoEvent(
                event_id="EV-DELAY-01",
                vessel_id="VSL-04",
                kind="eta_delay",
                delay_minutes=120,
                note="VSL-04 직전 항 출항 지연으로 접안 2시간 늦어짐 (시연용)",
            )
        ],
        assumptions=ASSUMPTIONS,
    )
