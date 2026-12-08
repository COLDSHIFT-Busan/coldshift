/**
 * COLDSHIFT 로고 — 피그마 로고 컴포넌트(121:2)의 심볼을 SVG 로 옮긴 것.
 *   뒤의 보라 언덕 = 원래 피크, 앞의 초록 언덕 = 앞당긴 피크.
 *   두 언덕 사이 틈은 boolean 빼기로 비워 둔다(배경색과 무관하게 보이도록 mask 사용).
 */

import { useId } from "react";

export function LogoMark({ size = 22 }: { size?: number }) {
  const id = useId().replace(/:/g, "");
  return (
    <svg width={size} height={(size * 26) / 30} viewBox="0 0 30 26" aria-hidden>
      <defs>
        <mask id={`gap-${id}`}>
          <rect width="30" height="26" fill="#fff" />
          {/* 초록 언덕을 조금 키운 모양만큼 보라 언덕을 깎아 틈을 만든다 */}
          <path d="M0 27V18.5a7.5 7.5 0 0 1 15 0V27Z" fill="#000" />
        </mask>
      </defs>
      <path d="M9.5 26V12a9.25 9.25 0 0 1 18.5 0v14Z" fill="#9945FF" mask={`url(#gap-${id})`} />
      <path d="M1.5 26v-7.5a6 6 0 0 1 12 0V26Z" fill="#14F195" />
    </svg>
  );
}

export function Logo({ inverse = false, size = 22 }: { inverse?: boolean; size?: number }) {
  return (
    <span className="inline-flex items-center gap-2">
      <LogoMark size={size} />
      <span
        className={`font-[820] tracking-[-0.02em] ${inverse ? "text-white" : "text-ink"}`}
        style={{ fontSize: Math.round(size * 0.78) }}
      >
        COLDSHIFT
      </span>
    </span>
  );
}
