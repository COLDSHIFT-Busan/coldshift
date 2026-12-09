# COLDSHIFT 백엔드(FastAPI) 배포용 이미지
#
# 빌드 맥락은 저장소 루트다. be 가 같은 저장소의 ai 패키지와
# chain/deployments/devnet.json(공개 배포 기록)을 함께 쓰기 때문이다.
#   docker build -f be/Dockerfile -t coldshift-api .
#   docker run -p 8000:8000 coldshift-api
#
# Render 등 호스팅은 PORT 환경 변수로 포트를 넘겨 주므로 그 값을 따른다.

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000

WORKDIR /srv

# ① 의존성 먼저 설치 — 코드만 바뀔 때는 이 층을 다시 쓰지 않는다
COPY ai/pyproject.toml ai/pyproject.toml
COPY ai/coldshift_ai ai/coldshift_ai
RUN pip install ./ai \
 && pip install "fastapi>=0.115" "uvicorn[standard]>=0.30" "pydantic>=2.7" \
                "sse-starlette>=2.1" "apscheduler>=3.10,<4"

# ② 앱 코드 · 공개 배포 기록(mint 주소 · Memo tx 서명, 비밀값 없음)
COPY be/app be/app
COPY be/data be/data
COPY chain/deployments chain/deployments

WORKDIR /srv/be

# 무료 서버는 메모리가 작아 작업자 1개로 띄운다 (시연 상태가 메모리에 있어 여러 개면 화면마다 상태가 갈린다)
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --workers 1 --proxy-headers"]
