"""
요금 계산 — 순서표 목적함수와 절감 요약에 쓰는 하루 비용.

    하루 비용 = Σ_t 전력(t) × 0.25h × 시간대 요금(t)                     ← 전력량 요금
              + max(0, 당일 최대 전력 − 이번 달 최대 전력) × 기본요금 단가   ← 기본요금 증가분

기능명세서 SV-03 의 절감액 식(최대부하 시간 사용량 감소분 × 시간대 요금 + 최대수요전력 감소분 ×
기본요금 단가)을 하루 단위로 옮긴 것이다. 전 시간대 요금을 모두 넣어, 피크에서 뺀 부하를
더 비싼 시간대로 옮기는 해가 나오지 않게 한다.

월 정산(BE 정산 엔진)은 실측 기준으로 따로 계산한다 — 여기 값은 ‘예상’ 이다.
"""

from __future__ import annotations

import numpy as np

from .contracts import Tariff
from .timeslots import SLOT_HOURS, slot_range


def price_by_slot(tariff: Tariff) -> np.ndarray:
    """슬롯별 전력량 요금(원/kWh) 96칸."""
    return np.array([tariff.energy_won_per_kwh[b] for b in tariff.band_by_slot], dtype=float)


def peak_slots(tariff: Tariff) -> range:
    """최대부하 시간 슬롯 범위 (예: 18~21시 → 72~83)."""
    return slot_range(*tariff.peak_hours)


def energy_cost_won(curve: np.ndarray, tariff: Tariff) -> float:
    """전력량 요금(원)."""
    return float(np.dot(curve, price_by_slot(tariff)) * SLOT_HOURS)


def demand_cost_won(curve: np.ndarray, tariff: Tariff, monthly_peak_kw: float) -> float:
    """이번 달 최대 전력을 넘긴 만큼의 기본요금 증가분(원)."""
    return max(0.0, float(curve.max()) - monthly_peak_kw) * tariff.demand_won_per_kw


def day_cost_won(curve: np.ndarray, tariff: Tariff, monthly_peak_kw: float) -> float:
    """하루 비용(원) = 전력량 요금 + 기본요금 증가분."""
    return energy_cost_won(curve, tariff) + demand_cost_won(curve, tariff, monthly_peak_kw)


def peak_energy_kwh(curve: np.ndarray, tariff: Tariff) -> float:
    """최대부하 시간 사용량(kWh)."""
    rng = peak_slots(tariff)
    return float(curve[rng.start : rng.stop].sum() * SLOT_HOURS)
