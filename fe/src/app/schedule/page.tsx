"use client";

/**
 * S-02 순서표 — 터미널 담당자 · FE-03 · FE-04 · OP-04~06 · AI-03 · AI-09
 *
 * 추천 하역 · 전원 순서를 검토하고 승인한다. 승인 전에는 아무것도 바뀌지 않는다.
 *
 *   승인   추천안 그대로 확정 → 이때부터 부하를 옮긴다
 *   수정   표에서 컨테이너를 골라 「원래 시각에 연결」로 되돌린 뒤 제출
 *          (BE 가 안전 제약을 다시 검사해 통과하면 새 버전이 승인 상태로 생긴다)
 *   반려   사유를 적어야 한다
 *   재계산 접안 시각이 바뀌면 BE 가 새 버전을 만들고 SSE 로 알린다 — 바뀐 칸만 보라로 강조
 */

import { useMemo, useState } from "react";

import { LoadChart } from "@/components/charts/LoadChart";
import { Shell } from "@/components/Shell";
import { Badge, Button, Card, Legend, Notice, PageHeader, StatRow, Status } from "@/components/ui";
import { DEMO_DAY } from "@/lib/demo";
import { CARGO_LABEL, dayLabel, mw, nf, shortDateTime, slotTime, wonShort } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import type { Reason, ScheduleItem, ScheduleStatus, ScheduleSummary, ScheduleView } from "@/lib/types";

/** 순서표 상태 → 배지 색 · 이름 */
const STATUS_BADGE: Record<ScheduleStatus, { tone: "orange" | "green" | "red" | "gray"; label: string }> = {
  recommended: { tone: "orange", label: "승인 대기" },
  approved: { tone: "green", label: "승인" },
  rejected: { tone: "red", label: "반려" },
  superseded: { tone: "gray", label: "대체됨" },
};

/** 버전이 생긴 계기 → 머리 설명 */
const TRIGGER_LABEL: Record<string, string> = { daily: "전날 16:00 추천", recalc: "접안 변경 재계산", modify: "담당자 수정" };

/** 표 필터 — 옮김(기본) · 바뀐 칸(재계산) · 제외(민감 화물) · 전체 */
type Filter = "moved" | "changed" | "excluded" | "all";

/** 이 알림이 오면 목록 · 상세를 다시 불러온다 */
const REFRESH = ["demo_reset", "schedule_recalc", "schedule_decision"];

export default function SchedulePage() {
  // 버전 목록 → 보고 있는 버전(기본은 최신)
  const list = useApi<ScheduleSummary[]>(`/schedules?date=${DEMO_DAY}`, REFRESH);
  const [picked, setPicked] = useState<string | null>(null);
  const versions = list.data ?? [];
  const latestId = versions.length ? versions[versions.length - 1].schedule_id : null;
  // 고른 버전이 목록에 없으면(시연 초기화 등) 최신을 본다
  const viewId = picked && versions.some((v) => v.schedule_id === picked) ? picked : latestId;
  const sch = useApi<ScheduleView>(viewId ? `/schedules/${viewId}` : null, REFRESH);

  return (
    <Shell>
      {sch.data ? (
        <ScheduleScreen
          // 버전이 바뀌면 화면 상태(필터 · 선택 · 수정안)를 새로 시작한다
          key={sch.data.schedule_id}
          v={sch.data}
          versions={versions}
          onPick={setPicked}
          onDone={() => {
            setPicked(null);
            list.reload();
            sch.reload();
          }}
        />
      ) : (
        <>
          <PageHeader title="순서표" sub="전날 16:00 에 추천안이 만들어집니다" />
          <Status loading={list.loading || sch.loading} error={list.error ?? sch.error} status={list.status ?? sch.status} />
        </>
      )}
    </Shell>
  );
}

function ScheduleScreen({
  v,
  versions,
  onPick,
  onDone,
}: {
  v: ScheduleView;
  versions: ScheduleSummary[];
  onPick: (id: string) => void;
  onDone: () => void;
}) {
  const s = v.output.summary;
  const act = useAction();
  // 재계산 버전이면 바뀐 칸부터 보여 준다
  const [filter, setFilter] = useState<Filter>(v.changed_ids.length ? "changed" : "moved");
  const [limit, setLimit] = useState(12); // 1,000줄을 한 번에 그리지 않도록 나눠 보여 준다
  const [selId, setSelId] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [changes, setChanges] = useState<Record<string, ScheduleItem>>({}); // 수정안: 되돌릴 컨테이너
  const [rejecting, setRejecting] = useState(false);
  const [comment, setComment] = useState("");

  // 결정은 최신 버전이 「승인 대기」일 때만 (BE 도 같은 규칙으로 409 를 돌려준다)
  const decidable = v.is_latest && v.status === "recommended";
  const reasons = useMemo(() => Object.fromEntries(v.output.reasons.map((r) => [r.target_id, r])), [v]);

  // 표에 보일 줄 — 필터 적용 후 바뀐 칸 먼저, 그다음 도착 순
  const rows = useMemo(() => {
    const moved = (i: ScheduleItem) => i.delay_minutes > 0 || i.precool;
    const pick: Record<Filter, (i: ScheduleItem) => boolean> = {
      moved,
      changed: (i) => i.changed,
      excluded: (i) => i.sensitive,
      all: () => true,
    };
    return v.items
      .filter(pick[filter])
      .sort((a, b) => Number(b.changed) - Number(a.changed) || a.arrival_slot - b.arrival_slot);
  }, [v, filter]);

  const counts = {
    moved: v.items.filter((i) => i.delay_minutes > 0 || i.precool).length,
    changed: v.changed_ids.length,
    excluded: v.items.filter((i) => i.sensitive).length,
    all: v.items.length,
  };
  const precool = v.items.filter((i) => i.precool).length;
  const truckShifts = v.output.reasons.filter((r) => r.action === "charge_shift").length;
  // 고른 컨테이너가 없으면 표 첫 줄을 사유 칸에 보여 준다
  const sel = v.items.find((i) => i.reefer_id === selId) ?? rows[0] ?? null;

  /** 승인 · 수정 · 반려를 BE 로 보낸다. 성공하면 목록 · 상세를 다시 불러온다. */
  const decide = async (action: "approve" | "modify" | "reject") => {
    const body =
      action === "modify"
        ? {
            action,
            // 수정안 = 고른 컨테이너를 도착 즉시 연결(조정 취소)로 되돌리기
            changes: Object.values(changes).map((i) => ({ reefer_id: i.reefer_id, plug_slot: i.arrival_slot, precool: false })),
          }
        : action === "reject"
          ? { action, comment }
          : { action };
    const r = await act.run(`/schedules/${v.schedule_id}/decision`, "POST", body);
    if (r) {
      setEditing(false);
      setChanges({});
      setRejecting(false);
      onDone();
    }
  };

  const statusBadge = STATUS_BADGE[v.status];
  const expectedPeakSlot = v.output.expected_curve.indexOf(Math.max(...v.output.expected_curve));

  return (
    <>
      <PageHeader
        title="순서표"
        badge={
          <Badge tone={statusBadge.tone} dot>
            {statusBadge.label}
          </Badge>
        }
        sub={`${dayLabel(v.date)} · 추천안 v${v.version} · ${TRIGGER_LABEL[v.trigger] ?? v.trigger} ${shortDateTime(v.created_at)} · ${
          v.output.method === "milp" ? "최적화(CP-SAT)" : "규칙 기반"
        }`}
        actions={
          decidable && !editing ? (
            <>
              <Button onClick={() => setRejecting(true)} disabled={act.busy}>
                반려
              </Button>
              <Button onClick={() => setEditing(true)} disabled={act.busy}>
                수정
              </Button>
              <Button kind="primary" onClick={() => decide("approve")} disabled={act.busy}>
                {act.busy ? "처리 중…" : "승인"}
              </Button>
            </>
          ) : editing ? (
            <>
              <Button
                onClick={() => {
                  setEditing(false);
                  setChanges({});
                }}
              >
                수정 취소
              </Button>
              <Button kind="primary" disabled={!Object.keys(changes).length || act.busy} onClick={() => decide("modify")}>
                수정안 제출 ({Object.keys(changes).length})
              </Button>
            </>
          ) : null
        }
      />

      <VersionBar v={v} versions={versions} onPick={onPick} />
      {act.error && <Notice tone="red">{act.error}</Notice>}
      {v.decision && (
        <Notice tone={v.decision.action === "reject" ? "orange" : "green"}>
          {v.decision.action === "reject" ? "반려" : v.decision.action === "modify" ? "수정 승인" : "승인"} ·{" "}
          {shortDateTime(v.decision.at)} · {v.decision.actor}
          {v.decision.comment && ` — 「${v.decision.comment}」`}
        </Notice>
      )}
      {editing && (
        <Notice tone="purple">
          수정 중 — 표에서 컨테이너를 고른 뒤 오른쪽 「원래 시각에 연결」을 누르세요. 제출하면 서버가 대기 상한 · 온도 · 민감 화물 조건을 다시
          검사합니다.
        </Notice>
      )}

      <StatRow
        items={[
          {
            label: "최대 전력",
            value: (
              <span>
                {mw(s.baseline_peak_kw)} <span className="text-purple">→</span> {mw(s.expected_peak_kw)}
              </span>
            ),
            unit: "MW",
            tone: "purple",
            note: <span className="text-green-ink">−{mw(s.baseline_peak_kw - s.expected_peak_kw)} MW</span>,
          },
          {
            label: "시간 옮긴 컨테이너",
            value: nf.format(counts.moved),
            unit: "개",
            note: `전체 ${nf.format(counts.all)}개 중 · 미리 식힘 ${precool}개`,
          },
          { label: "제외한 컨테이너", value: nf.format(counts.excluded), unit: "개", note: "민감 화물 — 도착 즉시 연결" },
          {
            label: "예상 전기요금 절감",
            value: wonShort(s.baseline_cost_won - s.expected_cost_won).replace(/원$/, ""),
            unit: "원",
            tone: "green",
            note: `하루 · 가정 단가 · 트랙터 충전 이동 ${truckShifts}건 포함`,
          },
        ]}
      />

      <Card
        title="조정 전후 전력 곡선"
        sub="15분 단위"
        right={
          <div className="hidden flex-wrap gap-3 md:flex">
            <Legend kind="dash" color="#A3A6B8">
              조정 전
            </Legend>
            <Legend kind="line" color="#9945FF">
              조정 후
            </Legend>
            <Legend kind="dash" color="#E03131">
              이번 달 최대
            </Legend>
          </div>
        }
      >
        <LoadChart
          series={[
            { label: "조정 전", values: v.baseline_curve, kind: "dashed" },
            { label: "조정 후", values: v.output.expected_curve, kind: "solid" },
          ]}
          peakHours={v.tariff.peak_hours}
          monthlyPeakKw={v.monthly_peak_kw}
          mark={{ slot: expectedPeakSlot, kw: s.expected_peak_kw, label: `${mw(s.expected_peak_kw)} MW · ${slotTime(expectedPeakSlot)}` }}
          height={270}
        />
        {v.fixed_until !== null && (
          <p className="mt-2 text-[12px] text-faint">
            {slotTime(v.fixed_until + 1)} 이전 구간은 이미 실행 중이라 고정하고 나머지만 다시 계산했습니다
          </p>
        )}
      </Card>

      <div className="grid gap-5 xl:grid-cols-[1fr_380px]">
        <Card
          title="컨테이너별 조정"
          sub={`${nf.format(rows.length)}개`}
          right={
            <div className="flex flex-wrap gap-1">
              {(
                [
                  ["moved", "옮김"],
                  ["changed", "바뀐 칸"],
                  ["excluded", "제외"],
                  ["all", "전체"],
                ] as [Filter, string][]
              )
                // 「바뀐 칸」은 재계산 버전에서만 보인다
                .filter(([k]) => k !== "changed" || counts.changed > 0)
                .map(([k, label]) => (
                  <button
                    key={k}
                    onClick={() => {
                      setFilter(k);
                      setLimit(12);
                    }}
                    className={`h-7 rounded-full px-3 text-[12px] font-semibold ${
                      filter === k ? (k === "changed" ? "bg-purple text-white" : "bg-ink text-white") : "bg-line-2 text-muted"
                    }`}
                  >
                    {label} <span className="num opacity-70">{counts[k]}</span>
                  </button>
                ))}
            </div>
          }
        >
          <ItemTable rows={rows.slice(0, limit)} selId={sel?.reefer_id ?? null} onSelect={setSelId} pending={changes} />
          {rows.length > limit && (
            <button
              onClick={() => setLimit((l) => l + 60)}
              className="mt-3 w-full rounded-[10px] bg-canvas py-2.5 text-[13px] font-semibold text-muted hover:text-ink"
            >
              {nf.format(rows.length - limit)}개 더 보기
            </button>
          )}
        </Card>

        <ReasonPanel
          item={sel}
          reason={sel ? reasons[sel.reefer_id] : undefined}
          editing={editing}
          pending={sel ? !!changes[sel.reefer_id] : false}
          onToggle={() => {
            if (!sel) return;
            // 같은 컨테이너를 다시 누르면 수정안에서 뺀다
            setChanges((c) => {
              const n = { ...c };
              if (n[sel.reefer_id]) delete n[sel.reefer_id];
              else n[sel.reefer_id] = sel;
              return n;
            });
          }}
        />
      </div>

      {/* 반려 사유 입력 창 — 브라우저 기본 대화상자 대신 화면 안에서 받는다 */}
      {rejecting && (
        <div className="fixed inset-0 z-40 grid place-items-center bg-ink/40 p-4" onClick={() => setRejecting(false)}>
          <div className="fade-up w-full max-w-[440px] rounded-[16px] bg-white p-6" onClick={(e) => e.stopPropagation()}>
            <h3 className="text-[17px] font-bold">추천안 v{v.version} 반려</h3>
            <p className="mt-1 text-[13px] leading-relaxed text-muted">
              반려 사유는 감사 기록에 남습니다. 반려하면 내일은 도착 즉시 연결로 운영합니다.
            </p>
            <textarea
              value={comment}
              onChange={(e) => setComment(e.target.value)}
              placeholder="예: 크레인 점검으로 B2 선석 하역 순서 변경"
              className="mt-4 h-24 w-full resize-none rounded-[10px] border border-line p-3 text-[14px] outline-none focus:border-purple"
            />
            <div className="mt-4 flex justify-end gap-2">
              <Button onClick={() => setRejecting(false)}>취소</Button>
              <Button kind="danger" disabled={!comment.trim() || act.busy} onClick={() => decide("reject")}>
                반려
              </Button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}

/** 버전 줄 — 재계산으로 새 버전이 생기면 이전 버전과 오갈 수 있다. */
function VersionBar({ v, versions, onPick }: { v: ScheduleView; versions: ScheduleSummary[]; onPick: (id: string) => void }) {
  if (versions.length < 2 && v.trigger !== "recalc") return null;
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-[14px] border border-line bg-white px-5 py-3">
      {v.trigger === "recalc" && v.changed_ids.length > 0 && (
        <span className="mr-2 text-[13px] font-semibold text-purple-ink">
          접안 변경으로 다시 계산 — 컨테이너 {nf.format(v.changed_ids.length)}개 시각이 바뀌었습니다
        </span>
      )}
      <div className="ml-auto flex flex-wrap gap-1.5">
        {versions.map((x) => (
          <button
            key={x.schedule_id}
            onClick={() => onPick(x.schedule_id)}
            className={`flex h-8 items-center gap-1.5 rounded-[8px] border px-3 text-[12.5px] font-semibold ${
              x.schedule_id === v.schedule_id ? "border-purple bg-purple-soft text-purple-ink" : "border-line text-muted hover:text-ink"
            }`}
          >
            v{x.version}
            <span className="font-normal opacity-80">{STATUS_BADGE[x.status].label}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

/** 컨테이너 표 — 바뀐 칸은 보라로 잠깐 빛나고, 고른 줄은 연보라로 남는다. */
function ItemTable({
  rows,
  selId,
  onSelect,
  pending,
}: {
  rows: ScheduleItem[];
  selId: string | null;
  onSelect: (id: string) => void;
  pending: Record<string, ScheduleItem>;
}) {
  return (
    <div className="thin-scroll -mx-2 overflow-x-auto">
      <table className="w-full min-w-[620px] border-collapse text-[13px]">
        <thead>
          <tr className="border-b-2 border-line text-left text-[11.5px] text-faint">
            <th className="px-3 py-2 font-semibold">컨테이너</th>
            <th className="px-3 py-2 font-semibold">선박</th>
            <th className="px-3 py-2 font-semibold">화물</th>
            <th className="px-3 py-2 text-right font-semibold">원래</th>
            <th className="px-3 py-2 text-right font-semibold">조정</th>
            <th className="px-3 py-2 font-semibold">온도 여유</th>
            <th className="px-3 py-2 font-semibold">상태</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((i) => {
            const moved = i.delay_minutes > 0 || i.precool;
            const isSel = i.reefer_id === selId;
            return (
              <tr
                key={i.reefer_id}
                onClick={() => onSelect(i.reefer_id)}
                className={`cursor-pointer border-b border-line-2 ${isSel ? "bg-purple-soft" : i.changed ? "changed-flash" : "hover:bg-canvas"}`}
              >
                <td className="px-3 py-2.5 font-bold text-ink">{i.reefer_id}</td>
                <td className="px-3 py-2.5 text-ink-2">{i.vessel_id}</td>
                <td className="px-3 py-2.5 text-ink-2">
                  {CARGO_LABEL[i.cargo_class]}
                  {i.sensitive && <span className="ml-1 text-[11px] text-orange">민감</span>}
                </td>
                <td className="num px-3 py-2.5 text-right text-ink-2">{slotTime(i.arrival_slot)}</td>
                <td
                  className={`num px-3 py-2.5 text-right font-bold ${
                    pending[i.reefer_id] ? "text-orange line-through" : moved ? "text-purple-ink" : "text-faint"
                  }`}
                >
                  {i.precool ? `${slotTime(i.plug_slot)} 예냉` : slotTime(i.plug_slot)}
                </td>
                <td className="px-3 py-2.5">
                  {/* 온도 여유 막대 — 허용 범위 3°C 를 가득으로 본다 */}
                  <span className="flex items-center gap-2">
                    <span className="h-1.5 w-12 rounded-full bg-line-2">
                      <span
                        className={`block h-full rounded-full ${
                          i.tolerance_c >= 1.5 ? "bg-green" : i.tolerance_c >= 1 ? "bg-[#7EE8B5]" : "bg-orange"
                        }`}
                        style={{ width: `${Math.min(1, i.tolerance_c / 3) * 100}%` }}
                      />
                    </span>
                    <span className="num text-[12px] text-muted">±{i.tolerance_c.toFixed(1)}°C</span>
                  </span>
                </td>
                <td className="px-3 py-2.5">
                  {pending[i.reefer_id] ? (
                    <Badge tone="orange">되돌림</Badge>
                  ) : i.sensitive ? (
                    <Badge>제외</Badge>
                  ) : moved ? (
                    <Badge tone="purple">{i.precool ? "예냉" : "이동"}</Badge>
                  ) : (
                    <span className="text-[12px] text-faint">그대로</span>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {rows.length === 0 && <p className="py-10 text-center text-[13px] text-faint">해당하는 컨테이너가 없습니다</p>}
    </div>
  );
}

/** 오른쪽 조정 사유 — 고른 컨테이너를 왜 이렇게 옮겼는지(AI-09). */
function ReasonPanel({
  item,
  reason,
  editing,
  pending,
  onToggle,
}: {
  item: ScheduleItem | null;
  reason?: Reason;
  editing: boolean;
  pending: boolean;
  onToggle: () => void;
}) {
  if (!item) return <Card title="조정 사유">표에서 컨테이너를 고르세요</Card>;
  const moved = item.delay_minutes > 0 || item.precool;
  const headline = item.precool
    ? `${slotTime(item.plug_slot)} 미리 식힘 → 피크 때 잠시 끔`
    : item.delay_minutes > 0
      ? `${slotTime(item.arrival_slot)} → ${slotTime(item.plug_slot)}, ${item.delay_minutes}분 미룸`
      : `${slotTime(item.arrival_slot)} 도착 즉시 연결`;

  return (
    <Card title="조정 사유" sub={item.reefer_id}>
      <div className="text-[17px] font-bold tracking-[-0.02em] text-ink">{headline}</div>
      <dl className="mt-4 grid grid-cols-[84px_1fr] gap-x-3 gap-y-2 text-[13px]">
        <dt className="text-muted">선박 · 블록</dt>
        <dd className="text-ink">
          {item.vessel_id} · {item.block}
        </dd>
        <dt className="text-muted">화물</dt>
        <dd className="text-ink">
          {CARGO_LABEL[item.cargo_class]} · 설정 {item.set_temp_c}°C · 허용 ±{item.tolerance_c}°C
        </dd>
        {reason && (
          <>
            <dt className="text-muted">근거</dt>
            <dd className="leading-relaxed text-ink">{reason.constraint}</dd>
            <dt className="text-muted">효과</dt>
            <dd className="num text-ink">
              피크 시간 {reason.shifted_kw.toFixed(1)} kW 이동 · {wonShort(reason.saved_won)} 절감
            </dd>
          </>
        )}
        {!moved && (
          <>
            <dt className="text-muted">근거</dt>
            <dd className="leading-relaxed text-ink">
              {item.sensitive ? "민감 화물이라 조정 대상에서 뺐습니다" : "옮겨도 피크가 줄지 않아 그대로 둡니다"}
            </dd>
          </>
        )}
      </dl>

      {/* 안전 조건 — AI 가 선택지를 만들 때 이미 걸러 낸 조건이라 항상 통과 표시 */}
      <div className="mt-5 border-t border-line pt-4">
        <div className="text-[12px] font-semibold text-faint">지켜야 할 조건 — 추천안 생성 단계에서 검사</div>
        <ul className="mt-2 grid gap-1.5 text-[13px] text-ink-2">
          {["온도 허용 범위 유지 (대기 중 온도 상승 계산)", "대기 상한 120분 이내", "민감 화물은 도착 즉시 연결"].map((c) => (
            <li key={c} className="flex items-center gap-2">
              <span className="grid h-[18px] w-[18px] place-items-center rounded-full bg-green-soft text-[10px] font-black text-green-ink">✓</span>
              {c}
            </li>
          ))}
        </ul>
      </div>

      {editing && moved && (
        <Button kind={pending ? "secondary" : "primary"} className="mt-5 w-full" onClick={onToggle}>
          {pending ? "되돌림 취소" : "원래 시각에 연결 (조정 취소)"}
        </Button>
      )}
    </Card>
  );
}
