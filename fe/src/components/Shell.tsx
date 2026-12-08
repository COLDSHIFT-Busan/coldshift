"use client";

/**
 * 화면 틀 — 왼쪽 사이드바(PC) · 위쪽 탭 줄(모바일) · 시연 조작판 · 실시간 알림 토스트.
 *
 * 사이드바 구성은 피그마 화면 설계와 같다: 터미널 / 정산 / 투자자 / 공개 / 운영.
 * 지금 역할이 볼 수 없는 화면은 목록에서 숨긴다(FE-01).
 */

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";

import { api, ApiError } from "@/lib/api";
import { shortWallet } from "@/lib/format";
import { ROLE_LABEL, TABS, useSession } from "@/lib/session";
import type { LiveEvent, Role } from "@/lib/types";

import { Logo } from "./Logo";

interface NavItem {
  key: string;
  code: string;
  label: string;
  href: string;
  disabled?: boolean;
}

const NAV: { group: string; items: NavItem[] }[] = [
  {
    group: "터미널",
    items: [
      { key: "forecast", code: "S-01", label: "내일 예측", href: "/forecast" },
      { key: "schedule", code: "S-02", label: "순서표", href: "/schedule" },
      { key: "yard", code: "S-03", label: "야드 상태", href: "/yard" },
      { key: "calculator", code: "S-04", label: "도입 전 계산기", href: "#", disabled: true },
    ],
  },
  { group: "정산", items: [{ key: "settlement", code: "S-05", label: "월 정산", href: "/settlement" }] },
  { group: "투자자", items: [{ key: "investor", code: "S-06", label: "투자자 앱", href: "/investor" }] },
  { group: "공개", items: [{ key: "verify", code: "S-07", label: "검증", href: "/verify" }] },
  { group: "운영", items: [{ key: "admin", code: "S-08", label: "관리자", href: "/admin" }] },
];

function visible(role: Role) {
  const tabs = TABS[role];
  return NAV.map((g) => ({
    group: g.group,
    // S-04 는 아직 준비 중 — 터미널 화면을 볼 수 있는 역할에게만 흐리게 보여 준다
    items: g.items.filter((i) => tabs.includes(i.key) || (i.key === "calculator" && tabs.includes("forecast"))),
  })).filter((g) => g.items.length > 0);
}

export function Shell({ children }: { children: ReactNode }) {
  const { role } = useSession();
  const path = usePathname();
  const groups = visible(role);

  // 왼쪽 240px 흰 띠 — 긴 화면을 통째로 캡처해도 사이드바 배경이 끊기지 않도록
  return (
    <div className="min-h-screen lg:flex lg:bg-[linear-gradient(to_right,#fff_240px,transparent_240px)]">
      {/* ── PC 사이드바 ── */}
      <aside className="sticky top-0 hidden h-screen w-[240px] shrink-0 flex-col border-r border-line bg-white px-4 py-6 lg:flex">
        <Link href="/" className="px-2">
          <Logo />
        </Link>
        <nav className="thin-scroll mt-7 flex-1 overflow-y-auto">
          {groups.map((g) => (
            <div key={g.group} className="mb-4">
              <div className="px-2 pb-1.5 text-[11px] font-semibold text-faint">{g.group}</div>
              {g.items.map((i) => {
                const active = path.startsWith(i.href) && !i.disabled;
                return i.disabled ? (
                  <div
                    key={i.key}
                    className="flex h-9 cursor-not-allowed items-center gap-2.5 rounded-[9px] px-2.5 text-[13.5px] text-faint"
                    title="도입 전 계산기(AI-07)는 다음 단계에서 공개합니다"
                  >
                    <span className="num w-8 text-[11px]">{i.code}</span>
                    {i.label}
                    <span className="ml-auto text-[10.5px]">준비 중</span>
                  </div>
                ) : (
                  <Link
                    key={i.key}
                    href={i.href}
                    className={`flex h-9 items-center gap-2.5 rounded-[9px] px-2.5 text-[13.5px] transition-colors ${
                      active ? "bg-purple-soft font-bold text-purple-ink" : "text-ink-2 hover:bg-canvas"
                    }`}
                  >
                    <span className={`num w-8 text-[11px] ${active ? "text-purple-ink" : "text-faint"}`}>{i.code}</span>
                    {i.label}
                  </Link>
                );
              })}
            </div>
          ))}
        </nav>
        <DemoPanel />
      </aside>

      {/* ── 모바일 머리 + 탭 ── */}
      <header className="sticky top-0 z-30 border-b border-line bg-white/95 backdrop-blur lg:hidden">
        <div className="flex h-14 items-center justify-between px-4">
          <Link href="/">
            <Logo size={20} />
          </Link>
          <MobileDemo />
        </div>
        <nav className="thin-scroll flex gap-1 overflow-x-auto px-3 pb-2">
          {groups
            .flatMap((g) => g.items)
            .filter((i) => !i.disabled)
            .map((i) => {
              const active = path.startsWith(i.href);
              return (
                <Link
                  key={i.key}
                  href={i.href}
                  className={`shrink-0 rounded-full px-3 py-1.5 text-[13px] ${
                    active ? "bg-purple-soft font-bold text-purple-ink" : "text-muted"
                  }`}
                >
                  {i.label}
                </Link>
              );
            })}
        </nav>
      </header>

      <main className="min-w-0 flex-1 px-4 py-6 md:px-8 md:py-8 xl:px-10">
        <div className="mx-auto grid max-w-[1200px] gap-5">{children}</div>
      </main>
      <LiveToast />
    </div>
  );
}

// ──────────────────────────────────────────────────────────────────────
// 시연 조작판 — 역할 전환 · 지갑(Phantom 또는 모의) · 초기화 · 지연 이벤트
// ──────────────────────────────────────────────────────────────────────

function DemoPanel() {
  const { role, setRole, wallet, walletKind, connectWallet, disconnectWallet, live } = useSession();
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  // 시연 초기화 · 지연 이벤트는 운영사 · 터미널 권한으로 부른다(BE 권한 검사와 같게)
  const call = async (kind: "reset" | "delay") => {
    setBusy(kind);
    setMsg(null);
    try {
      if (kind === "reset") {
        await api("/demo/reset", { role: "operator", wallet: null }, { method: "POST", body: { wallet } });
        setMsg("초기화 완료 — 내일 순서표 v1 · 11월 정산 확정 상태");
      } else {
        const r = await api<{ schedule_id: string; changed_count: number }>(
          "/demo/events/EV-DELAY-01",
          { role: "terminal", wallet: null },
          { method: "POST" },
        );
        setMsg(`VSL-04 2시간 지연 → ${r.schedule_id} (${r.changed_count}개 변경)`);
      }
    } catch (e) {
      setMsg((e as ApiError).message);
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="mt-3 rounded-[12px] border border-line bg-canvas p-3">
      <div className="flex items-center justify-between">
        <span className="inline-flex h-[20px] items-center gap-1.5 rounded-full bg-orange-soft px-2 text-[11px] font-bold text-orange">
          <span className="h-1.5 w-1.5 rounded-full bg-orange" />
          시연판
        </span>
        <span className={`text-[10.5px] ${live ? "text-green-ink" : "text-faint"}`}>{live ? "● 실시간 연결" : "○ 연결 대기"}</span>
      </div>
      <p className="mt-2 text-[11px] leading-[1.5] text-muted">
        가상 터미널 · 가상 데이터
        <br />
        Solana Devnet · 모의 본인 확인
      </p>

      <label className="mt-3 block text-[10.5px] font-semibold text-faint">보는 사람</label>
      <select
        value={role}
        onChange={(e) => setRole(e.target.value as Role)}
        className="mt-1 h-8 w-full rounded-[8px] border border-line bg-white px-2 text-[12.5px] font-semibold text-ink"
      >
        {(Object.keys(ROLE_LABEL) as Role[]).map((r) => (
          <option key={r} value={r}>
            {ROLE_LABEL[r]}
          </option>
        ))}
      </select>

      <div className="mt-2 flex items-center justify-between text-[11.5px]">
        <span className="text-faint">{walletKind === "phantom" ? "Phantom" : "모의 지갑"}</span>
        {wallet ? (
          <button onClick={disconnectWallet} className="num font-semibold text-ink-2 hover:text-red" title="연결 해제">
            {shortWallet(wallet)}
          </button>
        ) : (
          <button onClick={connectWallet} className="font-semibold text-purple-ink">
            연결
          </button>
        )}
      </div>

      <div className="mt-3 grid grid-cols-2 gap-1.5">
        <button
          onClick={() => call("reset")}
          disabled={!!busy}
          className="h-8 rounded-[8px] border border-line bg-white text-[11.5px] font-semibold text-ink-2 hover:bg-white/60 disabled:text-faint"
        >
          {busy === "reset" ? "초기화 중…" : "시연 초기화"}
        </button>
        <button
          onClick={() => call("delay")}
          disabled={!!busy}
          className="h-8 rounded-[8px] bg-navy text-[11.5px] font-semibold text-white hover:bg-ink disabled:opacity-60"
        >
          {busy === "delay" ? "재계산 중…" : "접안 지연"}
        </button>
      </div>
      {msg && <p className="mt-2 text-[10.5px] leading-snug text-muted">{msg}</p>}
    </div>
  );
}

/** 모바일 머리 오른쪽 — 시연판 표시 + 역할 바꾸기. */
function MobileDemo() {
  const { role, setRole } = useSession();
  return (
    <div className="flex items-center gap-2">
      <select
        value={role}
        onChange={(e) => setRole(e.target.value as Role)}
        aria-label="보는 사람"
        className="h-7 rounded-full border border-line bg-white px-2 text-[11.5px] font-semibold text-ink-2"
      >
        {(Object.keys(ROLE_LABEL) as Role[]).map((r) => (
          <option key={r} value={r}>
            {ROLE_LABEL[r]}
          </option>
        ))}
      </select>
      <span className="inline-flex h-[22px] items-center gap-1 rounded-full bg-orange-soft px-2 text-[11px] font-bold text-orange">
        ● 시연판
      </span>
    </div>
  );
}

// ──────────────────────────────────────────────────────────────────────
// 실시간 알림 토스트 (FE-04)
// ──────────────────────────────────────────────────────────────────────

function describe(e: LiveEvent): { title: string; body: string; href?: string } | null {
  const d = e.data as Record<string, string | number>;
  switch (e.kind) {
    case "schedule_recalc":
      return {
        title: `${d.vessel_id} 접안 ${Number(d.delay_minutes) > 0 ? "지연" : "변경"} — 순서표 다시 계산`,
        body: `${d.schedule_id} · 컨테이너 ${d.changed_count}개 시각이 바뀌었습니다. 재승인이 필요합니다`,
        href: "/schedule",
      };
    case "schedule_decision":
      return { title: `${d.schedule_id} ${d.action === "approve" ? "승인" : d.action === "reject" ? "반려" : "수정 승인"}`, body: "감사 기록에 남았습니다" };
    case "settlement_confirmed":
      return { title: `${d.month} 정산 확정`, body: "원본 지문이 고정됐습니다 — 누구나 S-07 에서 대조할 수 있습니다", href: "/verify" };
    case "peak_risk":
      return { title: "내일 피크 위험", body: "이번 달 최대 전력을 넘길 수 있습니다 — 추천 순서표를 확인하세요", href: "/forecast" };
    default:
      return null;
  }
}

function LiveToast() {
  const { lastEvent } = useSession();
  const [closed, setClosed] = useState<string | null>(null);
  const key = lastEvent ? `${lastEvent.kind}@${lastEvent.at}` : null;

  // 7초 뒤 저절로 닫는다
  useEffect(() => {
    if (!key) return;
    const t = setTimeout(() => setClosed(key), 7000);
    return () => clearTimeout(t);
  }, [key]);

  const d = lastEvent ? describe(lastEvent) : null;
  if (!d || key === closed) return null;
  const close = () => setClosed(key);
  return (
    <div className="fade-up fixed right-4 bottom-4 z-50 w-[min(360px,calc(100vw-2rem))] rounded-[14px] bg-navy p-4 text-white shadow-[0_12px_40px_rgba(15,19,48,0.35)]">
      <div className="flex items-start gap-3">
        <span className="pulse-ring mt-1 h-2.5 w-2.5 shrink-0 rounded-full bg-purple" />
        <div className="min-w-0">
          <div className="text-[13.5px] font-bold">{d.title}</div>
          <p className="mt-1 text-[12px] leading-relaxed text-white/70">{d.body}</p>
          {d.href && (
            <Link href={d.href} onClick={close} className="mt-2 inline-block text-[12px] font-bold text-green">
              확인하기 →
            </Link>
          )}
        </div>
        <button onClick={close} className="ml-auto text-white/50 hover:text-white" aria-label="닫기">
          ✕
        </button>
      </div>
    </div>
  );
}
