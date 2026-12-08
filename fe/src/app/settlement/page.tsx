"use client";

/**
 * S-05 월 정산 — 운영사 · 투자자 · FE-06 · SV-01~06 · OP-10 · BE-06~07
 *
 * 기준선(조정 안 했을 때 추정) 대비 실측으로 절감액을 계산하고, 배분 순서를 보여 준다.
 *
 *   절감액 = 최대부하 사용 절감 − 옮긴 사용량의 다른 시간대 요금 + 기본요금 절감 + DR 보상금(미반영)
 *   배분   = 절감액 → 운영비 → 터미널 몫 → 투자자 배분 (토큰 1개당 = 투자자 배분 ÷ 발행량)
 *
 * 확정하면 원본 파일 바이트가 고정되고 SHA-256 지문이 남는다. 누구나 S-07 에서 대조할 수 있다.
 */

import Link from "next/link";
import { useState } from "react";

import { Waterfall, type Step } from "@/components/charts/Waterfall";
import { Shell } from "@/components/Shell";
import { Badge, Button, Card, KV, Notice, PageHeader, StatRow, Status } from "@/components/ui";
import { API_URL } from "@/lib/api";
import { SETTLED_MONTH } from "@/lib/demo";
import { manwon, monthLabel, mw, nf, shortDateTime, shortHash } from "@/lib/format";
import { useAction, useApi, useWidth } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { DailyResult, SettlementRecord } from "@/lib/types";

/** 이 알림이 오면 다시 불러온다 */
const REFRESH = ["demo_reset", "settlement_confirmed"];

export default function SettlementPage() {
  const list = useApi<SettlementRecord[]>("/settlements", REFRESH);
  const [month, setMonth] = useState<string>(SETTLED_MONTH);
  const rec = useApi<SettlementRecord>(`/settlements/${month}`, REFRESH);

  return (
    <Shell>
      {rec.data ? (
        <SettlementScreen
          r={rec.data}
          all={list.data ?? []}
          onMonth={setMonth}
          onDone={() => {
            rec.reload();
            list.reload();
          }}
        />
      ) : (
        <>
          <PageHeader title="월 정산" sub="매달 초 지난달 정산을 확정합니다" />
          <Status loading={rec.loading} error={rec.error} status={rec.status} />
        </>
      )}
    </Shell>
  );
}

function SettlementScreen({
  r,
  all,
  onMonth,
  onDone,
}: {
  r: SettlementRecord;
  all: SettlementRecord[];
  onMonth: (m: string) => void;
  onDone: () => void;
}) {
  const { role } = useSession();
  const act = useAction();
  const sv = r.saving;
  const al = r.allocation;
  const confirmed = r.status === "confirmed";

  // 폭포 막대 단계 — BE 정산 엔진(be/app/services/settlement.py)의 분해 · 배분 순서 그대로
  const steps: Step[] = [
    { label: "최대부하 사용\n18~21시 절감", won: sv.peak_energy_won, kind: "up" },
    { label: "옮긴 사용량\n다른 시간 요금", won: sv.shifted_energy_cost_won, kind: "down" },
    { label: "기본요금\n월 최대 감소", won: sv.demand_won, kind: "up" },
    { label: "DR 보상금\n미반영", won: sv.dr_won, kind: "up" },
    { label: "확정 절감", won: sv.total_won, kind: "total" },
    { label: `운영비\n${Math.round(al.opex_ratio * 100)}%`, won: -al.opex_won, kind: "down" },
    { label: `터미널 몫\n${Math.round((1 - al.investor_share) * 100)}%`, won: -al.operator_won, kind: "down" },
    { label: `투자자 배분\n${Math.round(al.investor_share * 100)}%`, won: al.investor_won, kind: "result" },
  ];

  /** 운영사 확정 — 확정 뒤에는 바꿀 수 없고 정정은 새 버전으로만 */
  const confirm = async () => {
    if (await act.run(`/admin/settlements/${r.month}/confirm`, "POST")) onDone();
  };

  return (
    <>
      <PageHeader
        title="월 정산"
        badge={
          <Badge tone={confirmed ? "green" : "orange"} dot>
            {confirmed ? "확정" : "확정 대기"}
          </Badge>
        }
        sub={`${monthLabel(r.month)} · ${r.days}일 · v${r.version} · 가정 단가 적용 · 금액은 시연용`}
        actions={
          <>
            {/* 원본 파일은 확정된 정산만 공개한다(BE /records 규칙) */}
            {confirmed && (
              <a
                href={`${API_URL}/records/${r.month}/original`}
                className="inline-flex h-10 items-center rounded-[10px] border border-line bg-white px-4 text-[13.5px] font-semibold text-ink hover:bg-canvas"
              >
                계산 근거 내려받기
              </a>
            )}
            {!confirmed && role === "operator" && (
              <Button kind="primary" onClick={confirm} disabled={act.busy}>
                정산 확정 · 기록
              </Button>
            )}
          </>
        }
      />
      {act.error && <Notice tone="red">{act.error}</Notice>}

      <StatRow
        items={[
          { label: "기준선 최대 전력", value: mw(r.baseline_peak_kw), unit: "MW", note: "조정 안 했을 때 추정" },
          { label: "실측 최대 전력", value: mw(r.actual_peak_kw), unit: "MW", tone: "purple", note: "월중 가장 높은 15분 · 시뮬레이션 계량" },
          { label: "확정 절감", value: manwon(sv.total_won), unit: "만원", note: "사용량요금 + 기본요금 (DR 미반영)" },
          {
            label: "투자자 배분",
            value: manwon(al.investor_won),
            unit: "만원",
            tone: "green",
            note: <span className="text-green-ink">토큰 1개당 {nf.format(al.per_token_won)}원</span>,
          },
        ]}
      />

      <div className="grid gap-5 xl:grid-cols-[1fr_380px]">
        <Card title="이번 달 돈의 흐름" sub="단위 만원 · 앞 단계에서 이어 쌓기">
          <Waterfall steps={steps} height={320} />
        </Card>

        <Card title="기록" sub="Solana Devnet">
          <div className="grid gap-4 text-[13px]">
            <div>
              <div className="text-[11.5px] font-semibold text-faint">계산 근거 파일</div>
              <div className="num mt-1 font-semibold text-ink">
                settlement_{r.month}_v{r.version}.json
              </div>
            </div>
            <div>
              <div className="text-[11.5px] font-semibold text-faint">파일 지문 (SHA-256)</div>
              <div className="num mt-1 font-semibold break-all text-ink" title={r.original_hash}>
                {shortHash(r.original_hash, 12, 12)}
              </div>
            </div>
            {/* 일별 기준선 입력 30개를 묶은 머클 루트 — 체인 Memo 에 지문과 함께 올라간다 */}
            <div>
              <div className="text-[11.5px] font-semibold text-faint">일별 입력 머클 루트</div>
              <div className="num mt-1 font-semibold text-ink" title={r.baseline_merkle_root}>
                {shortHash(r.baseline_merkle_root, 12, 12)}
              </div>
            </div>
            {/* 정산 사슬 — 바로 앞 정산 원본의 지문. 중간 기록을 빼거나 바꾸면 여기서 어긋난다 */}
            <div>
              <div className="text-[11.5px] font-semibold text-faint">직전 정산 지문</div>
              <div className="num mt-1 text-ink-2" title={r.prev_hash ?? undefined}>
                {r.prev_hash ? shortHash(r.prev_hash, 12, 12) : "없음 — 첫 정산"}
              </div>
            </div>
            <div>
              <div className="text-[11.5px] font-semibold text-faint">체인 기록</div>
              <div className="mt-1 text-ink">
                {r.tx_signature ? (
                  <a
                    className="num font-semibold text-purple-ink underline"
                    href={`https://explorer.solana.com/tx/${r.tx_signature}?cluster=devnet`}
                    target="_blank"
                    rel="noreferrer"
                  >
                    {shortHash(r.tx_signature, 6, 6)} ↗
                  </a>
                ) : (
                  <span className="text-muted">기록 대기 — Devnet 기록 단계에서 tx 서명이 붙습니다</span>
                )}
              </div>
            </div>
            <div>
              <div className="text-[11.5px] font-semibold text-faint">기준선 방식</div>
              <p className="mt-1 leading-relaxed text-ink">
                예측 접안 시각에 도착 즉시 꽂았다고 가정한 물리 모형 · 날마다 입력 지문 {r.baseline_input_hashes.length}개 보관
              </p>
              <details className="mt-1">
                <summary className="cursor-pointer text-[12px] font-semibold text-purple-ink">계산식 보기</summary>
                <pre className="thin-scroll mt-2 overflow-x-auto rounded-[8px] bg-canvas p-3 text-[11px] leading-relaxed whitespace-pre text-ink-2">
                  {r.baseline_formula}
                </pre>
              </details>
            </div>
            <div className="rounded-[10px] border border-line bg-canvas px-4 py-3 text-[12.5px] leading-relaxed">
              {confirmed ? (
                <>
                  <b className="text-ink">확정 {r.confirmed_at && shortDateTime(r.confirmed_at)}</b>
                  <br />
                  <span className="text-muted">
                    지문과 배분표가 고정됐습니다. 정정은 새 버전으로만 —{" "}
                    <Link href="/verify" className="font-semibold text-purple-ink">
                      검증 화면
                    </Link>
                    에서 누구나 대조할 수 있습니다.
                  </span>
                </>
              ) : (
                <>
                  <b className="text-ink">확정 버튼을 누르면</b>
                  <br />
                  <span className="text-muted">지문과 배분표가 고정되고 바꿀 수 없습니다</span>
                </>
              )}
            </div>
          </div>
        </Card>
      </div>

      <div className="grid gap-5 xl:grid-cols-[1fr_380px]">
        <Card title="날마다 피크에서 옮긴 전력량" sub={`kWh · 합계 ${nf.format(Math.round(r.peak_shifted_kwh))} kWh`}>
          <DailyBars days={r.daily} />
        </Card>
        <Card title="이 정산에 쓴 가정값">
          <ul className="grid gap-2 text-[12.5px] leading-relaxed text-muted">
            {r.assumptions.map((a) => (
              <li key={a} className="flex gap-2">
                <span className="text-faint">·</span>
                {a}
              </li>
            ))}
          </ul>
          <div className="mt-4 border-t border-line pt-3">
            <KV k="기준선 사용량">{nf.format(Math.round(r.baseline_kwh))} kWh</KV>
            <KV k="실측 사용량">{nf.format(Math.round(r.actual_kwh))} kWh</KV>
          </div>
        </Card>
      </div>

      <Card title="월별 정산 기록">
        <div className="thin-scroll -mx-2 overflow-x-auto">
          <table className="w-full min-w-[640px] text-[13px]">
            <thead>
              <tr className="border-b-2 border-line text-[11.5px] text-faint">
                <th className="px-3 py-2 text-left font-semibold">월</th>
                <th className="px-3 py-2 text-right font-semibold">기준선 최대</th>
                <th className="px-3 py-2 text-right font-semibold">실측 최대</th>
                <th className="px-3 py-2 text-right font-semibold">절감</th>
                <th className="px-3 py-2 text-right font-semibold">투자자 배분</th>
                <th className="px-3 py-2 text-left font-semibold">기록</th>
                <th className="px-3 py-2 text-left font-semibold">상태</th>
              </tr>
            </thead>
            <tbody>
              {all.map((x) => (
                <tr
                  key={x.month}
                  onClick={() => onMonth(x.month)}
                  className={`cursor-pointer border-b border-line-2 ${x.month === r.month ? "bg-purple-soft/50" : "hover:bg-canvas"}`}
                >
                  <td className="px-3 py-3 font-bold text-ink">{monthLabel(x.month)}</td>
                  <td className="num px-3 py-3 text-right">{mw(x.baseline_peak_kw)} MW</td>
                  <td className="num px-3 py-3 text-right">{mw(x.actual_peak_kw)} MW</td>
                  <td className="num px-3 py-3 text-right">{manwon(x.saving.total_won)}만원</td>
                  <td className="num px-3 py-3 text-right font-semibold text-green-ink">{manwon(x.allocation.investor_won)}만원</td>
                  <td className="num px-3 py-3 text-muted">{x.tx_signature ? shortHash(x.tx_signature, 4, 4) : "—"}</td>
                  <td className="px-3 py-3">
                    {/* 확정 대기 → 확정(지문 고정) → 기록 완료(tx 서명) */}
                    <Badge tone={x.status === "confirmed" ? (x.tx_signature ? "green" : "purple") : "orange"}>
                      {x.status === "confirmed" ? (x.tx_signature ? "기록 완료" : "확정") : "확정 대기"}
                    </Badge>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </>
  );
}

/** 날짜별 막대 — 그날 18~21시에서 다른 시간으로 옮긴 kWh. 막대에 마우스를 올리면 값. */
function DailyBars({ days }: { days: DailyResult[] }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const height = 180;
  const max = Math.max(...days.map((d) => d.peak_shifted_kwh), 1);
  const bw = width / Math.max(1, days.length);
  return (
    <div ref={ref} className="w-full" style={{ height }}>
      {width > 0 && (
        <svg width={width} height={height}>
          {days.map((d, i) => {
            const h = (d.peak_shifted_kwh / max) * (height - 34);
            const day = Number(d.date.slice(8));
            return (
              <g key={d.date}>
                <title>{`${d.date} · ${nf.format(Math.round(d.peak_shifted_kwh))} kWh`}</title>
                <rect x={i * bw + bw * 0.18} y={height - 20 - h} width={bw * 0.64} height={h} rx={3} fill="#9945FF" opacity={0.85} />
                {/* 날짜 눈금은 1일과 5일 간격만 */}
                {(day === 1 || day % 5 === 0) && (
                  <text x={i * bw + bw / 2} y={height - 4} textAnchor="middle" className="num fill-faint text-[10.5px]">
                    {day}일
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
