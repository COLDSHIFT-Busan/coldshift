/**
 * 화면 공용 부품 — 피그마 화면 설계의 카드 · 지표 · 배지 · 버튼 규격.
 *
 *   카드      흰 바탕, 1px 선(#E6E7EE), 모서리 14, 안쪽 여백 24
 *   지표 줄   한 카드 안에 4칸, 칸 사이 세로 구분선
 *   배지      둥근 알약, 상태별 색(추천 주황 · 승인 초록 · 기록 보라 · 경고 빨강)
 */

import Link from "next/link";
import type { ReactNode } from "react";

type Tone = "purple" | "green" | "orange" | "red" | "gray" | "navy";

const TONE_BADGE: Record<Tone, string> = {
  purple: "bg-purple-soft text-purple-ink",
  green: "bg-green-soft text-green-ink",
  orange: "bg-orange-soft text-orange",
  red: "bg-red-soft text-red",
  gray: "bg-line-2 text-muted",
  navy: "bg-navy text-white",
};

export function Badge({ tone = "gray", dot = false, children }: { tone?: Tone; dot?: boolean; children: ReactNode }) {
  return (
    <span
      className={`inline-flex h-[22px] shrink-0 items-center gap-1.5 rounded-full px-2.5 text-[12px] font-semibold ${TONE_BADGE[tone]}`}
    >
      {dot && <span className="h-1.5 w-1.5 rounded-full bg-current" />}
      {children}
    </span>
  );
}

export function Card({
  title,
  sub,
  right,
  children,
  className = "",
  pad = true,
}: {
  title?: ReactNode;
  sub?: ReactNode;
  right?: ReactNode;
  children: ReactNode;
  className?: string;
  pad?: boolean;
}) {
  return (
    <section className={`rounded-[14px] border border-line bg-white ${pad ? "p-5 md:p-6" : ""} ${className}`}>
      {(title || right) && (
        <header className={`mb-4 flex flex-wrap items-center gap-x-3 gap-y-2 ${pad ? "" : "px-5 pt-5 md:px-6 md:pt-6"}`}>
          {title && <h2 className="text-[16px] font-bold text-ink">{title}</h2>}
          {sub && <span className="text-[12.5px] text-faint">{sub}</span>}
          {right && <div className="ml-auto flex items-center gap-2">{right}</div>}
        </header>
      )}
      {children}
    </section>
  );
}

/** 카드 머리 옆에 붙는 범례 한 칸. */
export function Legend({ kind, color, children }: { kind: "line" | "dash" | "box"; color: string; children: ReactNode }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-[12px] text-muted">
      {kind === "box" ? (
        <span className="h-2.5 w-3.5 rounded-[3px]" style={{ background: color }} />
      ) : (
        <span
          className="h-0 w-4"
          style={{ borderTop: `2px ${kind === "dash" ? "dashed" : "solid"} ${color}` }}
        />
      )}
      {children}
    </span>
  );
}

export interface StatItem {
  label: string;
  value: ReactNode;
  unit?: string;
  note?: ReactNode;
  tone?: "ink" | "purple" | "green" | "orange" | "red";
}

const VALUE_TONE = {
  ink: "text-ink",
  purple: "text-purple-ink",
  green: "text-green-ink",
  orange: "text-orange",
  red: "text-red",
};

/** 화면 머리 아래 지표 4칸. 모바일에서는 2칸씩 두 줄. */
export function StatRow({ items }: { items: StatItem[] }) {
  return (
    <section className="grid grid-cols-2 rounded-[14px] border border-line bg-white md:grid-cols-4">
      {items.map((s, i) => (
        <div
          key={s.label}
          className={`px-5 py-5 md:px-6 ${i % 2 === 1 ? "border-l border-line" : ""} ${
            i >= 2 ? "border-t border-line md:border-t-0" : ""
          } ${i === 2 ? "md:border-l" : ""}`}
        >
          <div className="text-[12.5px] font-medium text-muted">{s.label}</div>
          <div className={`num mt-1.5 flex items-baseline gap-1 ${VALUE_TONE[s.tone ?? "ink"]}`}>
            <span className="text-[26px] leading-none font-[780] md:text-[30px]">{s.value}</span>
            {s.unit && <span className="text-[13px] font-semibold text-muted">{s.unit}</span>}
          </div>
          {s.note && <div className="mt-2 text-[12px] leading-snug text-faint">{s.note}</div>}
        </div>
      ))}
    </section>
  );
}

type BtnKind = "primary" | "secondary" | "danger" | "ghost";

const BTN: Record<BtnKind, string> = {
  primary: "bg-purple text-white hover:bg-[#8a33f5] disabled:bg-[#cdb0ff]",
  secondary: "border border-line bg-white text-ink hover:bg-canvas disabled:text-faint",
  danger: "bg-orange text-white hover:bg-[#d24f08] disabled:bg-[#f4b892]",
  ghost: "text-muted hover:text-ink hover:bg-canvas",
};

export function Button({
  kind = "secondary",
  size = "md",
  className = "",
  ...rest
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { kind?: BtnKind; size?: "sm" | "md" | "lg" }) {
  const sz = size === "sm" ? "h-8 px-3 text-[12.5px]" : size === "lg" ? "h-12 px-5 text-[15px]" : "h-10 px-4 text-[13.5px]";
  return (
    <button
      {...rest}
      className={`inline-flex shrink-0 items-center justify-center gap-1.5 rounded-[10px] font-semibold whitespace-nowrap transition-colors disabled:cursor-not-allowed ${sz} ${BTN[kind]} ${className}`}
    />
  );
}

export function LinkButton({ href, kind = "secondary", children }: { href: string; kind?: BtnKind; children: ReactNode }) {
  return (
    <Link
      href={href}
      className={`inline-flex h-10 shrink-0 items-center justify-center rounded-[10px] px-4 text-[13.5px] font-semibold whitespace-nowrap transition-colors ${BTN[kind]}`}
    >
      {children}
    </Link>
  );
}

/** 화면 제목 줄 — 제목 · 상태 배지 · 한 줄 설명 · 오른쪽 버튼들. */
export function PageHeader({
  title,
  badge,
  sub,
  actions,
}: {
  title: string;
  badge?: ReactNode;
  sub?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <header className="flex flex-wrap items-start gap-x-4 gap-y-3">
      <div className="min-w-0">
        <div className="flex items-center gap-2.5">
          <h1 className="text-[24px] font-[800] tracking-[-0.03em] text-ink md:text-[28px]">{title}</h1>
          {badge}
        </div>
        {sub && <p className="mt-1 text-[13px] text-muted">{sub}</p>}
      </div>
      {actions && <div className="ml-auto flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}

/** 두 칸 짜리 이름표 — 「항목 · 값」 목록. */
export function KV({ k, children }: { k: string; children: ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-4 py-1.5 text-[13.5px]">
      <span className="shrink-0 text-muted">{k}</span>
      <span className="num text-right font-semibold text-ink">{children}</span>
    </div>
  );
}

/** 불러오는 중 · 오류 · 권한 없음 상태. */
export function Status({ loading, error, status }: { loading?: boolean; error?: string | null; status?: number | null }) {
  if (error) {
    const forbidden = status === 403;
    return (
      <div className="rounded-[14px] border border-line bg-white px-6 py-10 text-center">
        <div className="text-[15px] font-bold text-ink">{forbidden ? "이 역할로는 볼 수 없는 화면입니다" : "불러오지 못했습니다"}</div>
        <p className="mt-2 text-[13px] text-muted">{forbidden ? "왼쪽 아래 「보는 사람」에서 역할을 바꿔 보세요" : error}</p>
      </div>
    );
  }
  if (loading) {
    return (
      <div className="grid gap-4">
        {[0, 1, 2].map((i) => (
          <div key={i} className="h-28 animate-pulse rounded-[14px] border border-line bg-white" />
        ))}
      </div>
    );
  }
  return null;
}

/** 숫자 · 길이 0~1 → 보라→초록 진행 막대. */
export function Progress({ value, height = 6 }: { value: number; height?: number }) {
  return (
    <div className="w-full overflow-hidden rounded-full bg-line-2" style={{ height }}>
      <div className="brand-gradient h-full rounded-full" style={{ width: `${Math.max(0, Math.min(1, value)) * 100}%` }} />
    </div>
  );
}

/** 오류 · 결과 한 줄 알림. */
export function Notice({ tone, children }: { tone: "red" | "green" | "orange" | "purple"; children: ReactNode }) {
  const c = {
    red: "bg-red-soft text-red",
    green: "bg-green-soft text-green-ink",
    orange: "bg-orange-soft text-orange",
    purple: "bg-purple-soft text-purple-ink",
  }[tone];
  return <div className={`rounded-[10px] px-4 py-3 text-[13px] leading-relaxed font-medium ${c}`}>{children}</div>;
}
