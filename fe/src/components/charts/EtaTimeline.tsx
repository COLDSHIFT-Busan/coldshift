"use client";

/**
 * 선박 도착 예측 (S-01 타임라인 탭 · OP-01 · AI-01).
 *
 * 배 한 척이 한 줄:
 *   ┆  회색 세로 눈금  = 선사 스케줄 시각
 *   ▬  옅은 보라 막대 = 오차 구간(eta_low ~ eta_high)
 *   ●  보라 점        = 예측 도착
 * 줄을 누르면 그 배의 예측 근거(상위 요인 · 기여 시간)를 말풍선으로 보여 준다.
 */

import { useState } from "react";

import { hhmm, hourOfDay } from "@/lib/format";
import { useWidth } from "@/lib/hooks";
import type { VesselBrief, VesselEta } from "@/lib/types";

interface Props {
  date: string;
  vessels: VesselBrief[];
  etas: VesselEta[];
  peakHours: [number, number];
}

const LEFT = 150;
const ROW = 34;

export function EtaTimeline({ date, vessels, etas, peakHours }: Props) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [open, setOpen] = useState<string | null>(null);
  const w = Math.max(0, width - LEFT - 12);
  const x = (h: number) => LEFT + (Math.max(0, Math.min(24, h)) / 24) * w;
  const etaOf = Object.fromEntries(etas.map((e) => [e.vessel_id, e]));
  const height = vessels.length * ROW + 30;

  return (
    <div ref={ref} className="relative w-full" style={{ height }}>
      {width > 0 && (
        <svg width={width} height={height} className="block">
          <rect x={x(peakHours[0])} y={0} width={x(peakHours[1]) - x(peakHours[0])} height={height - 26} fill="#FFF1E8" />
          {Array.from({ length: 9 }, (_, i) => (
            <g key={i}>
              <line x1={x(i * 3)} x2={x(i * 3)} y1={0} y2={height - 26} stroke="#F0F1F5" />
              <text
                x={x(i * 3)}
                y={height - 8}
                textAnchor={i === 8 ? "end" : "middle"}
                className="num fill-faint text-[10.5px]"
              >
                {String(i * 3).padStart(2, "0")}:00
              </text>
            </g>
          ))}
          {vessels.map((v, i) => {
            const e = etaOf[v.vessel_id];
            const cy = i * ROW + ROW / 2;
            const lo = hourOfDay(e.eta_low, date);
            const hi = hourOfDay(e.eta_high, date);
            const eta = hourOfDay(e.eta, date);
            const sch = hourOfDay(v.schedule_eta, date);
            const inPeak = eta >= peakHours[0] && eta < peakHours[1];
            return (
              <g
                key={v.vessel_id}
                className="cursor-pointer"
                onClick={() => setOpen(open === v.vessel_id ? null : v.vessel_id)}
              >
                <rect x={0} y={cy - ROW / 2} width={width} height={ROW} fill={open === v.vessel_id ? "#F7F2FF" : "transparent"} />
                <text x={4} y={cy + 4} className="fill-ink text-[12.5px] font-bold">
                  {v.vessel_id}
                </text>
                <text x={68} y={cy + 4} className="fill-faint text-[11px]">
                  {v.berth} · 리퍼 {v.reefer_count}
                </text>
                <rect x={x(lo)} y={cy - 5} width={Math.max(4, x(hi) - x(lo))} height={10} rx={5} fill={inPeak ? "#FFD9C2" : "#E4D2FF"} />
                <line x1={x(sch)} x2={x(sch)} y1={cy - 9} y2={cy + 9} stroke="#A3A6B8" strokeWidth={1.5} strokeDasharray="2 2" />
                <circle cx={x(eta)} cy={cy} r={5} fill={inPeak ? "#E8590C" : "#9945FF"} stroke="#fff" strokeWidth={2} />
              </g>
            );
          })}
        </svg>
      )}

      {/* 예측 근거 말풍선 */}
      {open &&
        width > 0 &&
        (() => {
          const i = vessels.findIndex((v) => v.vessel_id === open);
          const v = vessels[i];
          const e = etaOf[open];
          const left = Math.min(x(hourOfDay(e.eta, date)) + 14, width - 280);
          const top = Math.min(i * ROW + 4, height - 150);
          const maxC = Math.max(0.5, ...e.factors.map((f) => Math.abs(f.contribution_h)));
          return (
            <div
              className="fade-up absolute z-10 w-[268px] rounded-[12px] border border-line bg-white p-4 shadow-[0_10px_30px_rgba(20,20,43,0.12)]"
              style={{ left: Math.max(0, left), top }}
            >
              <div className="flex items-baseline gap-2">
                <span className="text-[13px] font-bold text-ink">{v.vessel_id}</span>
                <span className="num text-[12px] text-muted">
                  예측 {hhmm(e.eta)} · 구간 {hhmm(e.eta_low)}~{hhmm(e.eta_high)}
                </span>
              </div>
              <div className="mt-0.5 text-[11.5px] text-faint">스케줄 {hhmm(v.schedule_eta)} · 예측 근거 상위 3</div>
              {e.factors.length === 0 ? (
                <p className="mt-3 text-[12px] text-muted">스케줄과 차이가 없어 표시할 요인이 없습니다</p>
              ) : (
                <div className="mt-3 grid gap-2">
                  {e.factors.map((f) => (
                    <div key={f.name} className="grid grid-cols-[90px_1fr_44px] items-center gap-2 text-[12px]">
                      <span className="truncate text-ink-2">{f.name}</span>
                      <span className="h-1.5 rounded-full bg-line-2">
                        <span
                          className="block h-full rounded-full bg-orange"
                          style={{ width: `${(Math.abs(f.contribution_h) / maxC) * 100}%` }}
                        />
                      </span>
                      <span className="num text-right font-bold text-orange">
                        {f.contribution_h >= 0 ? "+" : ""}
                        {f.contribution_h.toFixed(1)}h
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          );
        })()}
    </div>
  );
}
