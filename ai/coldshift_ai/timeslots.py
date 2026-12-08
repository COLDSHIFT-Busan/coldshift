"""
15분 슬롯 규약.

COLDSHIFT 의 모든 하루 단위 곡선(전력 곡선 · 기준선 · 조정 뒤 곡선)은
00:00 부터 15분 간격으로 자른 96개 슬롯으로 표현한다.

    슬롯 번호 0  = 00:00 ~ 00:15
    슬롯 번호 72 = 18:00 ~ 18:15   (최대부하 시간 시작)
    슬롯 번호 95 = 23:45 ~ 24:00

시각은 모두 한국 표준시(KST, UTC+09:00) 기준이다.
AI · BE · FE 가 같은 규약을 쓰도록 이 모듈 하나에서만 정의한다.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

# 한국 표준시. 서머타임이 없으므로 고정 오프셋으로 충분하다.
KST = timezone(timedelta(hours=9), name="KST")

# 슬롯 한 칸의 길이(분)와 하루 슬롯 수
SLOT_MINUTES = 15
SLOTS_PER_DAY = 24 * 60 // SLOT_MINUTES  # 96

# 슬롯 한 칸의 길이(시간). kW × 시간 = kWh 환산에 쓴다.
SLOT_HOURS = SLOT_MINUTES / 60  # 0.25


def hour_to_slot(hour: int, minute: int = 0) -> int:
    """시:분 → 슬롯 번호. 예) 18:00 → 72, 09:30 → 38."""
    if not (0 <= hour <= 24 and 0 <= minute < 60):
        raise ValueError(f"잘못된 시각: {hour}:{minute}")
    return (hour * 60 + minute) // SLOT_MINUTES


def slot_to_time(slot: int) -> time:
    """슬롯 번호 → 슬롯 시작 시각. 예) 72 → 18:00."""
    _check_slot(slot)
    minutes = slot * SLOT_MINUTES
    return time(hour=minutes // 60, minute=minutes % 60)


def slot_start(day: date, slot: int) -> datetime:
    """특정 날짜의 슬롯 시작 시각(KST, timezone 포함)."""
    _check_slot(slot)
    base = datetime.combine(day, time(0, 0), tzinfo=KST)
    return base + timedelta(minutes=slot * SLOT_MINUTES)


def datetime_to_slot(dt: datetime, day: date) -> int:
    """
    시각 → 해당 날짜 기준 슬롯 번호.

    전날이면 0, 다음 날이면 95 로 잘라 낸다(clamp).
    배가 자정 전후로 도착하는 경우 곡선 범위를 벗어나지 않게 하기 위함이다.
    """
    local = dt.astimezone(KST)
    base = datetime.combine(day, time(0, 0), tzinfo=KST)
    slot = int((local - base).total_seconds() // (SLOT_MINUTES * 60))
    return max(0, min(SLOTS_PER_DAY - 1, slot))


def slot_range(start_hour: int, end_hour: int) -> range:
    """
    [시작 시, 끝 시) 구간에 해당하는 슬롯 범위.

    예) slot_range(18, 21) → 72 ~ 83  (최대부하 시간 18~21시, 12칸)
    """
    return range(hour_to_slot(start_hour), hour_to_slot(end_hour))


def _check_slot(slot: int) -> None:
    if not (0 <= slot < SLOTS_PER_DAY):
        raise ValueError(f"슬롯 번호는 0~{SLOTS_PER_DAY - 1} 사이여야 합니다: {slot}")
