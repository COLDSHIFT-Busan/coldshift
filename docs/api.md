# API

FastAPI 자동 문서: `http://localhost:8000/docs`. 모든 응답은 JSON, 금액은 원 단위 정수.

## 모의 인증

| 머리글 | 값 |
| --- | --- |
| `X-Role` | `terminal` 터미널 담당자 · `investor` 투자자 · `operator` 운영사 · `public` 누구나 (없으면 public) |
| `X-Wallet` | 투자자 지갑 주소 (투자자 API) |

머리글은 누구나 꾸밀 수 있으므로 **시연 전용**이다. 운영사는 모든 화면을 볼 수 있다. 실서비스 단계에서 Supabase Auth 토큰으로 바꾼다(`app/deps.py` 만 수정).

## 화면별 API

| 화면 | 메서드 · 경로 | 권한 | 기능 ID |
| --- | --- | --- | --- |
| 공통 | `GET /me` | 모두 | FE-01 |
| 공통 | `GET /events` (SSE) · `GET /events/recent` | 모두 | FE-04 · OP-03 |
| S-01 | `GET /forecasts/{date}` | 터미널 | OP-01~03 |
| S-01 지도 | `GET /vessels/positions?date=` | 터미널 | OP-01 |
| S-02 | `GET /schedules?date=` · `GET /schedules/{id}` | 터미널 | OP-04 |
| S-02 | `POST /schedules/{id}/decision` | 터미널 | OP-05 |
| FE-04 | `POST /schedules/{id}/recalc` | 터미널 | OP-06 |
| S-05 | `GET /settlements` · `GET /settlements/{month}` | 투자자 · 운영사 | SV-01~06 · OP-10 |
| S-07 | `GET /records` · `GET /records/{month}` · `GET /records/{month}/original` | 누구나 | SV-07 |
| S-07 | `GET /records/{month}/proof?date=` — 하루치 기준선 입력의 머클 포함 증명 | 누구나 | SV-07 |
| S-06 | `POST /kyc/mock` · `GET /investors/me` | 투자자 | IV-01 |
| S-06 | `GET /products` · `POST /subscriptions` | 투자자 | IV-02 · 03 |
| S-06 | `GET /portfolio` · `GET /distributions` | 투자자 | IV-04~06 |
| S-08 | `/admin/*` | 운영사 | AD-01~04 · TK-05 |
| S-08 | `GET /admin/audit/verify` — 감사 기록 해시 사슬 점검 | 운영사 | AD-04 |

## 순서표 결정

```json
POST /schedules/SCH-20261210-v1/decision
{ "action": "approve" }
{ "action": "reject", "comment": "크레인 점검" }
{ "action": "modify", "changes": [{ "reefer_id": "RF-0731", "plug_slot": 80, "precool": false }] }
```

- 추천(`recommended`) 상태의 최신 버전만 결정할 수 있다. 그 밖에는 409.
- 수정안이 대기 상한 · 민감 화물 · 온도 제약을 넘으면 422 와 사유. 통과하면 새 버전이 `approved` 로 생긴다.
- 반려는 사유 필수.

## 재계산 · SSE

```json
POST /schedules/SCH-20261210-v1/recalc
{ "vessel_id": "VSL-04", "delay_minutes": 120, "at_hour": 16 }
```

`at_hour` 이전 구간은 고정하고 나머지만 다시 푼다. 새 버전은 `recommended`, 이전 버전은 `superseded`.
`changed_ids` 와 표의 `changed` 로 바뀐 칸만 강조한다.

SSE 이벤트 종류: `peak_risk` · `schedule_recalc` · `schedule_decision` · `settlement_confirmed` · `demo_reset`.

```js
const es = new EventSource(`${API}/events`);
es.addEventListener("schedule_recalc", (e) => console.log(JSON.parse(e.data)));
```

## 해시 대조 (S-07)

`GET /records/{month}/original` 이 내려 주는 파일 바이트의 SHA-256 은 `original_hash` 와 같다.
브라우저는 파일을 서버로 보내지 않고 Web Crypto 로 계산해 비교한다.

```js
const buf = await file.arrayBuffer();
const hex = [...new Uint8Array(await crypto.subtle.digest("SHA-256", buf))]
  .map((b) => b.toString(16).padStart(2, "0")).join("");
```

### 하루치 대조 — 머클 포함 증명

정산 원본(`coldshift.settlement.v2`)의 `baseline.input_merkle_root` 는 일별 기준선 입력 해시 30개를 묶은 머클 루트다.
체인 Memo 에는 원본 지문과 이 루트만 올라간다. 하루치가 그 달에 포함됐는지는 형제 해시 5개로 증명한다.

- 부모 = SHA-256(왼쪽 32바이트 ‖ 오른쪽 32바이트) — 16진 문자열이 아니라 원래 바이트를 잇는다
- 층의 노드 수가 홀수면 마지막 노드를 한 번 더 쓴다
- `proof[i].side` 가 `left` 면 부모 = H(형제 ‖ 나), `right` 면 H(나 ‖ 형제)

```json
GET /records/2026-11/proof?date=2026-11-14
{"month":"2026-11","version":1,"date":"2026-11-14","leaf":"…","index":13,
 "proof":[{"hash":"…","side":"right"}, …5개],"root":"…"}
```

### 해시 사슬

| 대상 | 필드 | 의미 |
| --- | --- | --- |
| 정산 원본 | `prev_hash` | 바로 앞에 만든 정산 원본의 지문 (같은 달 이전 버전 또는 이전 달). 첫 정산은 `null` |
| 감사 기록 | `prev_hash` · `hash` | 직전 줄 해시 · (hash 를 뺀 이 줄 전체)의 해시. `GET /admin/audit/verify` 가 처음 어긋난 줄을 알려 준다 |

추가 전용 트리거는 고치기 · 지우기를 막고, 해시 사슬은 그 트리거를 끄고 고친 경우까지 드러낸다.

### 지문이 증명하는 것과 못 하는 것

- 증명함: 확정 뒤 원본 파일 · 일별 기준선 입력이 한 바이트도 바뀌지 않았음
- 증명 못 함: 계량값 자체가 참인지 — 오라클 문제. 시연판 계량은 시뮬레이션이다.
  실서비스는 ① 계량기 장치 키 서명 ② 계량기 · 한전 청구서 · 터미널 EMS 중 2개 이상 출처 대조 ③ 불일치 시 정산 보류 로 보완한다.

## 시연 제어

| 경로 | 내용 |
| --- | --- |
| `POST /demo/reset` `{ "wallet": "<지갑>" }` (운영사) | 내일 순서표 v1 · 가상 투자자 6명 · 시연자 지갑 1,000개 · 지난달 정산 확정 상태로 초기화 (약 7초) |
| `POST /demo/events/EV-DELAY-01` (터미널) | VSL-04 접안 2시간 지연 → 16시 기준 재계산 |

## 환경 변수

| 이름 | 기본값 | 내용 |
| --- | --- | --- |
| `COLDSHIFT_CORS_ORIGINS` | `http://localhost:3000` | FE 주소 (쉼표 구분) |
| `COLDSHIFT_USE_MILP` | `1` | 0 이면 규칙 기반만 |
| `COLDSHIFT_SOLVER_TIME_LIMIT_S` | `5` | CP-SAT 제한 시간 |
| `COLDSHIFT_SCHEDULER` | `0` | 1 이면 매일 16:00 일일 작업 |
| `COLDSHIFT_DEMO_RESET_ON_START` | `1` | 기동 시 시연 초기화 |
| `COLDSHIFT_MOCK_AUTH` | `1` | 0 이면 머리글을 무시하고 전부 public (실인증 전 공개 배포 시) |
| `COLDSHIFT_DEMO_ENDPOINTS` | `1` | 0 이면 `/demo/*` 숨김 |
| `COLDSHIFT_RECORDS_DIR` | `be/data/records` | 정산 원본 파일 위치 |
| `SOLANA_RPC` | `https://api.devnet.solana.com` | tx 서명 대조에 쓰는 RPC |
| `COLDSHIFT_VERIFY_TX` | `1` | tx 서명 등록 때 체인에서 Memo · finalized 를 확인. 오프라인 테스트에서만 `0` |
| `COLDSHIFT_CHAIN_FILE` | `chain/deployments/devnet.json` | 시연 초기화 뒤 mint 주소 · tx 서명을 다시 붙일 공개 배포 기록 |

## 저장소

시연판은 메모리 저장소(`app/store.py`)다. Supabase 스키마는 `be/supabase/migrations/0001_init.sql` —
금액 numeric, 시각 timestamptz, 정산 · 감사 기록 추가 전용 트리거, RLS 포함.
메모리 저장소의 정산 확정 · tx 서명은 상태 필드를 바꾸지만, DB 에서는 `settlement_events` 에 행을 추가하는 방식으로 옮긴다.
