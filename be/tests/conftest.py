"""
BE 테스트 공용 설정.

app 을 import 하기 전에 환경 변수를 정해야 config 에 반영된다.
    · 정산 원본 파일은 임시 폴더에
    · CP-SAT 은 꺼서(규칙 기반) 테스트를 빠르게
    · 기동 시 시연 초기화는 끄고, 테스트마다 fixture 에서 직접 초기화
"""

import os
import tempfile

os.environ.setdefault("COLDSHIFT_RECORDS_DIR", tempfile.mkdtemp(prefix="coldshift-records-"))
os.environ.setdefault("COLDSHIFT_USE_MILP", "0")
os.environ.setdefault("COLDSHIFT_DEMO_RESET_ON_START", "0")
