/**
 * BE 호출 — 모든 화면이 이 함수 하나로 FastAPI 를 부른다.
 *
 * 시연판 모의 인증: 역할(X-Role)과 지갑(X-Wallet)을 머리글로 보낸다(docs/api.md).
 * 실인증으로 바꿀 때는 여기서 Authorization 머리글만 붙이면 화면 코드는 그대로다.
 */

import type { Role } from "./types";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

export interface Caller {
  role: Role;
  wallet: string | null;
}

/** BE 가 돌려준 오류. detail 은 화면에 그대로 보여 줄 수 있는 한국어 문장이다. */
export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

/** FastAPI 오류 본문 → 한 줄 문장. 검증 오류(422 목록)는 첫 항목만 쓴다. */
function detailOf(body: unknown, status: number): string {
  if (body && typeof body === "object" && "detail" in body) {
    const d = (body as { detail: unknown }).detail;
    if (typeof d === "string") return d;
    if (Array.isArray(d) && d[0]?.msg) return String(d[0].msg);
  }
  if (status === 0) return "서버에 연결할 수 없습니다. BE 가 켜져 있는지 확인하세요";
  return `요청 실패 (${status})`;
}

export async function api<T>(
  path: string,
  caller: Caller,
  init: { method?: "GET" | "POST" | "PUT"; body?: unknown } = {},
): Promise<T> {
  const headers: Record<string, string> = { "X-Role": caller.role };
  if (caller.wallet) headers["X-Wallet"] = caller.wallet;
  if (init.body !== undefined) headers["Content-Type"] = "application/json";

  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      method: init.method ?? "GET",
      headers,
      body: init.body !== undefined ? JSON.stringify(init.body) : undefined,
      cache: "no-store",
    });
  } catch {
    throw new ApiError(0, detailOf(null, 0));
  }
  const text = await res.text();
  const body = text ? JSON.parse(text) : null;
  if (!res.ok) throw new ApiError(res.status, detailOf(body, res.status));
  return body as T;
}

/** 원본 파일처럼 바이트 그대로 받아야 하는 경우 (S-07 해시 대조). */
export async function fetchBytes(path: string): Promise<ArrayBuffer> {
  const res = await fetch(`${API_URL}${path}`, { cache: "no-store" });
  if (!res.ok) throw new ApiError(res.status, `파일을 받지 못했습니다 (${res.status})`);
  return res.arrayBuffer();
}
