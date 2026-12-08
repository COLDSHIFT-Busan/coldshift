# fe — COLDSHIFT 화면

4단계에서 Next.js + TypeScript 로 구성한다.

| 화면 | 사용자 | 기능 ID |
| --- | --- | --- |
| S-01 내일 예측 · 선박 위치 | 터미널 담당자 | OP-01~03 |
| S-02 순서표 | 터미널 담당자 | OP-04~06 |
| S-05 월 정산 | 운영사 · 투자자 | SV-01~06 · OP-10 |
| S-06 투자자 앱 | 투자자 | IV-01~07 |
| S-07 검증 | 누구나 | SV-07 · 08 |

그 전까지 목업 데이터는 `be/data/seed/scenario_<date>.json` 또는 `GET /dev/scenario/{date}` 를 쓴다.
