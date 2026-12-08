"use client";

/**
 * 이번 달 돈의 흐름 — 폭포 막대 (S-05 · SV-03~05).
 *
 * 단계마다 앞 단계 끝에서 이어 쌓는다.
 *   up      보라  더하는 항목(절감)
 *   down    주황  빼는 항목(옮긴 사용량 요금 · 운영비 · 터미널 몫)
 *   total   먹색  중간 합계(확정 절감액) — 0 에서 다시 세운다
 *   result  초록  투자자 배분
 */

import { manwon } from "@/lib/format";
import { useWidth } from "@/lib/hooks";

export interface Step {
  label: string;
  won: number;
  kind: "up" | "down" | "total" | "result";
}

const COLOR = { up: "#9945FF", down: "#E8590C", total: "#14142B", result: "#14F195" };
const LABEL = { up: "#7C3AED", down: "#E8590C", total: "#14142B", result: "#008C5A" };

export function Waterfall({ steps, height = 300 }: { steps: Step[]; height?: number }) {
  const [ref, width] = useWidth<HTMLDivElement>();

  // 각 막대의 시작 · 끝 높이(원) — 합계 · 결과 막대는 0 에서 다시 세운다
  const bars = steps.reduce<(Step & { from: number; to: number })[]>((acc, s) => {
    const prev = acc.length ? acc[acc.length - 1].to : 0;
    const fresh = s.kind === "total" || s.kind === "result";
    acc.push({ ...s, from: fresh ? 0 : prev, to: fresh ? s.won : prev + s.won });
    return acc;
  }, []);
  const top = Math.max(...bars.flatMap((b) => [b.from, b.to])) * 1.12;

  const padT = 26;
  const padB = 40;
  const h = height - padT - padB;
  const slot = width / Math.max(1, steps.length);
  const bw = Math.min(56, slot * 0.56);
  const y = (won: number) => padT + h - (won / top) * h;

  return (
    <div ref={ref} className="w-full" style={{ height }}>
      {width > 0 && (
        <svg width={width} height={height} className="block">
          <line x1={0} x2={width} y1={y(0)} y2={y(0)} stroke="#E6E7EE" />
          {bars.map((b, i) => {
            const cx = slot * i + slot / 2;
            const y1 = y(Math.max(b.from, b.to));
            const y2 = y(Math.min(b.from, b.to));
            const next = bars[i + 1];
            const sign = b.kind === "up" ? "+" : b.kind === "down" ? "−" : "";
            return (
              <g key={b.label}>
                <rect x={cx - bw / 2} y={y1} width={bw} height={Math.max(2, y2 - y1)} rx={4} fill={COLOR[b.kind]} />
                {/* 다음 막대로 이어지는 점선 */}
                {next && next.kind !== "total" && next.kind !== "result" && (
                  <line x1={cx + bw / 2} x2={cx + slot - bw / 2} y1={y(b.to)} y2={y(b.to)} stroke="#C9CBD8" strokeDasharray="3 3" />
                )}
                <text x={cx} y={y1 - 8} textAnchor="middle" className="num text-[12px] font-bold" fill={LABEL[b.kind]}>
                  {sign}
                  {manwon(Math.abs(b.won))}
                </text>
                <text x={cx} y={height - 20} textAnchor="middle" className="fill-muted text-[11.5px]">
                  {b.label.split("\n")[0]}
                </text>
                {b.label.includes("\n") && (
                  <text x={cx} y={height - 6} textAnchor="middle" className="fill-faint text-[10.5px]">
                    {b.label.split("\n")[1]}
                  </text>
                )}
              </g>
            );
          })}
        </svg>
      )}
    </div>
  );
}
