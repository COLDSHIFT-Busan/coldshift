# 데이터 계약

AI · BE · FE 가 주고받는 값의 형태와 단위. 코드상 정의는 `ai/coldshift_ai/contracts.py` 가 원본이며,
이 문서는 그 요약이다. 둘이 다르면 코드를 따른다.

## 1. 15분 슬롯

| 슬롯 | 시각 | 비고 |
| ---: | --- | --- |
| 0 | 00:00 ~ 00:15 | |
| 36 | 09:00 ~ 09:15 | 야드트랙터 충전 이동 구간 시작 (9~15시) |
| 72 | 18:00 ~ 18:15 | 최대부하 시간 시작 (18~21시) |
| 83 | 20:45 ~ 21:00 | 최대부하 시간 끝 |
| 95 | 23:45 ~ 24:00 | |

곡선은 항상 길이 96 리스트이며, 길이가 다르면 모델 검증에서 거부된다.

## 2. 단위

| 값 | 단위 | 표현 |
| --- | --- | --- |
| 전력 | kW | float |
| 에너지 | kWh | float (kW × 0.25h 합산) |
| 금액 | 원 | int — DB 에서는 numeric, 실수형 금지 |
| 온도 | °C | float |
| 거리 · 속도 | 해리 · 노트 | float |
| 시각 | KST | ISO 8601 + `+09:00` |

## 3. AI 호출

AI 는 상태가 없다. BE 가 입력을 만들어 호출하고 결과를 저장한다.

| 호출 | 기능 ID | 입력 | 출력 |
| --- | --- | --- | --- |
| `forecast` | AI-01 · 02 | date, vessels[], reefers[], weather[], base_load_kw | vessel_eta[], load_curve[96], peak_risk |
| `baseline` | AI-03 | forecast 결과, rule | baseline_curve[96], rule, formula, input_hash |
| `optimize` | AI-04 · 05 · 09 | forecast 결과, tariff, constraints, fixed_until | schedule[], charge[], method, expected_curve[96], reasons[] |
| `estimate` | AI-07 | plug_count, contract_kw, runs | saving_low, saving_high, assumptions[] |

`optimize` 의 `method` 가 `rule` 이면 MILP 가 제한 시간 안에 해를 내지 못해 규칙 기반 결과로 대체된 것이며,
화면에 ‘규칙 기반’ 으로 표시한다.

## 4. 해시

기준선 `input_hash`, 월 정산 원본 해시, 검증 화면 대조는 모두 같은 규칙을 쓴다.

1. 키 사전순 정렬
2. 구분자 공백 없음 (`,` `:`)
3. 한글 이스케이프 없이 UTF-8
4. SHA-256, 소문자 16진수 64자

```python
from coldshift_ai.hashing import sha256_hex
sha256_hex({"b": 1, "a": "가"})   # == sha256('{"a":"가","b":1}')
```

### 머클 루트 · 해시 사슬

정산 원본 스키마 `coldshift.settlement.v2` 는 v1 에 두 필드를 더한다.

| 필드 | 내용 |
| --- | --- |
| `prev_hash` | 바로 앞에 만든 정산 원본 해시 (정산끼리 사슬, 첫 정산은 `null`) |
| `baseline.input_merkle_root` | 일별 `input_hash` 를 잎으로 한 머클 루트 |

머클 부모는 SHA-256(왼쪽 32바이트 ‖ 오른쪽 32바이트), 홀수 층은 마지막 노드를 복제한다.

```python
from coldshift_ai.hashing import merkle_root, merkle_proof, verify_merkle_proof
root = merkle_root(hashes)                       # 30개 → 루트 1개
verify_merkle_proof(hashes[13], merkle_proof(hashes, 13), root)   # True
```

## 5. 가상 터미널 시나리오

`GET /dev/scenario/{date}` 또는 `be/data/seed/scenario_<date>.json`.

| 필드 | 내용 |
| --- | --- |
| terminal | 터미널 ID · 냉동 플러그 2,289구 · 계약전력(가정) · 이번 달 최대 전력(가정) |
| vessels | 6척 — 스케줄 접안 · AIS 위치(가상) · 직전 항 지연 · 컨테이너 수 |
| reefers | 1,000대 — 화물 등급 · 설정 온도 · 허용 편차 · 민감 여부 · 블록 · 대기 상한 |
| weather | 시간별 기온 24점(가상) |
| trucks | 전기 야드트랙터 8대 — 20:00 투입 전 충전 필요 |
| base_load_kw | 리퍼 외 터미널 부하 96칸(가정) |
| tariff | 시간대 구분 · 단가(가정) — 최대부하 18~21시만 명세 근거 |
| demo_events | 시연용 접안 지연 이벤트 (VSL-04, +120분) |
| assumptions | 가정값 목록 |
