"""
정산 · 기록 API — S-05 월 정산, S-07 검증.

    GET /settlements                운영사 · 투자자
    GET /settlements/{month}        운영사 · 투자자
    GET /records                    누구나
    GET /records/{month}            누구나 — 해시 · tx 서명 · 원본 주소
    GET /records/{month}/original   누구나 — 원본 파일 (해시 대상 바이트 그대로)
    GET /records/{month}/proof      누구나 — 하루치 기준선 입력의 머클 포함 증명 (?date=YYYY-MM-DD)
"""

from __future__ import annotations

import os

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse

from ..deps import Actor, get_actor, require
from coldshift_ai.hashing import merkle_proof

from ..models import MerkleProofView, RecordView, Role, SettlementRecord
from ..store import Store, get_store

router = APIRouter(tags=["settlement"])

# 솔라나 Devnet 탐색기 — tx 서명이 붙으면 링크를 만든다
EXPLORER = "https://explorer.solana.com/tx/{sig}?cluster=devnet"


def _record_view(rec: SettlementRecord) -> RecordView:
    return RecordView(
        month=rec.month,
        version=rec.version,
        original_hash=rec.original_hash,
        original_url=f"/records/{rec.month}/original",
        baseline_merkle_root=rec.baseline_merkle_root,
        prev_hash=rec.prev_hash,
        tx_signature=rec.tx_signature,
        explorer_url=EXPLORER.format(sig=rec.tx_signature) if rec.tx_signature else None,
    )


@router.get("/settlements", response_model=list[SettlementRecord])
def list_settlements(_: Actor = Depends(require(Role.INVESTOR)), store: Store = Depends(get_store)):
    return [v[-1] for _, v in sorted(store.settlements.items())]


@router.get("/settlements/{month}", response_model=SettlementRecord)
def get_settlement(month: str, _: Actor = Depends(require(Role.INVESTOR)), store: Store = Depends(get_store)):
    """S-05 — 기준선 vs 실측, 절감액 분해, 배분 순서, 기록 해시 · tx."""
    rec = store.latest_settlement(month)
    if rec is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{month} 정산은 아직 없습니다 (매달 초 확정)")
    return rec


@router.get("/records", response_model=list[RecordView])
def list_records(_: Actor = Depends(get_actor), store: Store = Depends(get_store)):
    """S-07 월별 기록 목록 — 확정된 정산만."""
    return [_record_view(r) for r in store.confirmed_settlements()]


@router.get("/records/{month}", response_model=RecordView)
def get_record(month: str, _: Actor = Depends(get_actor), store: Store = Depends(get_store)):
    """SV-07 — 누구나 원본 해시와 온체인 기록을 대조한다."""
    rec = next((r for r in store.confirmed_settlements() if r.month == month), None)
    if rec is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{month} 확정 기록이 없습니다")
    return _record_view(rec)


@router.get("/records/{month}/original")
def get_original(month: str, store: Store = Depends(get_store)):
    """원본 파일 — 바이트를 바꾸지 않고 그대로 내려 준다 (브라우저 SHA-256 == original_hash)."""
    rec = next((r for r in store.confirmed_settlements() if r.month == month), None)
    if rec is None or not os.path.exists(rec.original_path):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "원본 파일이 없습니다")
    return FileResponse(rec.original_path, media_type="application/json",
                        filename=f"coldshift_settlement_{month}_v{rec.version}.json")


@router.get("/records/{month}/proof", response_model=MerkleProofView)
def get_proof(month: str, date: str, store: Store = Depends(get_store)):
    """
    하루치 기준선 입력 해시가 그 달 머클 루트에 들어 있다는 증명.

    검증하는 쪽은 잎에서 시작해 형제 해시를 차례로 이어 붙여(side 쪽에) 루트를 다시 계산하고,
    정산 원본 · 체인 Memo 의 루트와 같은지 본다. 계산은 브라우저가 한다(S-07).
    """
    rec = next((r for r in store.confirmed_settlements() if r.month == month), None)
    if rec is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{month} 확정 기록이 없습니다")
    dates = [d["date"] for d in rec.daily]
    if date not in dates:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{month} 정산에 {date} 기록이 없습니다")
    i = dates.index(date)
    return MerkleProofView(month=month, version=rec.version, date=date, leaf=rec.baseline_input_hashes[i], index=i,
                           proof=merkle_proof(rec.baseline_input_hashes, i), root=rec.baseline_merkle_root)
