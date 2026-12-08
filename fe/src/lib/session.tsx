"use client";

/**
 * 시연 세션 — 지금 화면을 보는 역할 · 지갑, 그리고 실시간 알림(SSE) 한 줄기.
 *
 * FE-01 역할 전환: 시연판은 사이드바 아래 「보는 사람」 선택으로 역할을 바꾼다.
 * 역할 · 지갑은 브라우저 localStorage 에만 둔다(서버로 보내는 것은 요청 머리글뿐).
 */

import { createContext, useCallback, useContext, useEffect, useMemo, useState, useSyncExternalStore } from "react";

import { API_URL, type Caller } from "./api";
import type { LiveEvent, Role } from "./types";

const STORAGE_KEY = "coldshift.session.v1";

/** 역할별로 보이는 화면 — BE GET /me 의 tabs 와 같은 규칙(be/app/routers/system.py TABS). */
export const TABS: Record<Role, string[]> = {
  terminal: ["forecast", "schedule", "yard", "verify"],
  investor: ["investor", "settlement", "verify"],
  operator: ["forecast", "schedule", "yard", "settlement", "investor", "verify", "admin"],
  public: ["verify"],
};

export const ROLE_LABEL: Record<Role, string> = {
  terminal: "터미널 담당자",
  investor: "투자자",
  operator: "운영사",
  public: "누구나",
};

interface Session extends Caller {
  setRole: (r: Role) => void;
  /** 모의 지갑 연결 — 5단계에서 Phantom 연결로 바꾼다 */
  connectWallet: () => string;
  disconnectWallet: () => void;
  /** 마지막으로 받은 실시간 알림. 화면은 이 값이 바뀌면 다시 불러온다 */
  lastEvent: LiveEvent | null;
  live: boolean;
  ready: boolean;
}

const Ctx = createContext<Session | null>(null);

const B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz";

/** 솔라나 주소 모양(base58, 44자)의 시연용 지갑 주소. 실제 키와는 무관하다. */
function mockWallet(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(44));
  return Array.from(bytes, (b) => B58[b % B58.length]).join("");
}

// ── 저장된 세션 — localStorage 를 외부 저장소로 보고 구독한다 ──────────
interface Stored {
  role: Role;
  wallet: string | null;
}

const DEFAULT: Stored = { role: "terminal", wallet: null };
const listeners = new Set<() => void>();
let cache: { raw: string | null; value: Stored } | null = null;

function readStored(): Stored {
  const raw = localStorage.getItem(STORAGE_KEY);
  if (cache && cache.raw === raw) return cache.value; // 같은 값이면 같은 객체(재렌더 방지)
  let value = DEFAULT;
  try {
    const s = JSON.parse(raw ?? "null");
    if (s?.role) value = { role: s.role, wallet: s.wallet ?? null };
  } catch {
    /* 저장값이 깨졌으면 기본값으로 시작 */
  }
  cache = { raw, value };
  return value;
}

function writeStored(next: Stored) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
  listeners.forEach((l) => l());
}

function subscribe(l: () => void) {
  listeners.add(l);
  window.addEventListener("storage", l); // 다른 탭에서 바꾼 경우
  return () => {
    listeners.delete(l);
    window.removeEventListener("storage", l);
  };
}

const noop = () => () => {};

export function SessionProvider({ children }: { children: React.ReactNode }) {
  // 서버 렌더에서는 기본값, 브라우저에서는 저장값 — 하이드레이션 뒤 저장값으로 바뀐다
  const { role, wallet } = useSyncExternalStore(subscribe, readStored, () => DEFAULT);
  const ready = useSyncExternalStore(noop, () => true, () => false);
  const [lastEvent, setLastEvent] = useState<LiveEvent | null>(null);
  const [live, setLive] = useState(false);

  // 실시간 알림 — 연결이 끊기면 브라우저 EventSource 가 알아서 다시 붙는다
  useEffect(() => {
    const es = new EventSource(`${API_URL}/events`);
    es.onopen = () => setLive(true);
    es.onerror = () => setLive(false);
    const kinds = ["peak_risk", "schedule_recalc", "schedule_decision", "settlement_confirmed", "demo_reset"];
    const on = (e: MessageEvent) => {
      try {
        setLastEvent(JSON.parse(e.data));
      } catch {
        /* 형식이 다른 알림은 무시 */
      }
    };
    kinds.forEach((k) => es.addEventListener(k, on));
    return () => es.close();
  }, []);

  const setRole = useCallback((r: Role) => writeStored({ ...readStored(), role: r }), []);
  const connectWallet = useCallback(() => {
    const w = readStored().wallet ?? mockWallet();
    writeStored({ ...readStored(), wallet: w });
    return w;
  }, []);
  const disconnectWallet = useCallback(() => writeStored({ ...readStored(), wallet: null }), []);

  const value = useMemo(
    () => ({ role, wallet, setRole, connectWallet, disconnectWallet, lastEvent, live, ready }),
    [role, wallet, setRole, connectWallet, disconnectWallet, lastEvent, live, ready],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useSession(): Session {
  const s = useContext(Ctx);
  if (!s) throw new Error("SessionProvider 안에서만 쓸 수 있습니다");
  return s;
}
