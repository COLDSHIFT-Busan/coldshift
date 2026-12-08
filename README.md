# COLDSHIFT

부산항 냉동 컨테이너의 전력 피크를 옮기고, 그 절감 성과를 솔라나에 기록해 설비 투자자와 나누는 RWA 서비스.
부산 블록체인 해커톤 2026 · Track 01 Busan RWA 출품작.

```
배 도착 예측 → 시간별 전력 곡선 → 순서표(피크 이동) → 기준선 대비 절감 검증 → 토큰 보유자 배분
```

> 시연판(MVP)입니다. 부산신항 공개 수치를 바탕으로 만든 가상 터미널 1곳의 데이터를 쓰며,
> 실제 터미널 연동 · 실거래는 범위 밖입니다. 가정값 목록은 시나리오 JSON 의 `assumptions` 에 있습니다.

## 저장소 구조

| 폴더 | 내용 | 기술 |
| --- | --- | --- |
| `ai/` | 접안 예측 · 전력 곡선 · 기준선 · 순서표 최적화 (상태 없는 순수 함수) | Python, OR-Tools, LightGBM |
| `be/` | API · 가상 터미널 · 정산 엔진 · 원본 해시 | FastAPI, Supabase |
| `chain/` | 토큰 발행 · 보유 자격(기본 동결) · 월별 지문 Memo 기록 · 누구나 대조 | TypeScript, Token-2022, Memo (Devnet) |
| `fe/` | 터미널 운영 · 투자자 · 검증 · 관리자 화면 | Next.js, Tailwind, Recharts |
| `docs/` | 데이터 계약 · 산정식 | — |

## 시작하기

Python 3.11 이상.

```bash
python -m venv .venv
source .venv/Scripts/activate        # macOS/Linux: source .venv/bin/activate

cd be
pip install -r requirements.txt      # ai 패키지도 함께 설치된다

python -m pytest ../ai/tests tests   # 테스트
python -m scripts.generate_seed      # 가상 터미널 시나리오 → be/data/seed/
uvicorn app.main:app --reload        # http://localhost:8000/docs  (기동 시 시연 상태로 초기화, 약 7초)
```

API 목록 · 모의 인증 · 시연 제어는 [docs/api.md](docs/api.md).

```bash
cd fe && npm install && npm run dev        # 화면 http://localhost:3000 — fe/README.md
cd chain && npm install && npm run verify -- 2026-11   # 체인 기록 대조 — chain/README.md
```

## 공통 규약

- 하루 곡선은 15분 슬롯 96칸, 인덱스 0 = 00:00, 72 = 18:00 (최대부하 시간 시작)
- 시각은 KST(+09:00), 전력 kW · 에너지 kWh · 금액 원(정수)
- 해시는 정규화 JSON(키 정렬 · 공백 없음 · UTF-8)의 SHA-256
- 정산 원본은 직전 정산 지문(`prev_hash`)과 일별 입력 머클 루트를 품고, 감사 기록은 줄마다 해시 사슬로 잇는다

## 한계 (시연판)

- 선박 AIS 위치는 가상값이다. AIS 이력은 무료 경로가 없어 실증 때 상용 서비스 학생 · 연구 라이선스로 확보하고, 선석 계획은 부산항 Chain Portal 과 함께 쓴다([docs/ai-engine.md](docs/ai-engine.md)).
- 체인 기록은 원본이 바뀌지 않았음을 증명할 뿐, 계량값이 참인지는 증명하지 못한다(오라클 문제). 계량 · 선박 데이터는 시뮬레이션, 요금은 가정값이다.
- 체인에는 해시 · 머클 루트 · 배분 금액만 올린다. 지갑 주소는 가명이라 송금 흐름이 공개된다.
- 인증은 시연 전용 모의 인증(`X-Role` 머리글)이다. 실서비스 전환 방법은 [docs/api.md](docs/api.md) · [chain/README.md](chain/README.md).

자세한 내용은 [docs/contracts.md](docs/contracts.md), AI 엔진의 식과 계수는 [docs/ai-engine.md](docs/ai-engine.md).

## 팀

| 이름 | 역할 |
| --- | --- |
| 조창래 | 디자인 · FE · BE · AI |
| 송정현 | 기획 · 데이터 분석 |
