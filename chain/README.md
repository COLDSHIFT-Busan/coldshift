# chain — Solana 온체인

5단계에서 TypeScript 스크립트와 Anchor 프로그램으로 구성한다. 네트워크는 Devnet.

| 작업 | 기능 ID | 방식 |
| --- | --- | --- |
| 설비 묶음 토큰 발행 | TK-01 · BE-08 | Token-2022 (메타데이터 · Transfer Hook · 동결 권한) |
| 보유 자격 · 전송 규칙 | TK-02 · 03 · BE-09 | Transfer Hook 프로그램 (Anchor) |
| 월별 해시 기록 | SV-06 · BE-10 | Memo 트랜잭션 |
| 배분 실행 | TK-04 · BE-10 | 테스트 토큰 전송 |
| 계정 동결 | TK-05 | Token-2022 freeze |

체인에는 해시와 배분 기록만 올린다. 개인정보 · 화물 정보는 올리지 않는다.
지갑 키 파일(`*-keypair.json`)은 `.gitignore` 로 제외되어 있다.
