"""
1단계 계약 테스트 — 슬롯 규약 · 해시 규칙 · 모델 검증이 의도대로 동작하는지 확인한다.
"""

from datetime import date, datetime

import pytest
from pydantic import ValidationError

from coldshift_ai.contracts import BaselineOutput, BaselineRule
from coldshift_ai.hashing import canonical_json, sha256_hex
from coldshift_ai.timeslots import (
    KST,
    SLOTS_PER_DAY,
    datetime_to_slot,
    hour_to_slot,
    slot_range,
    slot_start,
    slot_to_time,
)


class TestTimeslots:
    def test_하루는_96칸(self):
        assert SLOTS_PER_DAY == 96

    def test_최대부하_시간_18_21시는_72부터_83까지(self):
        peak = slot_range(18, 21)
        assert (peak.start, peak.stop - 1, len(peak)) == (72, 83, 12)

    def test_시각_슬롯_왕복_변환(self):
        assert hour_to_slot(9, 30) == 38
        assert slot_to_time(38).strftime("%H:%M") == "09:30"

    def test_다른_날짜_시각은_양끝으로_잘린다(self):
        day = date(2026, 12, 10)
        assert datetime_to_slot(datetime(2026, 12, 9, 23, 0, tzinfo=KST), day) == 0
        assert datetime_to_slot(datetime(2026, 12, 11, 1, 0, tzinfo=KST), day) == 95

    def test_슬롯_시작_시각은_KST(self):
        assert slot_start(date(2026, 12, 10), 72).isoformat() == "2026-12-10T18:00:00+09:00"

    def test_범위_밖_슬롯은_오류(self):
        with pytest.raises(ValueError):
            slot_to_time(96)


class TestHashing:
    def test_키_순서와_무관하게_같은_해시(self):
        assert sha256_hex({"b": 1, "a": "가"}) == sha256_hex({"a": "가", "b": 1})

    def test_정규화_문자열은_공백_없이_한글_그대로(self):
        assert canonical_json({"b": 1, "a": "가"}) == '{"a":"가","b":1}'

    def test_해시는_소문자_16진수_64자(self):
        h = sha256_hex({"x": 1})
        assert len(h) == 64 and h == h.lower()


class TestContracts:
    def test_곡선_길이가_96이_아니면_거부(self):
        with pytest.raises(ValidationError):
            BaselineOutput(
                baseline_curve=[0.0] * 95,
                rule=BaselineRule.PLUG_ON_ARRIVAL,
                formula="-",
                input_hash="0" * 64,
            )

    def test_정의되지_않은_필드는_거부(self):
        with pytest.raises(ValidationError):
            BaselineOutput(
                baseline_curve=[0.0] * 96,
                rule=BaselineRule.PLUG_ON_ARRIVAL,
                formula="-",
                input_hash="0" * 64,
                unknown=1,
            )


# ── 머클 트리 (정산 원본의 일별 기준선 입력 묶음) ──


def _leaves(n: int) -> list[str]:
    """테스트용 잎 — 날짜 문자열의 SHA-256"""
    import hashlib

    return [hashlib.sha256(f"day-{i}".encode()).hexdigest() for i in range(n)]


@pytest.mark.parametrize("n", [1, 2, 3, 5, 30, 31])
def test_머클_증명은_모든_잎에서_루트를_재현한다(n):
    from coldshift_ai.hashing import merkle_proof, merkle_root, verify_merkle_proof

    leaves = _leaves(n)
    root = merkle_root(leaves)
    for i, leaf in enumerate(leaves):
        assert verify_merkle_proof(leaf, merkle_proof(leaves, i), root)


def test_머클_잎이_하나라도_바뀌면_루트와_증명이_깨진다():
    from coldshift_ai.hashing import merkle_proof, merkle_root, verify_merkle_proof

    leaves = _leaves(30)
    root = merkle_root(leaves)
    tampered = list(leaves)
    tampered[7] = _leaves(31)[30]
    assert merkle_root(tampered) != root
    assert not verify_merkle_proof(tampered[7], merkle_proof(leaves, 7), root)
    # 30일이면 증명 길이는 5 (30 → 15 → 8 → 4 → 2 → 1)
    assert len(merkle_proof(leaves, 0)) == 5
