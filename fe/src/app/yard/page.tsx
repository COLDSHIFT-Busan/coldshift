"use client";

/**
 * S-03 야드 상태 — 터미널 담당자 · FE-05 · OP-06
 *
 * 승인된 순서표대로 움직였을 때 시각별 야드 모습을 보여 준다(계획 재생).
 * 실측 센서 · 온도 경보는 아직 연동 전이라 화면에 만들어 넣지 않는다.
 *
 *   블록 칸 하나 = R1~R4 열 × 01~20 번 블록. 그 시각 블록 안 컨테이너 상태를 센다.
 *     연결     전원에 꽂혀 냉각 중
 *     대기     도착했지만 순서표에 따라 연결을 미루는 중
 *     예냉 끔  미리 식혀 두고 최대부하 시간에 잠시 끈 상태
 *   전력       그 시각의 계획 곡선 값 (조정 전 대비)
 */

import { useMemo, useState } from "react";

import { Shell } from "@/components/Shell";
import { Badge, Card, Legend, PageHeader, StatRow, Status } from "@/components/ui";
import { DEMO_DAY } from "@/lib/demo";
import { CARGO_LABEL, dayLabel, mw, nf, slotTime } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { ScheduleItem, ScheduleSummary, ScheduleView } from "@/lib/types";

/** 이 알림이 오면 순서표를 다시 불러온다 */
const REFRESH = ["demo_reset", "schedule_recalc", "schedule_decision"];
/** 야드 블록 배치 — BE 시뮬레이터(R1~R4 × 01~20)와 같은 규칙 */
const ROWS = ["R1", "R2", "R3", "R4"];
const COLS = Array.from({ length: 20 }, (_, i) => String(i + 1).padStart(2, "0"));

/** 컨테이너 한 개의 그 시각 상태 */
type State = "none" | "waiting" | "plugged" | "off";

const STATE_LABEL: Record<State, string> = { none: "도착 전", waiting: "대기", plugged: "연결", off: "예냉 끔" };
const STATE_TONE: Record<State, "gray" | "orange" | "purple" | "green"> = {
  none: "gray",
  waiting: "orange",
  plugged: "purple",
  off: "green",
};

/** 순서표 항목 + 시각(slot) + 최대부하 시간 → 상태 */
function stateAt(i: ScheduleItem, slot: number, peak: [number, number]): State {
  if (slot < i.arrival_slot) return "none"; // 아직 도착 전
  if (slot < i.plug_slot) return "waiting"; // 도착 · 연결 대기
  const inPeak = slot >= peak[0] * 4 && slot < peak[1] * 4;
  return i.precool && inPeak ? "off" : "plugged"; // 예냉한 컨테이너는 최대부하 시간에만 끈다
}

export default function YardPage() {
  const list = useApi<ScheduleSummary[]>(`/schedules?date=${DEMO_DAY}`, REFRESH);
  // 승인된 최신 버전을 쓰고, 없으면(승인 전) 최신 추천안을 미리 본다
  const versions = list.data ?? [];
  const approved = [...versions].reverse().find((v) => v.status === "approved");
  const target = approved ?? versions[versions.length - 1];
  const sch = useApi<ScheduleView>(target ? `/schedules/${target.schedule_id}` : null, REFRESH);

  return (
    <Shell>
      {sch.data ? (
        <YardScreen v={sch.data} approved={!!approved} />
      ) : (
        <>
          <PageHeader title="야드 상태" />
          <Status loading={list.loading || sch.loading} error={list.error ?? sch.error} status={list.status ?? sch.status} />
        </>
      )}
    </Shell>
  );
}

function YardScreen({ v, approved }: { v: ScheduleView; approved: boolean }) {
  const peak = v.tariff.peak_hours;
  const [slot, setSlot] = useState(peak[0] * 4 + 2); // 처음엔 최대부하 시간 초입(18:30)을 보여 준다
  const [pick, setPick] = useState<string | null>(null); // 고른 블록

  // 블록별 컨테이너 묶음 — 순서표가 바뀔 때만 다시 만든다
  const byBlock = useMemo(() => {
    const m: Record<string, ScheduleItem[]> = {};
    for (const i of v.items) (m[i.block] ??= []).push(i);
    return m;
  }, [v]);

  // 이 시각 전체 상태 수
  const tally: Record<State, number> = { none: 0, waiting: 0, plugged: 0, off: 0 };
  for (const i of v.items) tally[stateAt(i, slot, peak)] += 1;

  const planKw = v.output.expected_curve[slot];
  const baseKw = v.baseline_curve[slot];
  const inPeak = slot >= peak[0] * 4 && slot < peak[1] * 4;

  return (
    <>
      <PageHeader
        title="야드 상태"
        badge={approved ? <Badge tone="green">승인안 재생</Badge> : <Badge tone="orange">승인 전 · 추천안 미리보기</Badge>}
        sub={`${dayLabel(v.date)} · 추천안 v${v.version} · 계획 기준 (실측 센서 연동 전)`}
      />

      <StatRow
        items={[
          { label: "연결 중", value: nf.format(tally.plugged), unit: "개", tone: "purple", note: `${slotTime(slot)} 기준` },
          { label: "연결 대기", value: nf.format(tally.waiting), unit: "개", note: "순서표에 따라 미룸" },
          { label: "예냉 후 잠시 끔", value: nf.format(tally.off), unit: "개", tone: "green", note: "최대부하 시간에만" },
          {
            label: "계획 전력",
            value: mw(planKw),
            unit: "MW",
            note: <span className={planKw < baseKw ? "text-green-ink" : ""}>조정 전 {mw(baseKw)} MW · 계획 곡선</span>,
          },
        ]}
      />

      {/* 시각 슬라이더 — 15분 단위 96칸 */}
      <Card
        title="시각"
        right={
          <span className="flex items-center gap-2">
            {inPeak && <Badge tone="orange">최대부하 시간</Badge>}
            <span className="num text-[20px] font-bold text-ink">{slotTime(slot)}</span>
          </span>
        }
      >
        <input
          type="range"
          min={0}
          max={95}
          value={slot}
          onChange={(e) => setSlot(Number(e.target.value))}
          className="w-full accent-[#9945FF]"
          aria-label="시각"
        />
        <div className="num mt-1 flex justify-between text-[10.5px] text-faint">
          {["00:00", "06:00", "12:00", "18:00", "24:00"].map((t) => (
            <span key={t}>{t}</span>
          ))}
        </div>
      </Card>

      <div className="grid gap-5 xl:grid-cols-[1fr_340px]">
        <Card
          title="블록 배치"
          sub="R1~R4 · 01~20"
          right={
            <div className="hidden flex-wrap gap-3 md:flex">
              <Legend kind="box" color="#9945FF">
                연결
              </Legend>
              <Legend kind="box" color="#E8590C">
                대기
              </Legend>
              <Legend kind="box" color="#14F195">
                예냉 끔
              </Legend>
            </div>
          }
        >
          <div className="thin-scroll overflow-x-auto">
            <div className="grid min-w-[720px] gap-1.5" style={{ gridTemplateColumns: `36px repeat(${COLS.length}, minmax(0,1fr))` }}>
              <span />
              {COLS.map((c) => (
                <span key={c} className="num text-center text-[10.5px] text-faint">
                  {c}
                </span>
              ))}
              {ROWS.map((r) => (
                <YardRow key={r} r={r} byBlock={byBlock} slot={slot} peak={peak} pick={pick} onPick={setPick} />
              ))}
            </div>
          </div>
          <p className="mt-3 text-[12px] text-faint">칸 색은 그 블록에서 가장 많은 상태 · 숫자는 들어와 있는 컨테이너 수</p>
        </Card>

        <BlockPanel block={pick} items={pick ? (byBlock[pick] ?? []) : []} slot={slot} peak={peak} />
      </div>
    </>
  );
}

/** 블록 한 줄(R1 등) — 칸마다 그 시각 주된 상태 색 */
function YardRow({
  r,
  byBlock,
  slot,
  peak,
  pick,
  onPick,
}: {
  r: string;
  byBlock: Record<string, ScheduleItem[]>;
  slot: number;
  peak: [number, number];
  pick: string | null;
  onPick: (b: string) => void;
}) {
  return (
    <>
      <span className="self-center text-[12px] font-bold text-ink-2">{r}</span>
      {COLS.map((c) => {
        const b = `${r}-${c}`;
        const cnt = { waiting: 0, plugged: 0, off: 0 };
        for (const i of byBlock[b] ?? []) {
          const s = stateAt(i, slot, peak);
          if (s !== "none") cnt[s] += 1;
        }
        const total = cnt.waiting + cnt.plugged + cnt.off;
        // 주된 상태 = 가장 많은 상태 (동률이면 대기 → 예냉 끔 → 연결 순으로 눈에 띄게)
        const main =
          total === 0
            ? null
            : cnt.waiting >= cnt.plugged && cnt.waiting >= cnt.off
              ? "waiting"
              : cnt.off >= cnt.plugged
                ? "off"
                : "plugged";
        const cls =
          main === "waiting"
            ? "bg-[#FFE8D9] text-orange"
            : main === "off"
              ? "bg-green-soft text-green-ink"
              : main === "plugged"
                ? "bg-purple-soft text-purple-ink"
                : "bg-canvas text-faint";
        return (
          <button
            key={b}
            onClick={() => onPick(b)}
            title={`${b} · 연결 ${cnt.plugged} · 대기 ${cnt.waiting} · 예냉 끔 ${cnt.off}`}
            className={`num h-10 rounded-[6px] text-[12px] font-bold ${cls} ${pick === b ? "ring-2 ring-ink" : ""}`}
          >
            {total || ""}
          </button>
        );
      })}
    </>
  );
}

/** 고른 블록의 컨테이너 목록 — 도착 순 */
function BlockPanel({ block, items, slot, peak }: { block: string | null; items: ScheduleItem[]; slot: number; peak: [number, number] }) {
  if (!block) {
    return (
      <Card title="블록 상세">
        <p className="py-6 text-center text-[13px] text-muted">왼쪽에서 블록을 고르세요</p>
      </Card>
    );
  }
  return (
    <Card title="블록 상세" sub={`${block} · ${items.length}개`}>
      <ul className="thin-scroll -mx-2 grid max-h-[420px] content-start overflow-auto">
        {items
          .slice()
          .sort((a, b) => a.arrival_slot - b.arrival_slot)
          .map((i) => {
            const s = stateAt(i, slot, peak);
            return (
              <li key={i.reefer_id} className="flex items-center justify-between gap-2 border-b border-line-2 px-2 py-2 text-[12.5px]">
                <span className="min-w-0">
                  <b className="text-ink">{i.reefer_id}</b>
                  <span className="ml-1.5 text-faint">
                    {CARGO_LABEL[i.cargo_class]} · 도착 {slotTime(i.arrival_slot)}
                    {i.plug_slot !== i.arrival_slot && ` → 연결 ${slotTime(i.plug_slot)}`}
                  </span>
                </span>
                <Badge tone={STATE_TONE[s]}>{STATE_LABEL[s]}</Badge>
              </li>
            );
          })}
      </ul>
    </Card>
  );
}
