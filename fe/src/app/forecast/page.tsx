"use client";

/**
 * S-01 내일 예측 — 터미널 담당자 · FE-02 · OP-01~03 · AI-01
 *
 * 전날 16:00, 내일 피크 위험과 배별 도착 예측 근거를 본다.
 *   타임라인 탭  선박 도착 예측(오차 구간 · 근거) + 15분 전력 곡선
 *   지도 탭      같은 배를 위치로 본다(가상 항적 재생)
 */

import Link from "next/link";
import { useState } from "react";

import { EtaTimeline } from "@/components/charts/EtaTimeline";
import { LoadChart } from "@/components/charts/LoadChart";
import { Shell } from "@/components/Shell";
import { VesselMap } from "@/components/VesselMap";
import { Badge, Card, Legend, LinkButton, PageHeader, StatRow, Status } from "@/components/ui";
import { DEMO_DAY } from "@/lib/demo";
import { dayLabel, hhmm, hourOfDay, mw, nf, shortDateTime, slotTime } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { ForecastView, PositionsView } from "@/lib/types";

export default function ForecastPage() {
  const [tab, setTab] = useState<"timeline" | "map">("timeline");
  const fc = useApi<ForecastView>(`/forecasts/${DEMO_DAY}`, ["demo_reset", "schedule_recalc", "schedule_decision"]);

  return (
    <Shell>
      <PageHeader
        title={tab === "timeline" ? "내일 예측" : "선박 위치"}
        sub={
          fc.data
            ? `${dayLabel(fc.data.date)} 예측 · ${shortDateTime(fc.data.created_at)} 생성 · 가상 터미널`
            : "전날 16:00 에 내일 하루를 예측합니다"
        }
        actions={
          <>
            <div className="flex h-10 rounded-[10px] border border-line bg-white p-1">
              {(["timeline", "map"] as const).map((k) => (
                <button
                  key={k}
                  onClick={() => setTab(k)}
                  className={`rounded-[7px] px-3 text-[13px] font-semibold ${tab === k ? "bg-ink text-white" : "text-muted"}`}
                >
                  {k === "timeline" ? "타임라인" : "지도"}
                </button>
              ))}
            </div>
            <LinkButton href="/schedule" kind="primary">
              순서표 보기
            </LinkButton>
          </>
        }
      />
      <Status loading={fc.loading && !fc.data} error={fc.error} status={fc.status} />
      {fc.data && (tab === "timeline" ? <Timeline f={fc.data} /> : <MapTab f={fc.data} />)}
    </Shell>
  );
}

function PeakBanner({ f }: { f: ForecastView }) {
  const p = f.forecast;
  if (!p.peak_risk) {
    return (
      <div className="flex items-center gap-3 rounded-[14px] border border-line bg-white px-5 py-4">
        <Badge tone="green" dot>
          피크 위험 없음
        </Badge>
        <span className="text-[13.5px] text-ink-2">
          내일 예상 최대 {mw(p.peak_kw)} MW — 이번 달 최대 {mw(f.monthly_peak_kw)} MW 이하
        </span>
      </div>
    );
  }
  // 이번 달 최대를 넘는 구간(첫 칸 ~ 마지막 칸)
  const over = p.load_curve.map((v, i) => (v > f.monthly_peak_kw ? i : -1)).filter((i) => i >= 0);
  const from = over[0] ?? p.peak_slot;
  const to = (over[over.length - 1] ?? p.peak_slot) + 1;
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-3 rounded-[14px] border border-[#FFD9C2] bg-orange-soft px-5 py-4">
      <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-orange text-[15px] font-black text-white">!</span>
      <div className="min-w-0 flex-1">
        <div className="num text-[15px] font-bold text-ink">
          내일 {slotTime(from)}~{slotTime(to)} 피크 위험
        </div>
        <p className="num mt-0.5 text-[13px] text-ink-2">
          조정하지 않으면 최대 {mw(p.peak_kw)} MW — 이번 달 최대 {mw(f.monthly_peak_kw)} MW 를 넘어 기본요금이 12개월 동안 오릅니다
        </p>
      </div>
      <LinkButton href="/schedule" kind="danger">
        추천 순서표 확인
      </LinkButton>
    </div>
  );
}

function Timeline({ f }: { f: ForecastView }) {
  const p = f.forecast;
  const reefers = f.vessels.reduce((s, v) => s + v.reefer_count, 0);
  // 최대부하 시작 2시간 전 ~ 끝 사이에 도착하는 배 — 꽂는 시각이 피크와 겹친다
  const nearPeak = f.vessels.filter((v) => {
    const e = p.vessel_eta.find((x) => x.vessel_id === v.vessel_id)!;
    const h = hourOfDay(e.eta, f.date);
    return h >= f.peak_hours[0] - 2 && h < f.peak_hours[1];
  });
  const overPct = ((p.peak_kw - f.monthly_peak_kw) / f.monthly_peak_kw) * 100;

  return (
    <>
      <PeakBanner f={f} />
      <StatRow
        items={[
          { label: "입항 예정", value: f.vessels.length, unit: "척", note: `선석 ${new Set(f.vessels.map((v) => v.berth)).size}곳` },
          { label: "내일 냉동 컨테이너", value: nf.format(reefers), unit: "개", note: `피크 무렵 도착 ${nearPeak.length}척` },
          {
            label: "예상 최대 전력",
            value: mw(p.peak_kw),
            unit: "MW",
            tone: p.peak_risk ? "orange" : "ink",
            note: `${slotTime(p.peak_slot)} · 조정 없을 때`,
          },
          {
            label: "이번 달 최대 대비",
            value: `${overPct >= 0 ? "+" : ""}${overPct.toFixed(1)}`,
            unit: "%",
            tone: overPct > 0 ? "red" : "green",
            note: overPct > 0 ? "기본요금 상승 구간" : "기준 이하",
          },
        ]}
      />
      <Card
        title="선박 도착 예측"
        sub="스케줄 대비 예측 · 막대는 오차 구간 · 줄을 누르면 근거"
        right={
          <div className="hidden flex-wrap gap-3 md:flex">
            <Legend kind="box" color="#E4D2FF">
              오차 구간
            </Legend>
            <Legend kind="dash" color="#A3A6B8">
              스케줄
            </Legend>
          </div>
        }
      >
        <EtaTimeline date={f.date} vessels={f.vessels} etas={p.vessel_eta} peakHours={f.peak_hours} />
      </Card>
      <Card
        title="내일 전력 곡선"
        sub="15분 단위 · 조정하지 않을 때"
        right={
          <div className="hidden flex-wrap gap-3 md:flex">
            <Legend kind="line" color="#9945FF">
              예측 전력
            </Legend>
            <Legend kind="box" color="#FFF1E8">
              최대부하 시간
            </Legend>
            <Legend kind="dash" color="#E03131">
              이번 달 최대
            </Legend>
          </div>
        }
      >
        <LoadChart
          series={[{ label: "예측 전력", values: p.load_curve, kind: "solid" }]}
          peakHours={f.peak_hours}
          monthlyPeakKw={f.monthly_peak_kw}
          mark={{ slot: p.peak_slot, kw: p.peak_kw, label: `${mw(p.peak_kw)} MW · ${slotTime(p.peak_slot)}` }}
          height={280}
        />
      </Card>
      <Assumptions items={f.assumptions} model={p.model_version} />
    </>
  );
}

function MapTab({ f }: { f: ForecastView }) {
  const pos = useApi<PositionsView>(`/vessels/positions?date=${f.date}`, ["demo_reset", "schedule_recalc"]);
  const [sel, setSel] = useState<string | null>(null);
  if (!pos.data) return <Status loading={pos.loading} error={pos.error} status={pos.status} />;
  const list = [...pos.data.vessels].sort((a, b) => a.eta.localeCompare(b.eta));
  const issued = new Date(pos.data.issued_at).getTime();

  return (
    <div className="grid gap-5 xl:grid-cols-[1fr_320px]">
      <div className="h-[560px]">
        <VesselMap data={pos.data} selected={sel} onSelect={setSel} />
      </div>
      <Card title="배 목록" sub="속도 · 남은 거리 · 예측" pad={false} className="pb-2">
        <ul className="thin-scroll max-h-[500px] overflow-y-auto px-3">
          {list.map((v) => {
            const diff = Math.round((new Date(v.eta).getTime() - new Date(v.schedule_eta).getTime()) / 60_000);
            const arrived = new Date(v.eta).getTime() <= issued;
            return (
              <li key={v.vessel_id}>
                <button
                  onClick={() => setSel(v.vessel_id)}
                  className={`w-full rounded-[10px] px-3 py-3 text-left transition-colors ${
                    sel === v.vessel_id ? "bg-purple-soft" : "hover:bg-canvas"
                  }`}
                >
                  <div className="flex items-baseline gap-2">
                    <span className="text-[13.5px] font-bold text-ink">{v.vessel_id}</span>
                    <span className="truncate text-[11.5px] text-faint">
                      {v.name} · {v.berth} · 리퍼 {v.reefer_count}
                    </span>
                    <span className={`num ml-auto text-[14px] font-bold ${arrived ? "text-green-ink" : "text-orange"}`}>
                      {hhmm(v.eta)}
                    </span>
                  </div>
                  <div className="num mt-1 flex justify-between text-[11.5px] text-muted">
                    <span>
                      {v.speed_kn.toFixed(1)} kn · {Math.round(v.remaining_nm)} nm
                    </span>
                    <span>
                      스케줄 {hhmm(v.schedule_eta)} · {diff === 0 ? "정시" : `${diff > 0 ? "+" : ""}${diff}분`}
                    </span>
                  </div>
                </button>
              </li>
            );
          })}
        </ul>
        <p className="px-6 pt-2 text-[11px] text-faint">{pos.data.source}</p>
      </Card>
    </div>
  );
}

function Assumptions({ items, model }: { items: string[]; model: string }) {
  return (
    <details className="group rounded-[14px] border border-line bg-white px-5 py-4 md:px-6">
      <summary className="flex cursor-pointer list-none items-center gap-2 text-[13.5px] font-bold text-ink">
        이 예측에 쓴 가정값
        <span className="text-[12px] font-normal text-faint">모델 {model}</span>
        <span className="ml-auto text-faint transition-transform group-open:rotate-180">⌄</span>
      </summary>
      <ul className="mt-3 grid gap-1.5 text-[12.5px] text-muted md:grid-cols-2">
        {items.map((a) => (
          <li key={a} className="flex gap-2">
            <span className="text-faint">·</span>
            {a}
          </li>
        ))}
      </ul>
      <p className="mt-3 text-[12px] text-faint">
        숫자는 시연용 가상값입니다. 실제 계약 · 계량 자료를 받으면{" "}
        <Link href="/admin" className="underline">
          관리자
        </Link>{" "}
        설정에서 바꿉니다.
      </p>
    </details>
  );
}
