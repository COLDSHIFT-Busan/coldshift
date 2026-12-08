"use client";

/**
 * S-06 투자자 앱 — 투자자 · FE-07~09 · IV-01~06
 *
 * 상품을 보고 청약하고, 매달 실적 연동 배분을 받는다. PC 와 모바일(375) 같은 화면을 쓴다.
 *
 *   지갑 연결  Phantom 이 있으면 Phantom(Devnet 실제 주소), 없으면 브라우저가 만든 모의 지갑
 *   본인 확인  모의 KYC — 통과한 지갑만 청약 · 보유할 수 있다(보유 자격 등록)
 *   청약       BE 가 자격 → 동결 → 남은 수량 → 연간 한도 순으로 검사하고, 거절도 사유와 함께 돌려준다
 *   배분       확정된 정산마다 보유 토큰 × 토큰 1개당 배분액. 원본 지문으로 근거를 확인할 수 있다
 */

import Link from "next/link";
import { useState } from "react";

import { Shell } from "@/components/Shell";
import { Badge, Button, Card, KV, Notice, PageHeader, Progress, StatRow, Status } from "@/components/ui";
import { ANNUAL_LIMIT_WON, PRODUCT_ID } from "@/lib/demo";
import { monthLabel, nf, shortHash, shortWallet, wonShort } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { Distribution, Investor, Portfolio, Product, SubscriptionResult } from "@/lib/types";

/** 이 알림이 오면 보유 · 배분을 다시 불러온다 */
const REFRESH = ["demo_reset", "settlement_confirmed"];

export default function InvestorPage() {
  const { wallet, walletKind, connectWallet } = useSession();

  return (
    <Shell>
      <PageHeader
        title="투자자 앱"
        sub="상품 · 청약 · 내 배분"
        actions={
          wallet ? (
            <span className="inline-flex h-10 items-center gap-2 rounded-[10px] border border-line bg-white px-3 text-[13px]">
              <span className="h-2 w-2 rounded-full bg-green" />
              <b className="num">{shortWallet(wallet)}</b>
              <span className="text-faint">Devnet · {walletKind === "phantom" ? "Phantom" : "모의 지갑"}</span>
            </span>
          ) : (
            <Button kind="primary" onClick={connectWallet}>
              지갑 연결
            </Button>
          )
        }
      />
      {wallet ? <InvestorScreen wallet={wallet} /> : <ConnectFirst onConnect={connectWallet} />}
    </Shell>
  );
}

/** 지갑이 없을 때 — 연결을 권한다. */
function ConnectFirst({ onConnect }: { onConnect: () => void }) {
  return (
    <Card>
      <div className="py-8 text-center">
        <div className="text-[17px] font-bold">지갑을 연결하면 보유 · 배분 내역이 보입니다</div>
        <p className="mt-2 text-[13px] text-muted">Phantom 이 있으면 Devnet 주소로 연결하고, 없으면 모의 지갑을 씁니다. 실제 자산은 오가지 않습니다.</p>
        <Button kind="primary" size="lg" className="mt-5" onClick={onConnect}>
          지갑 연결하고 시작
        </Button>
      </div>
    </Card>
  );
}

function InvestorScreen({ wallet }: { wallet: string }) {
  const me = useApi<Investor>("/investors/me", REFRESH);
  const pf = useApi<Portfolio>("/portfolio", REFRESH);
  const products = useApi<Product[]>("/products", REFRESH);
  const dist = useApi<Distribution[]>("/distributions", REFRESH);
  const kyc = useAction();

  // 청약 · 본인 확인 뒤에는 네 가지를 모두 다시 불러온다
  const reloadAll = () => {
    me.reload();
    pf.reload();
    products.reload();
    dist.reload();
  };

  if (!me.data || !pf.data || !products.data || !dist.data) {
    return <Status loading error={me.error ?? pf.error ?? products.error ?? dist.error} status={me.status} />;
  }
  const p = products.data[0]; // 시연판 상품은 하나
  const last = dist.data[dist.data.length - 1];

  return (
    <>
      {pf.data.frozen && <Notice tone="red">이 계정은 동결됐습니다 — 청약과 토큰 이전이 막혀 있습니다. 운영사에 문의하세요.</Notice>}

      <StatRow
        items={[
          { label: "보유 토큰", value: nf.format(pf.data.tokens), unit: "개", note: `투자 ${wonShort(pf.data.invested_won)}` },
          {
            label: "누적 배분",
            value: nf.format(pf.data.cumulative_distribution_won),
            unit: "원",
            tone: "green",
            note: last ? `${monthLabel(last.month)}까지 · 실적 연동` : "아직 배분 없음",
          },
          {
            label: "내 몫만큼 옮긴 전력",
            value: nf.format(Math.round(pf.data.shifted_kwh_share)),
            unit: "kWh",
            tone: "purple",
            note: "누적 피크 이동량 × 내 보유 비율",
          },
          {
            label: "본인 확인",
            value: me.data.kyc_verified ? "완료" : "미완료",
            tone: me.data.kyc_verified ? "purple" : "orange",
            note: me.data.kyc_verified ? (
              "모의 인증 · 시연판"
            ) : (
              <button
                className="font-semibold text-purple-ink underline"
                disabled={kyc.busy}
                onClick={async () => {
                  if (await kyc.run("/kyc/mock", "POST")) reloadAll();
                }}
              >
                {kyc.busy ? "확인 중…" : "모의 본인 확인 하기"}
              </button>
            ),
          },
        ]}
      />

      <div className="grid gap-5 xl:grid-cols-[1fr_380px]">
        <div className="grid content-start gap-5">
          <ProductCard p={p} />
          <DistributionCard items={dist.data} />
        </div>
        <SubscribeCard p={p} me={me.data} wallet={wallet} onDone={reloadAll} />
      </div>

      <div className="flex flex-wrap items-center gap-3 rounded-[14px] border border-line bg-white px-5 py-3.5 text-[12.5px] text-ink-2">
        <Badge tone="red">투자 위험</Badge>
        원금 손실 가능 · 배분금은 실적에 따라 0원일 수 있음 · 시연판의 토큰은 실제 증권이 아닙니다
      </div>
    </>
  );
}

/** 상품 카드 — 판매율 · 설비 · 지난달 실적. */
function ProductCard({ p }: { p: Product }) {
  const sold = p.token_supply - p.tokens_available;
  return (
    <Card
      title="상품"
      right={<Badge tone={p.tokens_available > 0 ? "purple" : "green"}>{p.tokens_available > 0 ? "모집 중" : "배분 중"}</Badge>}
    >
      <div className="rounded-[12px] bg-purple-soft/60 p-4 md:p-5">
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <span className="text-[17px] font-bold text-ink">{p.name}</span>
          <span className="num text-[12px] text-faint">{p.product_id}</span>
        </div>
        <ul className="mt-2 grid gap-0.5 text-[12.5px] text-muted">
          {p.facilities.map((f) => (
            <li key={f}>· {f}</li>
          ))}
        </ul>
        <div className="mt-4 flex items-center gap-3">
          <div className="flex-1">
            <Progress value={sold / p.token_supply} height={7} />
          </div>
          <span className="num text-[12.5px] font-semibold text-ink-2">판매 {Math.round((sold / p.token_supply) * 100)}%</span>
        </div>
      </div>
      <div className="mt-4 grid gap-x-8 md:grid-cols-2">
        <KV k="토큰 1개">{nf.format(p.token_price_won)}원</KV>
        <KV k="발행량">{nf.format(p.token_supply)}개</KV>
        <KV k="남은 수량">{nf.format(p.tokens_available)}개</KV>
        <KV k="배분 방식">월 정산 실적 연동</KV>
        <KV k={p.last_month ? `${monthLabel(p.last_month)} 수익률` : "지난달 수익률"}>
          {p.last_month_yield_pct !== null ? `${p.last_month_yield_pct.toFixed(2)}%` : "—"}
        </KV>
        <KV k="토큰 주소">
          {p.mint ? (
            // Token-2022 mint — 탐색기에서 발행량 · 메타데이터 · 기본 동결 설정을 누구나 확인
            <a
              href={`https://explorer.solana.com/address/${p.mint}?cluster=devnet`}
              target="_blank"
              rel="noreferrer"
              className="num text-purple-ink underline"
            >
              {shortHash(p.mint, 4, 4)} ↗
            </a>
          ) : (
            "발행 전 (Devnet)"
          )}
        </KV>
      </div>
    </Card>
  );
}

/** 월별 배분 — 토큰 1개당 금액 막대 + 내 배분 목록. */
function DistributionCard({ items }: { items: Distribution[] }) {
  const perToken = items.map((d) => ({ ...d, per: d.tokens_held ? d.amount_won / d.tokens_held : 0 }));
  const max = Math.max(1, ...perToken.map((d) => d.per));
  return (
    <Card title="내 배분 실적" sub="토큰 1개당 · 원">
      {items.length === 0 ? (
        <p className="py-6 text-center text-[13px] text-muted">아직 확정된 배분이 없습니다. 매달 초 지난달 정산이 확정되면 들어옵니다.</p>
      ) : (
        <div className="grid gap-5 md:grid-cols-[minmax(0,260px)_1fr]">
          <div className="flex h-[170px] items-end gap-4 border-b border-line px-2">
            {perToken.map((d) => (
              <div key={d.month} className="flex flex-1 flex-col items-center gap-1.5">
                <span className="num text-[13px] font-bold text-green-ink">{nf.format(Math.round(d.per))}원</span>
                <div className="w-full max-w-[64px] rounded-t-[6px] bg-[#B9F7D8]" style={{ height: `${(d.per / max) * 120}px` }} />
                <span className="pb-1 text-[11.5px] text-faint">{Number(d.month.slice(5))}월</span>
              </div>
            ))}
          </div>
          <ul className="grid content-start gap-1">
            {[...items].reverse().map((d) => (
              <li
                key={`${d.month}-${d.settlement_version}`}
                className="flex items-baseline justify-between border-b border-line-2 py-2 text-[13px]"
              >
                <span className="text-ink">
                  {monthLabel(d.month)} <span className="text-[11.5px] text-faint">· {nf.format(d.tokens_held)}개 보유</span>
                </span>
                <span className="text-right">
                  <b className="num text-green-ink">{nf.format(d.amount_won)}원</b>
                  {/* 이 배분의 근거 파일 지문 — 검증 화면에서 대조 */}
                  <Link href="/verify" className="num ml-2 text-[11px] text-purple-ink" title={d.original_hash}>
                    근거 {shortHash(d.original_hash, 4, 4)}
                  </Link>
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
      <p className="mt-4 text-[12px] leading-relaxed text-faint">
        배분금은 매달 실제 절감 실적으로 정해집니다. 정해진 이자가 아닙니다. 정정된 달은 최신 확정본만 셉니다.
      </p>
    </Card>
  );
}

/** 청약 — 수량 · 금액 · 한도 · 동의 → BE 검사 결과를 그대로 보여 준다. */
function SubscribeCard({ p, me, wallet, onDone }: { p: Product; me: Investor; wallet: string; onDone: () => void }) {
  const act = useAction();
  const [qty, setQty] = useState(100);
  const [read, setRead] = useState(false);
  const [risk, setRisk] = useState(false);
  const [result, setResult] = useState<SubscriptionResult | null>(null);

  const amount = qty * p.token_price_won;
  const remaining = Math.max(0, ANNUAL_LIMIT_WON - me.invested_this_year_won);
  // 참고 예시: 지난달 수익률을 이 금액에 곱한 값 — 보장 금액이 아니다
  const example = p.last_month_yield_pct !== null ? Math.round((amount * p.last_month_yield_pct) / 100) : null;

  const submit = async () => {
    const r = await act.run<SubscriptionResult>("/subscriptions", "POST", { product_id: PRODUCT_ID, quantity: qty });
    if (r) {
      setResult(r);
      onDone();
    }
  };

  return (
    <Card title="청약" sub={p.product_id} className="flex flex-col">
      <KV k="토큰 1개">{nf.format(p.token_price_won)}원</KV>
      <KV k="올해 남은 한도">{nf.format(remaining)}원</KV>
      <KV k="보유 지갑">{shortWallet(wallet)}</KV>

      <label className="mt-4 block text-[12px] font-semibold text-faint">청약 수량</label>
      <div className="mt-1.5 flex h-12 items-center rounded-[10px] border-2 border-purple px-4">
        <input
          type="number"
          min={1}
          value={qty}
          onChange={(e) => setQty(Math.max(1, Math.floor(Number(e.target.value) || 1)))}
          className="num w-full bg-transparent text-[18px] font-bold outline-none"
        />
        <span className="num shrink-0 text-[13px] text-muted">개 · {nf.format(amount)}원</span>
      </div>

      {/* 두 동의가 모두 있어야 청약 버튼이 켜진다 */}
      <label className="mt-4 flex items-center gap-2 text-[13px] text-ink-2">
        <input type="checkbox" checked={read} onChange={(e) => setRead(e.target.checked)} className="h-4 w-4 accent-[#9945FF]" />
        투자설명서를 읽었습니다
      </label>
      <label className="mt-2 flex items-center gap-2 text-[13px] text-ink-2">
        <input type="checkbox" checked={risk} onChange={(e) => setRisk(e.target.checked)} className="h-4 w-4 accent-[#9945FF]" />
        원금 손실이 날 수 있음을 이해했습니다
      </label>

      {example !== null && (
        <div className="mt-4 rounded-[10px] border border-line bg-canvas px-4 py-3 text-[12.5px] leading-relaxed">
          <b className="text-ink">지난달 실적이면</b>
          <br />
          <span className="text-muted">
            {nf.format(qty)}개 기준 월 약 {nf.format(example)}원 · 보장 금액이 아닙니다
          </span>
        </div>
      )}

      {act.error && (
        <div className="mt-4">
          <Notice tone="red">{act.error}</Notice>
        </div>
      )}
      {result && (
        <div className="mt-4">
          <Notice tone={result.status === "allocated" ? "green" : "orange"}>
            {result.status === "allocated"
              ? `배정 완료 — ${nf.format(result.quantity)}개 · ${nf.format(result.amount_won)}원`
              : `청약 거절 — ${result.reason}`}
          </Notice>
        </div>
      )}

      <div className="mt-auto pt-5">
        <Button kind="primary" size="lg" className="w-full" disabled={!read || !risk || act.busy} onClick={submit}>
          {act.busy ? "검사 중…" : "지갑으로 청약"}
        </Button>
        {!me.kyc_verified && <p className="mt-2 text-center text-[11.5px] text-orange">본인 확인 전에는 청약이 거절됩니다</p>}
      </div>
    </Card>
  );
}
