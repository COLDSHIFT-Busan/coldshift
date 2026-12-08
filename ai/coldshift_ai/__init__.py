"""
coldshift_ai — COLDSHIFT 예측 · 순서표 엔진.

AI 명세서 v0.1 의 AI-01 ~ AI-09 를 담는 패키지.
상태를 갖지 않는 순수 함수 묶음이며, BE(FastAPI)가 import 해서 호출한다.

모듈 구성
    timeslots   15분 슬롯 규약 (96칸, KST)
    hashing     정규화 JSON · SHA-256 (기준선 input_hash, 정산 원본 해시)
    contracts   BE 와 주고받는 입출력 모델
    eta         AI-01 접안 시각 예측
    power       AI-02 리퍼 전력 모델 · 하역 도착 · 트랙터 충전 (계수 공개)
    simulate    ‘들어오는 대로 꽂기’ 시뮬레이션 (forecast · baseline 공용)
    cost        요금 계산
    forecast    forecast 호출 — AI-01 · 02 · OP-03
    baseline    baseline 호출 — AI-03
    optimize    optimize 호출 — AI-04 · 05 · 09

BE 는 아래 세 함수만 부른다.
"""

__version__ = "0.2.0"

from .baseline import baseline
from .forecast import forecast
from .optimize import optimize

__all__ = ["baseline", "forecast", "optimize", "__version__"]
