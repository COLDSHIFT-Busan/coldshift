"use client";

/**
 * 15분 전력 곡선 (S-01 · S-02 · S-03).
 *
 *   x  0~24시 (96칸, 칸 시작 시각에 점)
 *   y  MW (값은 kW 로 받고 표시만 MW)
 *   배경  최대부하 시간대(주황 옅은 띠) · 이번 달 최대 전력(빨간 점선)
 *
 * 곡선 종류
 *   dashed    회색 점선 — 조정 전 · 계획
 *   solid     보라→초록 그라디언트 선 + 옅은 보라 면 — 예측 · 조정 후
 * 마우스를 올리면 그 칸의 값을 모두 보여 준다.
 */

import { useId, useMemo, useState } from "react";

import { mw, slotTime } from "@/lib/format";
import { useWidth } from "@/lib/hooks";

export interface Series {
  label: string;
  values: number[]; // kW, 96칸
  kind: "dashed" | "solid";
}

interface Props {
  series: Series[];
  peakHours?: [number, number];
  monthlyPeakKw?: number;
  /** 강조할 점 — 예: 예측 최대 */
  mark?: { slot: number; kw: number; label: string };
  /** 이 칸까지 실선, 이후는 그리지 않음 (S-03 지금 시각) */
  nowSlot?: number;
  height?: number;
}

const PAD = { l: 44, r: 16, t: 22, b: 28 };

export function LoadChart({ series, peakHours = [18, 21], monthlyPeakKw, mark, nowSlot, height = 260 }: Props) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const gid = useId().replace(/:/g, "");

  const geo = useMemo(() => {
    const all = series.flatMap((s) => s.values).concat(monthlyPeakKw ?? 0);
    const topMw = Math.max(1, Math.ceil(Math.max(...all) / 1000 + 0.2));
    const w = Math.max(0, width - PAD.l - PAD.r);
    const h = height - PAD.t - PAD.b;
    const x = (slot: number) => PAD.l + (slot / 95) * w;
    const y = (kw: number) => PAD.t + h - (kw / 1000 / topMw) * h;
    return { topMw, w, h, x, y };
  }, [series, monthlyPeakKw, width, height]);

  const path = (vals: number[], upto = 95) =>
    vals
      .slice(0, upto + 1)
      .map((v, i) => `${i === 0 ? "M" : "L"}${geo.x(i).toFixed(1)},${geo.y(v).toFixed(1)}`)
      .join("");

  const area = (vals: number[], upto = 95) =>
    `${path(vals, upto)}L${geo.x(Math.min(upto, vals.length - 1)).toFixed(1)},${geo.y(0)}L${geo.x(0)},${geo.y(0)}Z`;

  const hourX = (h: number) => PAD.l + ((h * 4) / 96) * (geo.w * (96 / 95));

  const onMove = (e: React.MouseEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const slot = Math.round(((e.clientX - r.left - PAD.l) / geo.w) * 95);
    setHover(slot >= 0 && slot < 96 ? slot : null);
  };

  const peakX0 = Math.min(hourX(peakHours[0]), PAD.l + geo.w);
  const peakX1 = Math.min(hourX(peakHours[1]), PAD.l + geo.w);

  return (
    <div ref={ref} className="relative w-full select-none" style={{ height }}>
      {width > 0 && (
        <svg width={width} height={height} onMouseMove={onMove} onMouseLeave={() => setHover(null)} className="block">
          <defs>
            <linearGradient id={`stroke-${gid}`} x1="0" x2="1" y1="0" y2="0">
              <stop offset="0%" stopColor="#9945FF" />
              <stop offset="100%" stopColor="#14F195" />
            </linearGradient>
            <linearGradient id={`fill-${gid}`} x1="0" x2="0" y1="0" y2="1">
              <stop offset="0%" stopColor="#9945FF" stopOpacity="0.14" />
              <stop offset="100%" stopColor="#9945FF" stopOpacity="0.02" />
            </linearGradient>
          </defs>

          {/* 최대부하 시간 띠 */}
          <rect x={peakX0} y={PAD.t} width={peakX1 - peakX0} height={geo.h} fill="#FFF1E8" />
          <text x={peakX0 + 6} y={PAD.t + geo.h - 8} className="fill-orange text-[11px] font-semibold">
            최대부하 {peakHours[0]}~{peakHours[1]}시
          </text>

          {/* 가로 눈금 */}
          {Array.from({ length: geo.topMw + 1 }, (_, i) => (
            <g key={i}>
              <line x1={PAD.l} x2={PAD.l + geo.w} y1={geo.y(i * 1000)} y2={geo.y(i * 1000)} stroke="#EEF0F4" />
              <text x={PAD.l - 8} y={geo.y(i * 1000) + 4} textAnchor="end" className="num fill-faint text-[10.5px]">
                {i} MW
              </text>
            </g>
          ))}
          {/* 세로 눈금 — 3시간마다 */}
          {Array.from({ length: 9 }, (_, i) => (
            <text
              key={i}
              x={Math.min(hourX(i * 3), PAD.l + geo.w)}
              y={height - 8}
              textAnchor={i === 8 ? "end" : "middle"}
              className="num fill-faint text-[10.5px]"
            >
              {String(i * 3).padStart(2, "0")}:00
            </text>
          ))}

          {/* 이번 달 최대 */}
          {monthlyPeakKw !== undefined && (
            <g>
              <line
                x1={PAD.l}
                x2={PAD.l + geo.w}
                y1={geo.y(monthlyPeakKw)}
                y2={geo.y(monthlyPeakKw)}
                stroke="#E03131"
                strokeDasharray="5 4"
                strokeWidth={1.2}
              />
              <text x={PAD.l + 8} y={geo.y(monthlyPeakKw) - 6} className="num fill-red text-[11px] font-bold">
                이번 달 최대 {mw(monthlyPeakKw)} MW
              </text>
            </g>
          )}

          {/* 곡선 */}
          {series.map((s) =>
            s.kind === "solid" ? (
              <g key={s.label}>
                <path d={area(s.values, nowSlot ?? 95)} fill={`url(#fill-${gid})`} />
                <path
                  d={path(s.values, nowSlot ?? 95)}
                  fill="none"
                  stroke={`url(#stroke-${gid})`}
                  strokeWidth={2.4}
                  strokeLinejoin="round"
                />
              </g>
            ) : (
              <path key={s.label} d={path(s.values)} fill="none" stroke="#A3A6B8" strokeWidth={1.6} strokeDasharray="5 4" />
            ),
          )}

          {/* 지금 시각 */}
          {nowSlot !== undefined && (
            <g>
              <line x1={geo.x(nowSlot)} x2={geo.x(nowSlot)} y1={PAD.t} y2={PAD.t + geo.h} stroke="#14142B" strokeDasharray="3 3" />
              <rect x={geo.x(nowSlot) - 36} y={PAD.t - 20} width={72} height={18} rx={9} fill="#14142B" />
              <text x={geo.x(nowSlot)} y={PAD.t - 7} textAnchor="middle" className="num fill-white text-[10.5px] font-bold">
                지금 {slotTime(nowSlot)}
              </text>
            </g>
          )}

          {/* 강조 점 */}
          {mark && hover === null && (
            <g>
              <circle cx={geo.x(mark.slot)} cy={geo.y(mark.kw)} r={5} fill="#fff" stroke="#9945FF" strokeWidth={2.4} />
              <rect
                x={Math.min(geo.x(mark.slot) - 56, PAD.l + geo.w - 112)}
                y={geo.y(mark.kw) - 32}
                width={112}
                height={20}
                rx={10}
                fill="#9945FF"
              />
              <text
                x={Math.min(geo.x(mark.slot), PAD.l + geo.w - 56)}
                y={geo.y(mark.kw) - 18}
                textAnchor="middle"
                className="num fill-white text-[11px] font-bold"
              >
                {mark.label}
              </text>
            </g>
          )}

          {/* 마우스 위치 */}
          {hover !== null && <line x1={geo.x(hover)} x2={geo.x(hover)} y1={PAD.t} y2={PAD.t + geo.h} stroke="#C9CBD8" />}
        </svg>
      )}
      {hover !== null && width > 0 && (
        <div
          className="pointer-events-none absolute top-2 z-10 min-w-[150px] rounded-[10px] border border-line bg-white px-3 py-2 shadow-[0_6px_20px_rgba(20,20,43,0.10)]"
          style={{ left: Math.min(Math.max(geo.x(hover) + 12, 0), width - 170) }}
        >
          <div className="num text-[11.5px] font-bold text-ink">
            {slotTime(hover)}~{slotTime(hover + 1)}
          </div>
          {series.map((s) => (
            <div key={s.label} className="num mt-0.5 flex justify-between gap-5 text-[11.5px] text-muted">
              <span>{s.label}</span>
              <span className="font-semibold text-ink">{mw(s.values[hover])} MW</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
