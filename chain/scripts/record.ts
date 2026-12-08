/**
 * 월 정산 지문 기록 — SV-06 · BE-10 (npm run record -- 2026-11)
 *
 *   1. BE 확정 기록(GET /records/{월})에서 원본 지문 · 머클 루트를 받는다
 *   2. 원본 파일을 직접 내려받아 지문을 다시 계산 — BE 가 말한 값과 다르면 멈춘다
 *   3. Memo 트랜잭션으로 「coldshift:settlement:<월>:v<버전>:<지문>:<루트>」 기록
 *   4. 체인이 finalized(되돌릴 수 없는 단계)로 굳힐 때까지 기다린다
 *   5. 체인에서 그 트랜잭션을 다시 읽어 Memo 본문이 보낸 값과 같은지 확인한다
 *   6. 그다음에야 BE 에 tx 서명을 등록한다 (BE 도 등록 때 체인을 한 번 더 확인한다)
 *
 * 같은 지문을 이미 기록했다면 새로 보내지 않는다 — deployments/devnet.json 에 남은 서명을 다시 등록만 한다.
 */

import { createMemoInstruction } from "@solana/spl-memo";
import { Transaction, sendAndConfirmTransaction } from "@solana/web3.js";

import {
  be,
  beBytes,
  buildMemo,
  connection,
  ensureSol,
  explorerTx,
  loadOrCreateKey,
  readMemoTx,
  readDeployment,
  sha256Hex,
  writeDeployment,
  type MemoRecord,
} from "./lib.ts";

interface RecordView {
  month: string;
  version: number;
  original_hash: string;
  original_url: string;
  baseline_merkle_root: string;
  tx_signature: string | null;
}

/** finalized 까지 기다린다 — Devnet 은 보통 15~30초 */
async function waitFinalized(sig: string, timeoutMs = 90_000): Promise<number> {
  const t0 = Date.now();
  while (Date.now() - t0 < timeoutMs) {
    const { value } = await connection.getSignatureStatuses([sig], { searchTransactionHistory: true });
    const st = value[0];
    if (st?.err) throw new Error(`트랜잭션 실패: ${JSON.stringify(st.err)}`);
    if (st?.confirmationStatus === "finalized") return st.slot;
    await new Promise((r) => setTimeout(r, 2_000));
  }
  throw new Error("finalized 대기 시간 초과 — 잠시 뒤 다시 실행하세요");
}

async function main() {
  const month = process.argv[2];
  if (!month || !/^\d{4}-\d{2}$/.test(month)) throw new Error("사용법: npm run record -- YYYY-MM");

  const operator = loadOrCreateKey("operator");
  const dep = readDeployment(operator.publicKey);

  // ── 1 · 2) BE 기록 + 원본 지문 재계산 ──
  const rec = await be<RecordView>(`/records/${month}`);
  const bytes = await beBytes(rec.original_url);
  const localHash = sha256Hex(bytes);
  if (localHash !== rec.original_hash) {
    throw new Error(`원본 지문 불일치 — BE ${rec.original_hash} / 파일 ${localHash}. 기록하지 않습니다.`);
  }
  const memo = buildMemo(rec.month, rec.version, rec.original_hash, rec.baseline_merkle_root);

  // 이미 같은 지문을 기록했으면 재사용
  let entry: MemoRecord | undefined = dep.memos.find((m) => m.original_hash === rec.original_hash);
  if (entry) {
    console.log(`이미 기록됨 — ${entry.signature}`);
  } else {
    await ensureSol(operator.publicKey, 0.05);
    // ── 3) Memo 기록 — 서명자(운영자)도 Memo 에 묶여 「누가 남겼는지」가 함께 남는다 ──
    const tx = new Transaction().add(createMemoInstruction(memo, [operator.publicKey]));
    const sig = await sendAndConfirmTransaction(connection, tx, [operator], { commitment: "confirmed" });
    console.log(`Memo 전송 ${sig} — finalized 대기`);

    // ── 4) finalized 대기 ──
    const slot = await waitFinalized(sig);

    // ── 5) 체인에서 다시 읽어 대조 — Memo 명령 본문 · 운영자 서명 · 실패 여부 ──
    const onchain = await readMemoTx(sig);
    if (!onchain || onchain.failed) throw new Error("체인에서 성공한 finalized 트랜잭션을 찾지 못했습니다");
    if (!onchain.memos.includes(memo)) throw new Error(`체인 Memo 불일치 — 보낸 값과 읽은 값이 다릅니다: ${onchain.memos}`);
    if (!onchain.signers.includes(operator.publicKey.toBase58())) throw new Error("운영자 서명이 없는 트랜잭션입니다");

    entry = {
      month: rec.month,
      version: rec.version,
      original_hash: rec.original_hash,
      merkle_root: rec.baseline_merkle_root,
      memo,
      signature: sig,
      slot,
      finalized_at: new Date().toISOString(),
    };
    dep.memos.push(entry);
    writeDeployment(dep);
    console.log(`finalized · slot ${slot} · 체인 Memo 대조 일치`);
  }

  // ── 6) BE 등록 (이미 붙어 있으면 건너뜀) ──
  if (rec.tx_signature === entry.signature) {
    console.log("BE 에 이미 등록됨");
  } else if (rec.tx_signature) {
    throw new Error(`BE 에 다른 서명이 붙어 있습니다: ${rec.tx_signature}`);
  } else {
    await be(`/admin/settlements/${month}/tx`, { method: "POST", role: "operator", body: { signature: entry.signature } });
    console.log("BE tx 서명 등록 완료");
  }
  console.log(explorerTx(entry.signature));
}

main().catch((e) => {
  console.error(e instanceof Error ? e.message : e);
  process.exit(1);
});
