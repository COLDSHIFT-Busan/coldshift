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
