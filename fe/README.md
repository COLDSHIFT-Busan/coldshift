# fe — COLDSHIFT 화면

Next.js 16 (App Router) · React 19 · TypeScript · Tailwind CSS v4 · MapLibre.
모든 데이터는 BE(`be/`) API 에서 받는다. 화면에 숫자를 직접 적어 넣지 않는다.

## 실행

```bash
# 1) BE 먼저 (be/README.md 참고) — 기본 http://localhost:8000
# 2) FE
cd fe
cp .env.example .env.local   # NEXT_PUBLIC_API_URL 확인
npm install
npm run dev                  # http://localhost:3000
```

| 명령 | 내용 |
| --- | --- |
| `npm run dev` | 개발 서버 |
| `npm run build` · `npm start` | 배포용 빌드 · 실행 |
| `npm run typecheck` | 타입 검사 (`tsc --noEmit`) |
| `npm run lint` | ESLint |

## 환경 변수

| 이름 | 기본값 | 설명 |
| --- | --- | --- |
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | BE 주소. 실시간 알림(SSE `/events`)도 이 주소로 받는다 |

## 화면

| 경로 | 화면 | 보는 사람 | 기능 ID |
| --- | --- | --- | --- |
| `/start` | S-00 시작 (모바일 온보딩) | 투자자 · 누구나 | FE-01 |
| `/forecast` | S-01 내일 예측 · 선박 위치 | 터미널 담당자 | OP-01~03 |
| `/schedule` | S-02 순서표 — 승인 · 수정 · 반려 · 재계산 | 터미널 담당자 | OP-04~06 |
| `/yard` | S-03 야드 상태 — 승인안 시각별 재생 | 터미널 담당자 | OP-06 |
| — | S-04 도입 전 계산기 | 터미널 담당자 | 준비 중 |
| `/settlement` | S-05 월 정산 | 운영사 · 투자자 | SV-01~06 · OP-10 |
| `/investor` | S-06 투자자 앱 — 상품 · 청약 · 배분 | 투자자 | IV-01~07 |
| `/verify` | S-07 검증 — 브라우저에서 SHA-256 대조 | 누구나 | SV-07 · 08 |
| `/admin` | S-08 관리자 — 배분 비율 · 월 마감 · 계정 · 감사 기록 | 운영사 | OP-07~10 |

`/` 는 역할에 맞는 첫 화면으로 보낸다. 모바일 첫 방문은 `/start`.

## 시연판 제약

- 역할 · 지갑은 왼쪽 아래 「시연판」 패널에서 바꾼다. 요청 머리글 `X-Role` · `X-Wallet` 으로 BE 에 전달하는 시연 전용 모의 인증이다.
- 지갑은 브라우저가 만든 모의 주소다. Phantom 연결은 5단계(체인)에서 붙인다.
- 계량 · 선박 데이터는 시뮬레이션, 요금표는 가정값이다. 화면에 「가정」 · 「시뮬레이션」으로 표시한다.
- S-03 은 계획 재생이다. 실측 센서 · 온도 경보는 연동 전이라 표시하지 않는다.

## 구조

```
src/
  app/          화면 (경로 = 폴더)
  components/   Shell(사이드바 · 시연판) · ui(공통 부품) · charts(부하 곡선 · 도착 예측 · 폭포 막대) · VesselMap
  lib/          api(요청) · session(역할 · 지갑 · 실시간 알림) · hooks · format · types(BE 응답 타입) · demo(시연 상수)
```
