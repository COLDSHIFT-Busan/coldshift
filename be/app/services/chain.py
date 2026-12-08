"""
체인 연동 — BE-10 · SV-06.

BE 는 솔라나에 직접 쓰지 않는다(쓰기는 chain/ 스크립트가 운영자 키로 한다). BE 가 하는 일은 둘이다.

verify_memo_tx
    tx 서명이 등록될 때, 넘겨받은 서명을 그대로 믿지 않고 체인에서 그 트랜잭션을 직접 읽는다.
      · finalized(되돌릴 수 없는 단계)인지
      · 실패한 트랜잭션이 아닌지
      · 운영자 공개키가 서명했는지 — Memo 본문은 누구나 똑같이 보낼 수 있으므로 「누가」를 따로 본다
      · Memo 프로그램으로 보낸 명령의 본문이 「coldshift:settlement:<월>:v<버전>:<원본 지문>:<머클 루트>」 와
        정확히 같은지. 로그 문자열은 다른 프로그램이 흉내 낼 수 있어 쓰지 않고, 명령 데이터를 직접 디코딩한다
    하나라도 다르면 등록을 거절한다.

apply_deployment
    시연 초기화는 메모리 저장소를 비우므로 mint 주소 · tx 서명도 사라진다.
    chain/deployments/devnet.json(공개값 기록)을 다시 읽어, 지문이 같은 확정 정산에만 서명을 붙인다.
    정산 원본은 같은 입력이면 같은 바이트가 나오므로(시각 등 변하는 값 없음) 초기화 뒤에도 지문이 같다.
"""

from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.request

from fastapi import HTTPException, status

from .. import config
from ..models import AuditEntry
from ..store import Store

log = logging.getLogger(__name__)

# Memo 프로그램 주소 — chain/scripts/lib.ts MEMO_PROGRAMS 와 같은 목록
MEMO_PROGRAMS = frozenset({
    "Memo4c2pN8afCj432Lb7RMVKi9PbQnnW7ewFFaV3oAH",  # @solana/spl-memo 0.3 기본값
    "MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr",  # Memo v2
    "Memo1UhkJRfHyvLMcVucJwxXeuD728EqVDDwQDxFMNo",  # Memo v1
})

_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def _b58decode(s: str) -> bytes:
    """base58 → 바이트 (RPC 가 명령 데이터를 base58 로 준다). 앞의 '1' 은 0 바이트"""
    n = 0
    for ch in s:
        n = n * 58 + _B58.index(ch)
    body = n.to_bytes((n.bit_length() + 7) // 8, "big") if n else b""
    return b"\x00" * (len(s) - len(s.lstrip("1"))) + body


def _operator_pubkey() -> str | None:
    """대조 기준 운영자 공개키 — 환경 변수 우선, 없으면 공개 배포 기록의 operator"""
    if config.OPERATOR_PUBKEY:
        return config.OPERATOR_PUBKEY
    try:
        with open(config.CHAIN_FILE, encoding="utf-8") as fp:
            return json.load(fp).get("operator")
    except (OSError, json.JSONDecodeError):
        return None


def parse_memo_tx(tx: dict) -> tuple[list[str], list[str]]:
    """
    getTransaction(encoding=json) 결과 → (서명자 목록, Memo 본문 목록).

    서명자 = accountKeys 앞쪽 numRequiredSignatures 개 (솔라나 메시지 규칙).
    Memo 본문 = 최상위 명령 중 프로그램 주소가 MEMO_PROGRAMS 인 것의 데이터(UTF-8).
    """
    msg = tx.get("transaction", {}).get("message", {})
    keys: list[str] = msg.get("accountKeys") or []
    signers = keys[: msg.get("header", {}).get("numRequiredSignatures", 0)]
    memos = []
    for ix in msg.get("instructions") or []:
        i = ix.get("programIdIndex", -1)
        if 0 <= i < len(keys) and keys[i] in MEMO_PROGRAMS:
            try:
                memos.append(_b58decode(ix.get("data", "")).decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                continue  # 깨진 데이터는 Memo 로 인정하지 않는다
    return signers, memos


def build_memo(month: str, version: int, original_hash: str, merkle_root: str) -> str:
    """chain/scripts/lib.ts buildMemo 와 같은 형식"""
    return f"coldshift:settlement:{month}:v{version}:{original_hash}:{merkle_root}"


def _rpc(method: str, params: list) -> dict:
    """솔라나 JSON-RPC 한 번 호출 (표준 라이브러리만 사용)"""
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    req = urllib.request.Request(config.SOLANA_RPC, data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as res:
            return json.load(res)
    except (urllib.error.URLError, TimeoutError) as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, f"솔라나 RPC 에 닿지 않습니다: {e}") from e


def verify_memo_tx(signature: str, expected_memo: str) -> int:
    """체인에서 트랜잭션을 읽어 Memo · finalized 를 확인한다. 통과하면 slot 을 돌려준다."""
    operator = _operator_pubkey()
    if not operator:
        # 기준 주소 없이 통과시키면 아무나 보낸 Memo 도 붙는다 — 설정이 빠진 것은 서버 쪽 문제로 알린다
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "운영자 공개키가 설정되지 않았습니다 (COLDSHIFT_OPERATOR 또는 chain/deployments)")
    res = _rpc("getTransaction", [signature, {"commitment": "finalized", "encoding": "json",
                                              "maxSupportedTransactionVersion": 0}])
    tx = res.get("result")
    if tx is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            "체인에서 finalized 트랜잭션을 찾지 못했습니다 — 서명이 틀렸거나 아직 굳지 않았습니다")
    if tx.get("meta", {}).get("err"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "실패한 트랜잭션입니다")
    signers, memos = parse_memo_tx(tx)
    if operator not in signers:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "운영자가 서명한 트랜잭션이 아닙니다")
    if expected_memo not in memos:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            f"체인 Memo 가 이 정산과 다릅니다 — 기대 {expected_memo} / 체인 {memos or '없음'}")
    return int(tx["slot"])


def apply_deployment(store: Store) -> None:
    """공개 배포 기록을 읽어 mint 주소 · tx 서명을 다시 붙인다. 파일이 없으면 아무것도 하지 않는다."""
    if not os.path.exists(config.CHAIN_FILE):
        return
    try:
        with open(config.CHAIN_FILE, encoding="utf-8") as fp:
            dep = json.load(fp)
    except (OSError, json.JSONDecodeError) as e:
        log.warning("체인 배포 기록을 읽지 못했습니다: %s", e)
        return

    if dep.get("mint"):
        store.settings["mint"] = dep["mint"]

    for m in dep.get("memos", []):
        rec = store.latest_settlement(m["month"])
        # 지문 · 버전이 같은 확정 정산에만 — 다른 원본에 남의 서명이 붙지 않게
        if (rec and rec.status == "confirmed" and not rec.tx_signature
                and rec.original_hash == m["original_hash"] and rec.version == m["version"]):
            rec.tx_signature = m["signature"]
            for d in store.distributions:
                if d.month == rec.month and d.settlement_version == rec.version:
                    d.tx_signature = m["signature"]
            store.log(AuditEntry(at=rec.confirmed_at or rec.created_at, actor="system", action="settlement.tx",
                                 target=f"{rec.month}-v{rec.version}",
                                 after={"tx": m["signature"], "source": "chain/deployments", "slot": m.get("slot")}))
