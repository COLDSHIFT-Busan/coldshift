/**
 * 시연 시나리오 상수 — be/app/config.py 의 DEMO_DAY · DEMO_SETTLED_MONTH 와 같은 값.
 * 화면의 「내일」은 전날 16:00 에 예측을 돌린 상태다.
 */

export const DEMO_DAY = "2026-12-10";
export const SETTLED_MONTH = "2026-11";
export const PRODUCT_ID = "CS-T-DEMO-01";

/** 일반투자자 연간 투자 한도(원) — 기능명세서 IV-03, be/app/config.py ANNUAL_LIMIT_WON 과 같은 값 */
export const ANNUAL_LIMIT_WON = 100_000_000;
