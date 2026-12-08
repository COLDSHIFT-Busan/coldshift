"""
정규화 JSON 과 SHA-256 해시.

기준선 산정 기록(AI-03)의 input_hash, 월 정산 원본 해시(BE-07, SV-06),
검증 화면의 브라우저 대조(FE-11, SV-07)가 모두 같은 바이트열에서
같은 해시를 얻어야 한다. 그래서 직렬화 규칙을 한 곳에 고정한다.

규칙
    1. 키는 사전순 정렬
    2. 공백 없음  (separators=(",", ":"))
    3. 한글은 이스케이프하지 않고 UTF-8 그대로 (ensure_ascii=False)
    4. 실수는 그대로 두지 않는다 — 금액은 정수(원), 전력은 소수 3자리 문자열 등
       호출하는 쪽에서 반올림 규칙을 정해 넘긴다
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from pydantic import BaseModel


def canonical_json(data: Any) -> str:
    """해시 대상이 되는 정규화 JSON 문자열을 만든다."""
    if isinstance(data, BaseModel):
        # mode="json" : datetime → ISO 문자열 등 JSON 호환 값으로 변환
        data = data.model_dump(mode="json")
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_hex(data: Any) -> str:
    """정규화 JSON 의 UTF-8 바이트에 대한 SHA-256 (소문자 16진수 64자)."""
    return hashlib.sha256(canonical_json(data).encode("utf-8")).hexdigest()


# ──────────────────────────────────────────────────────────────────────
# 머클 트리 — 일별 기준선 입력 해시 30개를 루트 하나로 묶는다
# ──────────────────────────────────────────────────────────────────────
#
# 왜: 체인(Memo)에는 루트 64자만 올리고, 누구나 하루치 해시가 그 달 정산에
#     포함됐는지를 형제 해시 몇 개(30일이면 5개)로 증명할 수 있다.
#     한 날짜의 입력이 한 글자라도 바뀌면 루트가 통째로 달라진다.
#
# 규칙 (FE 검증 화면 fe/src/app/verify/page.tsx 와 같아야 한다)
#     잎     = 일별 input_hash (이미 SHA-256 16진 64자)
#     부모   = SHA-256( 왼쪽 32바이트 ‖ 오른쪽 32바이트 )  — 16진 문자열이 아니라 원래 바이트를 잇는다
#     홀수   = 그 층의 마지막 노드를 한 번 더 써서 짝을 맞춘다 (비트코인 방식)


def _pair(left_hex: str, right_hex: str) -> str:
    """두 노드(16진 64자)를 이어 붙여 부모 해시를 만든다."""
    return hashlib.sha256(bytes.fromhex(left_hex) + bytes.fromhex(right_hex)).hexdigest()


def merkle_root(leaves: list[str]) -> str:
    """잎 해시 목록 → 루트. 잎이 하나면 그 자체가 루트다."""
    if not leaves:
        raise ValueError("머클 잎이 없습니다")
    level = list(leaves)
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])  # 홀수면 마지막을 복제
        level = [_pair(level[i], level[i + 1]) for i in range(0, len(level), 2)]
    return level[0]


def merkle_proof(leaves: list[str], index: int) -> list[dict[str, str]]:
    """
    index 번째 잎의 포함 증명 — 아래층부터 형제 해시와 그 위치.

    반환: [{"hash": 형제 16진, "side": "left" | "right"}, ...]
        side 는 형제가 어느 쪽에 붙는지다. left 면 부모 = H(형제 ‖ 나).
    """
    if not 0 <= index < len(leaves):
        raise IndexError("잎 번호가 범위를 벗어났습니다")
    proof: list[dict[str, str]] = []
    level = list(leaves)
    i = index
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])
        sib = i ^ 1  # 짝 번호 — 짝수면 오른쪽, 홀수면 왼쪽 형제
        proof.append({"hash": level[sib], "side": "left" if sib < i else "right"})
        level = [_pair(level[k], level[k + 1]) for k in range(0, len(level), 2)]
        i //= 2
    return proof


def verify_merkle_proof(leaf: str, proof: list[dict[str, str]], root: str) -> bool:
    """잎 + 증명으로 루트를 다시 계산해 기록된 루트와 같은지 본다."""
    node = leaf
    for step in proof:
        node = _pair(step["hash"], node) if step["side"] == "left" else _pair(node, step["hash"])
    return node == root
