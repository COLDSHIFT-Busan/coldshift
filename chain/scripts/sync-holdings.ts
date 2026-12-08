/**
 * 보유 자격 · 보유량 동기화 — TK-02 · TK-04 · TK-05 (npm run sync)
 *
 * BE 의 투자자 목록(본인 확인 · 동결 · 보유 토큰)을 체인 토큰 계좌에 맞춘다.
 *
 *   본인 확인 완료 · 동결 아님   계좌 동결 해제(thaw) → 모자란 수량만큼 보관 계좌에서 보낸다
 *   동결                          보낼 것 보낸 뒤 계좌 동결(freeze) — 받기 · 보내기 모두 막힌다
 *   본인 확인 전                  계좌는 기본 동결 상태 그대로 둔다
 *
 * 실제 솔라나 주소가 아닌 지갑(가상 투자자 DEMO-…)은 건너뛴다.
 * 체인 보유량이 BE 보다 많으면 회수하지 않고 경고만 한다(회수 권한을 두지 않았다).
 * 여러 번 돌려도 결과가 같다 — 모자란 만큼만 보낸다.
 */

import {
  TOKEN_2022_PROGRAM_ID,
  freezeAccount,
  getAccount,
  getOrCreateAssociatedTokenAccount,
  thawAccount,
  transferChecked,
} from "@solana/spl-token";
import { PublicKey } from "@solana/web3.js";

import { asPublicKey, be, connection, ensureSol, loadOrCreateKey, readDeployment } from "./lib.ts";

interface Investor {
  wallet: string;
  kyc_verified: boolean;
  frozen: boolean;
  tokens: number;
}

const P = TOKEN_2022_PROGRAM_ID;

async function main() {
  const operator = loadOrCreateKey("operator");
  const dep = readDeployment(operator.publicKey);
  if (!dep.mint || !dep.treasury) throw new Error("먼저 npm run setup 으로 토큰을 발행하세요");
  const mint = new PublicKey(dep.mint);
  const treasury = new PublicKey(dep.treasury);
  await ensureSol(operator.publicKey, 0.1);

  const investors = await be<Investor[]>("/admin/accounts", { role: "operator" });
  for (const inv of investors) {
    const owner = asPublicKey(inv.wallet);
    if (!owner) {
      console.log(`건너뜀  ${inv.wallet} — 솔라나 주소 아님(가상 투자자)`);
      continue;
    }
    if (!inv.kyc_verified) {
      console.log(`대기    ${inv.wallet} — 본인 확인 전, 계좌 만들지 않음`);
      continue;
    }

    // 계좌 준비 (운영자가 임대료 부담). 새 계좌는 기본 동결 상태로 생긴다
    const ata = await getOrCreateAssociatedTokenAccount(connection, operator, mint, owner, false, "confirmed", undefined, P);
    let acc = await getAccount(connection, ata.address, "confirmed", P);

    // 보내려면 먼저 풀어야 한다
    if (acc.isFrozen) {
      await thawAccount(connection, operator, ata.address, mint, operator, [], undefined, P);
      acc = await getAccount(connection, ata.address, "confirmed", P);
    }

    const have = Number(acc.amount);
    const need = inv.tokens - have;
    if (need > 0) {
      await transferChecked(connection, operator, treasury, mint, ata.address, operator, BigInt(need), 0, [], undefined, P);
    } else if (need < 0) {
      console.log(`경고    ${inv.wallet} — 체인 보유(${have})가 BE(${inv.tokens})보다 많음, 회수하지 않음`);
    }

    // 동결 계정은 보유량을 맞춘 뒤 다시 얼린다
    if (inv.frozen) await freezeAccount(connection, operator, ata.address, mint, operator, [], undefined, P);

    console.log(
      `${inv.frozen ? "동결  " : "보유  "}  ${inv.wallet} — ${inv.tokens.toLocaleString()}개${need > 0 ? ` (+${need.toLocaleString()} 전송)` : ""}`,
    );
  }
}

main().catch((e) => {
  console.error(e instanceof Error ? e.message : e);
  process.exit(1);
});
