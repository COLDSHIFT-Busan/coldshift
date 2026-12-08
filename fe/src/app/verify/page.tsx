"use client";

/**
 * S-07 검증 — 누구나 · FE-10 · BE-08 · SV-05
 *
 * 정산 원본 파일의 SHA-256 지문을 브라우저 안에서 직접 계산해 기록된 지문과 대조한다.
 * 서버를 믿지 않아도 되도록, 해시 계산은 서버가 아니라 이 브라우저(Web Crypto)가 한다.
 *
 *   ① 파일 끌어다 놓기  내려받은 원본(또는 누군가 고친 파일)을 올리면 모든 기록과 대조
 *   ② 줄마다 「대조」    서버에서 원본 바이트를 받아 이 자리에서 해시 → 기록 지문과 비교
 *   ③ 체인 기록          tx 서명이 붙으면 Solana Explorer 에서 Memo 에 같은 지문이 있는지 확인
 */

import { useState } from "react";

import { Shell } from "@/components/Shell";
import { Badge, Card, PageHeader, Status } from "@/components/ui";
import { API_URL, fetchBytes } from "@/lib/api";
import { monthLabel, shortHash } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { RecordView } from "@/lib/types";

/** 이 알림이 오면 기록 목록을 다시 불러온다 */
const REFRESH = ["demo_reset", "settlement_confirmed"];

/** 바이트 → SHA-256 16진 문자열 (브라우저 내장 Web Crypto) */
async function sha256Hex(bytes: ArrayBuffer): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
}

/** 대조 결과 — 줄 대조와 파일 대조에 같이 쓴다 */
type Check =
  | { state: "busy" }
  | { state: "match" | "mismatch"; hash: string; month?: string; name?: string }
  | { state: "error"; msg: string };

export default function VerifyPage() {
  const recs = useApi<RecordView[]>("/records", REFRESH);
  const [rowCheck, setRowCheck] = useState<Record<string, Check>>({}); // 키: 월-버전
  const [fileCheck, setFileCheck] = useState<Check | null>(null);
  const [over, setOver] = useState(false); // 파일을 끌고 영역 위에 있는지

  const records = recs.data ?? [];

  /** 줄 대조 — 서버 원본을 받아 이 브라우저에서 해시를 다시 계산한다 */
  const checkRow = async (r: RecordView) => {
    const key = `${r.month}-${r.version}`;
    setRowCheck((c) => ({ ...c, [key]: { state: "busy" } }));
    try {
      const hash = await sha256Hex(await fetchBytes(r.original_url));
      setRowCheck((c) => ({ ...c, [key]: { state: hash === r.original_hash ? "match" : "mismatch", hash } }));
    } catch (e) {
      setRowCheck((c) => ({ ...c, [key]: { state: "error", msg: e instanceof Error ? e.message : "원본을 받지 못했습니다" } }));
    }
  };

  /** 파일 대조 — 올린 파일의 지문이 어느 정산 기록과 같은지 찾는다 */
  const checkFile = async (file: File) => {
    setFileCheck({ state: "busy" });
    try {
      const hash = await sha256Hex(await file.arrayBuffer());
      const hit = records.find((r) => r.original_hash === hash);
      setFileCheck({ state: hit ? "match" : "mismatch", hash, month: hit?.month, name: file.name });
    } catch {
      setFileCheck({ state: "error", msg: "파일을 읽지 못했습니다" });
    }
  };

  return (
    <Shell>
      <PageHeader title="정산 기록 검증" badge={<Badge tone="green">누구나</Badge>} sub="로그인 없이 누구나 · 계산은 이 브라우저 안에서" />

      {/* ① 파일 대조 — 끌어다 놓거나 눌러서 고른다 */}
      <label
        onDragOver={(e) => {
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setOver(false);
          const f = e.dataTransfer.files[0];
          if (f) checkFile(f);
        }}
        className={`flex cursor-pointer flex-col items-center justify-center rounded-[14px] border-2 border-dashed px-6 py-9 text-center transition-colors ${
          over ? "border-purple bg-purple-soft" : "border-line bg-white hover:border-purple/50"
        }`}
      >
        <input
          type="file"
          className="sr-only"
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) checkFile(f);
            e.target.value = ""; // 같은 파일을 다시 골라도 대조하도록 비운다
          }}
        />
        <div className="text-[16px] font-bold text-ink">정산 원본 파일을 끌어다 놓으세요</div>
        <p className="mt-1.5 text-[13px] text-muted">또는 눌러서 고르기 · 파일은 서버로 올라가지 않고 이 브라우저에서만 해시를 계산합니다</p>
        {fileCheck && <FileResult c={fileCheck} />}
      </label>

      {/* ② 기록 표 — 줄마다 서버 원본을 받아 대조 */}
      <Card title="정산 기록" sub="확정된 달만 공개">
        {recs.loading || recs.error ? (
          <Status loading={recs.loading} error={recs.error} status={recs.status} />
        ) : records.length === 0 ? (
          <p className="py-8 text-center text-[13px] text-muted">아직 확정된 정산이 없습니다</p>
        ) : (
          <div className="thin-scroll -mx-2 overflow-x-auto">
            <table className="w-full min-w-[640px] text-[13px]">
              <thead>
                <tr className="border-b-2 border-line text-left text-[11.5px] text-faint">
                  <th className="px-3 py-2 font-semibold">월</th>
                  <th className="px-3 py-2 font-semibold">원본 파일</th>
                  <th className="px-3 py-2 font-semibold">기록된 지문 (SHA-256)</th>
                  <th className="px-3 py-2 font-semibold">체인 기록</th>
                  <th className="px-3 py-2 text-right font-semibold">대조</th>
                </tr>
              </thead>
              <tbody>
                {records.map((r) => {
                  const key = `${r.month}-${r.version}`;
                  const c = rowCheck[key];
                  return (
                    <tr key={key} className="border-b border-line-2">
                      <td className="px-3 py-3 font-bold text-ink">
                        {monthLabel(r.month)} <span className="text-[11.5px] font-normal text-faint">v{r.version}</span>
                      </td>
                      <td className="px-3 py-3">
                        <a href={`${API_URL}${r.original_url}`} className="num font-semibold text-purple-ink underline">
                          settlement_{r.month}_v{r.version}.json
                        </a>
                      </td>
                      <td className="num px-3 py-3 text-ink-2" title={r.original_hash}>
                        {shortHash(r.original_hash, 10, 8)}
                      </td>
                      <td className="px-3 py-3">
                        {/* tx 서명은 5단계(Devnet 기록)에서 붙는다 — 그 전에는 대기로 표시 */}
                        {r.explorer_url && r.tx_signature ? (
                          <a href={r.explorer_url} target="_blank" rel="noreferrer" className="num font-semibold text-purple-ink underline">
                            {shortHash(r.tx_signature, 4, 4)} ↗
                          </a>
                        ) : (
                          <span className="text-[12px] text-faint">체인 기록 대기</span>
                        )}
                      </td>
                      <td className="px-3 py-3 text-right">
                        {!c || c.state === "error" ? (
                          <button
                            onClick={() => checkRow(r)}
                            className="h-8 rounded-[8px] border border-line px-3 text-[12.5px] font-semibold text-ink hover:border-purple hover:text-purple-ink"
                            title={c?.state === "error" ? c.msg : undefined}
                          >
                            {c?.state === "error" ? "다시 대조" : "대조"}
                          </button>
                        ) : c.state === "busy" ? (
                          <span className="text-[12px] text-muted">계산 중…</span>
                        ) : c.state === "match" ? (
                          <Badge tone="green" dot>
                            일치
                          </Badge>
                        ) : (
                          <Badge tone="red" dot>
                            불일치
                          </Badge>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* ③ 원리 설명 — 세 단계 */}
      <div className="grid gap-4 md:grid-cols-3">
        {[
          ["1", "원본을 받습니다", "정산 계산에 쓴 원본 파일을 누구나 내려받을 수 있습니다. 확정된 뒤에는 한 바이트도 바뀌지 않습니다."],
          ["2", "지문을 계산합니다", "SHA-256 은 한 글자만 달라져도 완전히 다른 값이 나옵니다. 계산은 서버가 아니라 이 브라우저가 합니다."],
          ["3", "기록과 비교합니다", "확정할 때 남긴 지문과 같으면 원본 그대로입니다. 체인 기록이 붙으면 Memo 에 같은 지문이 있는지도 볼 수 있습니다."],
        ].map(([n, t, d]) => (
          <div key={n} className="rounded-[14px] border border-line bg-white p-5">
            <div className="num text-[12px] font-bold text-purple-ink">{n.padStart(2, "0")}</div>
            <div className="mt-1 text-[15px] font-bold text-ink">{t}</div>
            <p className="mt-1.5 text-[12.5px] leading-relaxed text-muted">{d}</p>
          </div>
        ))}
      </div>
    </Shell>
  );
}

/** 파일 대조 결과 — 일치하면 어느 달 기록인지, 다르면 바뀐 파일임을 알린다. */
function FileResult({ c }: { c: Check }) {
  if (c.state === "busy") return <p className="mt-4 text-[13px] text-muted">계산 중…</p>;
  if (c.state === "error") return <p className="mt-4 text-[13px] text-red">{c.msg}</p>;
  return (
    <div className="fade-up mt-5 w-full max-w-[560px] rounded-[12px] border border-line bg-white px-5 py-4 text-left">
      <div className="flex items-center gap-2">
        <Badge tone={c.state === "match" ? "green" : "red"} dot>
          {c.state === "match" ? "일치" : "불일치"}
        </Badge>
        <span className="truncate text-[13px] font-semibold text-ink">{c.name}</span>
      </div>
      <div className="num mt-2 text-[12px] break-all text-ink-2">{c.hash}</div>
      <p className="mt-2 text-[12.5px] text-muted">
        {c.state === "match" && c.month
          ? `${monthLabel(c.month)} 정산 기록의 지문과 같습니다 — 원본 그대로입니다`
          : "어느 정산 기록과도 지문이 다릅니다 — 파일이 바뀌었거나 다른 파일입니다"}
      </p>
    </div>
  );
}
