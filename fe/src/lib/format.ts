/**
 * 표시 형식 — 시각(KST) · 15분 칸 · 전력 · 금액 · 해시.
 *
 * 숫자는 화면 어디서나 같은 규칙으로 보이게 여기서만 만든다.
 *   전력  kW 원값 → 1,000kW 이상은 MW 소수 둘째 자리
 *   금액  원 정수 → 1만 원 이상은 「만원」 단위 (정산 화면 규칙)
 */

import type { CargoClass } from "./types";

const TZ = "Asia/Seoul";

/** 15분 칸 번호(0~95) → "HH:MM". 96 은 "24:00". */
export function slotTime(slot: number): string {
  const m = slot * 15;
  return `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
}

/** ISO 시각 → KST "HH:MM". */
export function hhmm(iso: string): string {
  return new Intl.DateTimeFormat("ko-KR", { timeZone: TZ, hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(
    new Date(iso),
  );
}

/** ISO 시각 → KST "12.9 16:00". */
export function shortDateTime(iso: string): string {
  const d = new Date(iso);
  const p = new Intl.DateTimeFormat("ko-KR", {
    timeZone: TZ,
    month: "numeric",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(d);
  const g = (t: string) => p.find((x) => x.type === t)?.value ?? "";
  return `${g("month")}.${g("day")} ${g("hour")}:${g("minute")}`;
}

/** "2026-12-10" → "12월 10일(목)". */
export function dayLabel(date: string): string {
  const d = new Date(`${date}T00:00:00+09:00`);
  return new Intl.DateTimeFormat("ko-KR", { timeZone: TZ, month: "long", day: "numeric", weekday: "short" })
    .format(d)
    .replace(" (", "(");
}

/** "2026-11" → "2026년 11월". */
export function monthLabel(month: string): string {
  const [y, m] = month.split("-");
  return `${y}년 ${Number(m)}월`;
}

/** ISO 시각 → 그날 0시부터 지난 시간(h, KST). 날짜가 다르면 24 를 넘거나 음수가 된다. */
export function hourOfDay(iso: string, date: string): number {
  return (new Date(iso).getTime() - new Date(`${date}T00:00:00+09:00`).getTime()) / 3_600_000;
}

export const nf = new Intl.NumberFormat("ko-KR");

/** kW → MW 숫자 문자열 (소수 둘째 자리). */
export function mw(kw: number, digits = 2): string {
  return (kw / 1000).toFixed(digits);
}

/** 원 → 만원 숫자 문자열. 1만 원 미만은 원 단위 그대로 쓰도록 호출부에서 판단한다. */
export function manwon(won: number, digits = 0): string {
  return (won / 10_000).toLocaleString("ko-KR", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

/** 원 → "558만 7,213원" 대신 화면용 "559만원" 또는 "26원". */
export function wonShort(won: number): string {
  if (Math.abs(won) >= 10_000) return `${manwon(won)}만원`;
  return `${nf.format(won)}원`;
}

/** 해시 · 서명 줄임: "dcc18e57 … 3ce72a01". */
export function shortHash(h: string, head = 8, tail = 8): string {
  return h.length <= head + tail + 1 ? h : `${h.slice(0, head)} … ${h.slice(-tail)}`;
}

/** 지갑 주소 줄임: "7xKX…a3Fp". */
export function shortWallet(w: string): string {
  return w.length <= 10 ? w : `${w.slice(0, 4)}…${w.slice(-4)}`;
}

export const CARGO_LABEL: Record<CargoClass, string> = {
  frozen: "냉동",
  chilled: "냉장",
  tropical: "열대 과일",
};
