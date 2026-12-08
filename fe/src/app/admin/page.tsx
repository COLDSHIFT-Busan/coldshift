"use client";

/**
 * S-08 관리자 — 운영사 · FE-11 · OP-07~10 · BE-09
 *
 *   터미널 · 요금표  읽기 전용 (요금표는 가정값 — 실제 계약 요금 연동 전)
 *   배분 비율        PUT /admin/allocation — 다음 정산 초안부터 적용, 확정된 정산은 바뀌지 않는다
 *   월 마감          초안 만들기(build) → 「N월 마감」을 그대로 입력해야 확정(confirm)
 *                    이미 확정된 달은 정정 버전을 새로 만든다 — 기존 기록은 지우지 않는다
 *   계정             동결 · 해제 (동결 계정은 청약 거절, 5단계에서 토큰 이전도 차단)
 *   감사 기록        모든 변경의 전후 값 — 최근 것부터. 줄마다 직전 줄 해시를 품은 해시 사슬이라
 *                    한 줄이라도 고치거나 빼면 「사슬 끊김」으로 드러난다(GET /admin/audit/verify)
 *
 * 시연판은 운영자 한 명이 확정한다. 2인 승인은 아직 없다.
 */

import { useState } from "react";

import { Shell } from "@/components/Shell";
import { Badge, Button, Card, KV, Notice, PageHeader, Status } from "@/components/ui";
import { SETTLED_MONTH } from "@/lib/demo";
import { manwon, monthLabel, mw, nf, shortDateTime, shortHash, shortWallet } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import type { AllocationSettings, AuditEntry, AuditVerify, Investor, SettlementRecord, Tariff, TerminalInfo } from "@/lib/types";

/** 이 알림이 오면 운영 화면 전체를 다시 불러온다 */
const REFRESH = ["demo_reset", "settlement_confirmed", "schedule_decision"];

/** 요금표 시간대 이름 */
const BAND_LABEL: Record<string, string> = { off_peak: "경부하", off: "경부하", mid: "중간부하", peak: "최대부하" };

/** 감사 기록 동작 이름 — 모르는 동작은 원래 코드를 그대로 보인다 */
const ACTION_LABEL: Record<string, string> = {
  "settlement.build": "정산 초안",
  "settlement.confirm": "정산 확정",
  "settlement.tx": "체인 기록 연결",
  "allocation.update": "배분 비율 변경",
  "tariff.update": "요금표 변경",
  "account.freeze": "계정 동결 · 해제",
  "kyc.mock": "모의 본인 확인",
  "product.mint": "토큰 발행",
  "schedule.create": "순서표 추천",
  "schedule.recalc": "순서표 재계산",
  "subscription.allocated": "청약 배정",
  "subscription.rejected": "청약 거절",
  "schedule.approve": "순서표 승인",
  "schedule.modify": "순서표 수정",
  "schedule.reject": "순서표 반려",
};

export default function AdminPage() {
  const terminal = useApi<TerminalInfo>("/admin/terminal", REFRESH);
  const tariff = useApi<Tariff>("/admin/tariff", REFRESH);

  return (
    <Shell>
      <PageHeader title="관리자" badge={<Badge tone="purple">운영사</Badge>} sub="요금 · 배분 · 월 마감 · 계정 · 감사 기록" />
      {/* 운영사가 아니면 403 안내 하나만 보인다(카드마다 반복하지 않도록) */}
      {terminal.status === 403 ? (
        <Status error={terminal.error} status={403} />
      ) : (
        <>
          <div className="grid gap-5 xl:grid-cols-2">
            <TerminalCard t={terminal.data} tariff={tariff.data} />
            <AllocationCard />
          </div>
          <CloseCard />
          <div className="grid gap-5 xl:grid-cols-2">
            <AccountsCard />
            <AuditCard />
          </div>
        </>
      )}
    </Shell>
  );
}

/** 터미널 정보 + 요금표 (읽기 전용) */
function TerminalCard({ t, tariff }: { t?: TerminalInfo | null; tariff?: Tariff | null }) {
  return (
    <Card title="터미널 · 요금표" right={tariff?.assumed ? <Badge tone="orange">가정 요금</Badge> : undefined}>
      {!t || !tariff ? (
        <Status loading />
      ) : (
        <>
          <KV k="터미널">
            {t.name} <span className="num text-faint">· {t.terminal_id}</span>
          </KV>
          <KV k="리퍼 플러그">{nf.format(t.plug_count)}구</KV>
          <KV k="계약 전력">{mw(t.contract_kw)} MW</KV>
          <KV k="이번 달 최대">{mw(t.monthly_peak_kw)} MW</KV>
          <KV k="최대부하 시간">
            {tariff.peak_hours[0]}~{tariff.peak_hours[1]}시
          </KV>
          <KV k="기본요금">{nf.format(tariff.demand_won_per_kw)}원/kW</KV>
          {Object.entries(tariff.energy_won_per_kwh).map(([band, won]) => (
            <KV key={band} k={`${BAND_LABEL[band] ?? band} 사용량`}>
              {nf.format(won)}원/kWh
            </KV>
          ))}
          <p className="mt-3 text-[12px] leading-relaxed text-faint">{tariff.source_note}</p>
        </>
      )}
    </Card>
  );
}

/** 배분 비율 — 투자자 몫 · 운영비. 저장하면 감사 기록에 전후 값이 남는다. */
function AllocationCard() {
  const cur = useApi<AllocationSettings>("/admin/allocation", REFRESH);
  return (
    <Card title="배분 비율" sub="다음 정산 초안부터 적용">
      {cur.data ? (
        // 불러온 값이 바뀌면 입력 칸도 새로 시작한다
        <AllocationForm key={`${cur.data.investor_share}-${cur.data.opex_ratio}`} init={cur.data} onSaved={cur.reload} />
      ) : (
        <Status loading={cur.loading} error={cur.error} status={cur.status} />
      )}
    </Card>
  );
}

function AllocationForm({ init, onSaved }: { init: AllocationSettings; onSaved: () => void }) {
  const act = useAction();
  // 화면에서는 % 로 다루고, 보낼 때 0~1 비율로 바꾼다
  const [inv, setInv] = useState(Math.round(init.investor_share * 100));
  const [opex, setOpex] = useState(Math.round(init.opex_ratio * 100));
  const dirty = inv !== Math.round(init.investor_share * 100) || opex !== Math.round(init.opex_ratio * 100);
  const valid = inv >= 0 && inv <= 100 && opex >= 0 && opex < 100;

  const save = async () => {
    if (await act.run("/admin/allocation", "PUT", { investor_share: inv / 100, opex_ratio: opex / 100 })) onSaved();
  };

  return (
    <>
      <div className="grid gap-4 sm:grid-cols-2">
        <PercentInput label="운영비 (절감액에서 먼저 뗌)" value={opex} onChange={setOpex} />
        <PercentInput label="투자자 몫 (운영비 뗀 나머지 중)" value={inv} onChange={setInv} />
      </div>
      {/* 배분 순서 미리보기 — 절감액 100 기준 */}
      <div className="mt-4 rounded-[10px] bg-canvas px-4 py-3 text-[12.5px] leading-relaxed text-muted">
        절감액 100 → 운영비 <b className="num text-ink">{opex}</b> → 나머지 {100 - opex} 중 투자자{" "}
        <b className="num text-green-ink">{(((100 - opex) * inv) / 100).toFixed(1)}</b> · 터미널{" "}
        <b className="num text-ink">{(((100 - opex) * (100 - inv)) / 100).toFixed(1)}</b>
      </div>
      {act.error && (
        <div className="mt-3">
          <Notice tone="red">{act.error}</Notice>
        </div>
      )}
      <div className="mt-4 flex justify-end">
        <Button kind="primary" disabled={!dirty || !valid || act.busy} onClick={save}>
          {act.busy ? "저장 중…" : "저장"}
        </Button>
      </div>
    </>
  );
}

/** 0~100 정수 % 입력 칸 */
function PercentInput({ label, value, onChange }: { label: string; value: number; onChange: (n: number) => void }) {
  return (
    <label className="block">
      <span className="text-[12px] font-semibold text-faint">{label}</span>
      <span className="mt-1.5 flex h-11 items-center rounded-[10px] border border-line px-3 focus-within:border-purple">
        <input
          type="number"
          min={0}
          max={100}
          value={value}
          onChange={(e) => onChange(Math.round(Number(e.target.value) || 0))}
          className="num w-full bg-transparent text-[16px] font-bold outline-none"
        />
        <span className="text-[13px] text-muted">%</span>
      </span>
    </label>
  );
}

/** 월 마감 — 점검 → 초안(또는 정정 버전) → 입력 확인 → 확정 */
function CloseCard() {
  const rec = useApi<SettlementRecord>(`/settlements/${SETTLED_MONTH}`, REFRESH);
  const act = useAction();
  const [typed, setTyped] = useState("");
  const phrase = `${Number(SETTLED_MONTH.slice(5))}월 마감`; // 예: 「11월 마감」

  if (!rec.data) {
    return (
      <Card title="월 마감">
        <Status loading={rec.loading} error={rec.error} status={rec.status} />
      </Card>
    );
  }
  const r = rec.data;
  const confirmed = r.status === "confirmed";

  /** 초안 계산 — 확정된 달이면 다음 버전(정정)이 새로 생긴다 */
  const build = async () => {
    if (await act.run(`/admin/settlements/${SETTLED_MONTH}/build`, "POST")) rec.reload();
  };
  const confirm = async () => {
    if (await act.run(`/admin/settlements/${SETTLED_MONTH}/confirm`, "POST")) {
      setTyped("");
      rec.reload();
    }
  };

  // 점검 항목 — 모두 정산 기록이 가진 값으로 판단한다(꾸며 낸 통과 표시 없음)
  const checks: [string, boolean][] = [
    [`${r.days}일 계량 데이터 (시뮬레이션)`, r.days > 0 && r.daily.length === r.days],
    [`날마다 기준선 입력 지문 ${r.baseline_input_hashes.length}개`, r.baseline_input_hashes.length === r.days],
    ["원본 파일 지문 생성", r.original_hash.length === 64],
    ["절감액 0원 이상", r.saving.total_won >= 0],
  ];

  return (
    <Card
      title={`월 마감 — ${monthLabel(SETTLED_MONTH)}`}
      sub={`v${r.version}`}
      right={
        <Badge tone={confirmed ? "green" : "orange"} dot>
          {confirmed ? "확정" : "확정 대기"}
        </Badge>
      }
    >
      <div className="grid gap-6 lg:grid-cols-2">
        <div>
          <ul className="grid gap-2 text-[13px]">
            {checks.map(([label, ok]) => (
              <li key={label} className="flex items-center gap-2">
                <span
                  className={`grid h-[18px] w-[18px] place-items-center rounded-full text-[10px] font-black ${
                    ok ? "bg-green-soft text-green-ink" : "bg-[#FFE3E3] text-red"
                  }`}
                >
                  {ok ? "✓" : "!"}
                </span>
                <span className={ok ? "text-ink-2" : "text-red"}>{label}</span>
              </li>
            ))}
          </ul>
          <div className="mt-4 border-t border-line pt-3">
            <KV k="확정 절감">{manwon(r.saving.total_won)}만원</KV>
            <KV k="투자자 배분">
              {manwon(r.allocation.investor_won)}만원 · 1개당 {nf.format(r.allocation.per_token_won)}원
            </KV>
            <KV k="원본 지문">
              <span className="num" title={r.original_hash}>
                {shortHash(r.original_hash, 8, 8)}
              </span>
            </KV>
          </div>
        </div>

        <div className="rounded-[12px] border border-line bg-canvas p-5">
          {confirmed ? (
            <>
              <div className="text-[14px] font-bold text-ink">확정됨 {r.confirmed_at && `· ${shortDateTime(r.confirmed_at)}`}</div>
              <p className="mt-1.5 text-[12.5px] leading-relaxed text-muted">
                확정된 기록은 바꿀 수 없습니다. 고쳐야 하면 정정 버전(v{r.version + 1})을 새로 만들고 다시 확정합니다. 배분은 최신
                확정본만 셉니다.
              </p>
              <Button className="mt-4" onClick={build} disabled={act.busy}>
                정정 버전 만들기
              </Button>
            </>
          ) : (
            <>
              <div className="text-[14px] font-bold text-ink">확정하려면 「{phrase}」을 입력하세요</div>
              <p className="mt-1.5 text-[12.5px] leading-relaxed text-muted">
                확정하면 원본 지문과 배분표가 고정되고 투자자 배분이 생깁니다. 되돌릴 수 없습니다.
              </p>
              <input
                value={typed}
                onChange={(e) => setTyped(e.target.value)}
                placeholder={phrase}
                className="mt-3 h-11 w-full rounded-[10px] border border-line bg-white px-3 text-[14px] outline-none focus:border-purple"
              />
              <div className="mt-3 flex flex-wrap gap-2">
                <Button onClick={build} disabled={act.busy}>
                  초안 다시 계산
                </Button>
                {/* 입력 문구가 정확하고 점검이 모두 통과해야 켜진다 */}
                <Button kind="primary" disabled={typed.trim() !== phrase || checks.some(([, ok]) => !ok) || act.busy} onClick={confirm}>
                  확정
                </Button>
              </div>
            </>
          )}
          {act.error && (
            <div className="mt-3">
              <Notice tone="red">{act.error}</Notice>
            </div>
          )}
        </div>
      </div>
    </Card>
  );
}

/** 투자자 계정 — 동결 · 해제 */
function AccountsCard() {
  const list = useApi<Investor[]>("/admin/accounts", REFRESH);
  const act = useAction();
  const [busyWallet, setBusyWallet] = useState<string | null>(null); // 누르는 중인 줄만 막는다

  const toggle = async (inv: Investor) => {
    setBusyWallet(inv.wallet);
    if (await act.run(`/admin/accounts/${encodeURIComponent(inv.wallet)}/freeze`, "POST", { frozen: !inv.frozen })) list.reload();
    setBusyWallet(null);
  };

  return (
    <Card title="투자자 계정" sub={list.data ? `${list.data.length}명` : undefined}>
      {act.error && <Notice tone="red">{act.error}</Notice>}
      {!list.data ? (
        <Status loading={list.loading} error={list.error} status={list.status} />
      ) : (
        <div className="thin-scroll -mx-2 max-h-[360px] overflow-auto">
          <table className="w-full min-w-[440px] text-[13px]">
            <thead className="sticky top-0 bg-white">
              <tr className="border-b-2 border-line text-left text-[11.5px] text-faint">
                <th className="px-3 py-2 font-semibold">지갑</th>
                <th className="px-3 py-2 text-right font-semibold">보유</th>
                <th className="px-3 py-2 font-semibold">본인 확인</th>
                <th className="px-3 py-2 text-right font-semibold">상태</th>
              </tr>
            </thead>
            <tbody>
              {list.data.map((inv) => (
                <tr key={inv.wallet} className="border-b border-line-2">
                  <td className="num px-3 py-2.5 font-semibold text-ink" title={inv.wallet}>
                    {shortWallet(inv.wallet)}
                  </td>
                  <td className="num px-3 py-2.5 text-right">{nf.format(inv.tokens)}개</td>
                  <td className="px-3 py-2.5">{inv.kyc_verified ? <Badge tone="green">완료</Badge> : <Badge>미완료</Badge>}</td>
                  <td className="px-3 py-2.5 text-right">
                    <button
                      onClick={() => toggle(inv)}
                      disabled={busyWallet === inv.wallet}
                      className={`h-7 rounded-[8px] border px-2.5 text-[12px] font-semibold ${
                        inv.frozen ? "border-red/40 bg-[#FFF5F5] text-red" : "border-line text-muted hover:border-red/40 hover:text-red"
                      }`}
                    >
                      {inv.frozen ? "동결됨 · 해제" : "동결"}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

/** 감사 기록 — 누가 언제 무엇을 바꿨는지, 최근 것부터 + 해시 사슬 점검 결과 */
function AuditCard() {
  const log = useApi<AuditEntry[]>("/admin/audit?limit=60", REFRESH);
  const chain = useApi<AuditVerify>("/admin/audit/verify", REFRESH);
  return (
    <Card
      title="감사 기록"
      sub="최근 60건"
      right={
        chain.data && (
          <Badge tone={chain.data.ok ? "green" : "red"} dot>
            {chain.data.ok
              ? `해시 사슬 정상 · ${chain.data.count}건`
              : `사슬 끊김 · ${(chain.data.broken_at ?? 0) + 1}번째 줄`}
          </Badge>
        )
      }
    >
      {!log.data ? (
        <Status loading={log.loading} error={log.error} status={log.status} />
      ) : (
        <ul className="thin-scroll -mx-2 grid max-h-[360px] content-start overflow-auto">
          {log.data.map((a, i) => (
            <li key={`${a.at}-${i}`} className="grid grid-cols-[92px_1fr] gap-3 border-b border-line-2 px-2 py-2.5 text-[12.5px]">
              <span className="num text-faint">{shortDateTime(a.at)}</span>
              <span className="min-w-0">
                <b className="text-ink">{ACTION_LABEL[a.action] ?? a.action}</b>
                <span className="num ml-1.5 text-muted">{a.target}</span>
                <span className="block truncate text-[11.5px] text-faint">
                  {a.actor}
                  {a.hash && <span className="num ml-1.5">· {a.hash.slice(0, 8)}</span>}
                </span>
              </span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
