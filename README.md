<div align="center">

# COLDSHIFT

**부산항의 저녁 전기를 낮으로, 그 절감액을 투자 수익으로**

부산항 냉동 컨테이너의 전력 피크를 옮기고, 그 절감 성과를 솔라나에 기록해 설비 투자자와 나누는 RWA 서비스

부산 블록체인 해커톤 2026 · Track 01 Busan RWA

<br>

[![시연 화면](https://img.shields.io/badge/시연_화면-coldshift--rosy.vercel.app-7C3AED?style=for-the-badge)](https://coldshift-rosy.vercel.app)
[![API 문서](https://img.shields.io/badge/API-Swagger-14142B?style=for-the-badge)](https://coldshift-api.onrender.com/docs)
[![Solana Devnet](https://img.shields.io/badge/Solana-Devnet-14F195?style=for-the-badge&logo=solana&logoColor=white&labelColor=9945FF)](https://explorer.solana.com/address/4pdYv9vNkykXdV6GH3ayEynFDvbLZ9Kv1GzYQqRLP4US?cluster=devnet)

</div>

<br>

![순서표 화면 — 최대 전력 4.94 → 3.83 MW](docs/img/schedule.png)

> [!NOTE]
> **시연판(MVP)입니다.** 부산신항 공개 수치를 바탕으로 만든 가상 터미널 1곳의 데이터를 쓰며,
> 실제 터미널 연동 · 실거래는 범위 밖입니다. 토큰은 Devnet 이라 실제 자산이 아닙니다.
> 가정값 목록은 시나리오 JSON 의 `assumptions` 에 있습니다.

<br>

## 한눈에 보기

```mermaid
flowchart LR
    A["배 도착 예측"] --> B["시간별 전력 곡선"]
    B --> C["순서표<br>피크 이동"]
    C --> D["기준선 대비<br>절감 검증"]
    D --> E["솔라나 기록"]
    E --> F["토큰 보유자 배분"]
    style C fill:#7C3AED,color:#fff,stroke:#7C3AED
    style E fill:#14F195,color:#14142B,stroke:#14F195
```

| 단계 | 무엇을 하나 | 시연판 결과 |
| --- | --- | --- |
| **예측** | 선박 6척의 도착 시각을 지연까지 반영해 예측 | 15분 단위 하루 전력 곡선 |
| **순서표** | 민감 화물은 빼고, 나머지 냉동 컨테이너를 피크 전에 미리 식혀 피크 때 잠시 끔 (OR-Tools CP-SAT) | 최대 전력 **4.94 → 3.83 MW** · 옮김 **333개** · 제외 **223개** / 전체 1,000개 |
| **검증** | 기준선과 비교해 월 절감액을 산정하고, 정산 원본의 지문(SHA-256) · 머클 루트를 체인에 기록 | 2026년 11월 정산 기록 (Devnet, finalized) |
| **배분** | 본인 확인을 마친 지갑만 토큰을 보유하고, 절감액을 보유 비율대로 배분 | 본인 확인 전 · 연간 한도 초과 청약은 거절 |

<br>

## 화면

| 선박 위치 · 도착 예측 (S-01) | 누구나 검증 (S-07) |
| :---: | :---: |
| ![지도](docs/img/map.png) | ![검증](docs/img/verify.png) |
| 가상 항적 재생 · 예측 도착 시각 | 로그인 없이 원본 파일 지문을 브라우저에서 대조 |

| 화면 | 주소 | 보는 사람 |
| --- | --- | --- |
| S-01 내일 예측 | [`/forecast`](https://coldshift-rosy.vercel.app/forecast) | 터미널 담당자 |
| S-02 순서표 | [`/schedule`](https://coldshift-rosy.vercel.app/schedule) | 터미널 담당자 |
| S-03 야드 상태 | [`/yard`](https://coldshift-rosy.vercel.app/yard) | 터미널 담당자 |
| S-05 월 정산 | [`/settlement`](https://coldshift-rosy.vercel.app/settlement) | 운영사 |
| S-06 투자자 앱 | [`/investor`](https://coldshift-rosy.vercel.app/investor) | 투자자 |
| S-07 검증 | [`/verify`](https://coldshift-rosy.vercel.app/verify) | 누구나 |

> [!TIP]
> 백엔드는 무료 서버라 오래 쉬면 잠듭니다. 화면이 비어 보이면 [`/health`](https://coldshift-api.onrender.com/health) 를 한 번 열고 30초쯤 뒤 새로 고치세요.
> 왼쪽 아래 「보는 사람」에서 역할을 바꿔 볼 수 있고, 「시연 초기화」로 처음 상태로 돌아갑니다.

<br>

## 솔라나 기록 (Devnet)

| 항목 | 값 |
| --- | --- |
| 토큰 (Token-2022 · 기본 동결) | [`4pdYv9vNkykXdV6GH3ayEynFDvbLZ9Kv1GzYQqRLP4US`](https://explorer.solana.com/address/4pdYv9vNkykXdV6GH3ayEynFDvbLZ9Kv1GzYQqRLP4US?cluster=devnet) · 100,000개 |
| 2026-11 정산 Memo | [`2HxFjw39…g6ng8UX`](https://explorer.solana.com/tx/2HxFjw39fJUqcuTdBB4zDGW8W7TBUocV4GdtwL4cpjy5QX7AyJpTkDWLx3vDCZET9KLFxDhsZZdaxqKfog6ng8UX?cluster=devnet) |
| 원본 지문 (SHA-256) | `1ddbd969…ad599651` |
| 일별 입력 머클 루트 | `50c01d15…4c1ea72a` |

- **보유 자격** — 토큰 계좌는 동결 상태로 시작하고, 본인 확인을 마친 지갑만 풀어 준다. 투자 한도는 청약 때 서버가 검사한다.
- **누구나 대조** — 원본 파일을 내려받아 지문을 다시 계산하면 체인 기록과 같은지 바로 확인된다(`npm run verify -- 2026-11`).
- **키 분리** — 서버에는 지갑 비밀키가 없다. 발행 · 기록은 `chain/` 스크립트로 하고, 서버는 체인 기록을 읽어 대조만 한다.

<br>

## 저장소 구조

| 폴더 | 내용 | 기술 |
| --- | --- | --- |
| [`ai/`](ai) | 접안 예측 · 전력 곡선 · 기준선 · 순서표 최적화 (상태 없는 순수 함수) | Python · NumPy · OR-Tools CP-SAT |
| [`be/`](be) | API · 가상 터미널 · 정산 엔진 · 원본 해시 · 실시간 알림(SSE) | FastAPI · Pydantic |
| [`chain/`](chain) | 토큰 발행 · 보유 자격(기본 동결) · 월별 지문 Memo 기록 · 누구나 대조 | TypeScript · Token-2022 · Memo |
| [`fe/`](fe) | 터미널 운영 · 투자자 · 검증 · 관리자 화면 | Next.js · Tailwind · MapLibre · SVG 차트 |
| [`docs/`](docs) | 데이터 계약 · 산정식 · API | — |

**배포** — 화면 Vercel · API Render(Docker, [`render.yaml`](render.yaml)) · 체인 Solana Devnet

<br>

## 로컬에서 실행

Python 3.11 이상 · Node.js 20 이상(체인 스크립트는 23.6 이상).

```bash
# 1) 백엔드
python -m venv .venv
source .venv/Scripts/activate        # macOS/Linux: source .venv/bin/activate
cd be
pip install -r requirements.txt      # ai 패키지도 함께 설치된다
python -m pytest ../ai/tests tests   # 테스트
python -m scripts.generate_seed      # 가상 터미널 시나리오 → be/data/seed/
uvicorn app.main:app --reload        # http://localhost:8000/docs  (기동 시 시연 상태로 초기화, 약 7초)
```

```bash
# 2) 화면
cd fe && npm install && npm run dev  # http://localhost:3000 — fe/README.md

# 3) 체인 기록 대조
cd chain && npm install && npm run verify -- 2026-11   # chain/README.md
```

API 목록 · 모의 인증 · 시연 제어는 [docs/api.md](docs/api.md).

<br>

## 공통 규약

| 항목 | 규칙 |
| --- | --- |
| 하루 곡선 | 15분 슬롯 96칸 · 인덱스 0 = 00:00 · 72 = 18:00 (최대부하 시간 시작) |
| 단위 | 시각 KST(+09:00) · 전력 kW · 에너지 kWh · 금액 원(정수) |
| 해시 | 정규화 JSON(키 정렬 · 공백 없음 · UTF-8)의 SHA-256 |
| 정산 원본 | 직전 정산 지문(`prev_hash`)과 일별 입력 머클 루트를 품고, 감사 기록은 줄마다 해시 사슬로 잇는다 |

<br>

## 한계 (시연판)

- **가상 데이터** — 선박 AIS 위치 · 계량값은 시뮬레이션이고 요금은 가정값이다. AIS 이력은 무료 경로가 없어 실증 때 상용 서비스 학생 · 연구 라이선스로 확보하고, 선석 계획은 부산항 Chain Portal 과 함께 쓴다([docs/ai-engine.md](docs/ai-engine.md)).
- **오라클 문제** — 체인 기록은 원본이 바뀌지 않았음을 증명할 뿐, 계량값이 참인지는 증명하지 못한다.
- **공개 범위** — 체인에는 해시 · 머클 루트 · 배분 금액만 올린다. 지갑 주소는 가명이라 송금 흐름이 공개된다.
- **인증 · 저장소** — 시연 전용 모의 인증(`X-Role` 머리글)과 메모리 · 로컬 파일 저장을 쓴다. Supabase 테이블 설계(`be/supabase/migrations`)와 실서비스 전환 방법은 [docs/api.md](docs/api.md) · [chain/README.md](chain/README.md).
- **지연 보정 모델** — 지금은 선형 모델이다. 과거 지연 기록이 쌓이면 LightGBM + SHAP 로 바꾼다(`ai` 패키지 `ml` 선택 설치).

자세한 내용은 [docs/contracts.md](docs/contracts.md), AI 엔진의 식과 계수는 [docs/ai-engine.md](docs/ai-engine.md).

<br>

## 팀

| 이름 | 역할 |
| --- | --- |
| 조창래 | 디자인 · FE · BE · AI |
| 송정현 | 기획 · 데이터 분석 |
