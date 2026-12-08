/**
 * 토큰 발행 — TK-01 · BE-08 (npm run setup)
 *
 * Token-2022 mint 하나를 만들고 발행량 전부를 운영자 보관 계좌(treasury)에 넣는다.
 *
 *   확장(extension)
 *     MetadataPointer + TokenMetadata   이름 · 기호 · 설명 주소를 mint 안에 직접 기록
 *     DefaultAccountState = Frozen      새로 만든 토큰 계좌는 모두 「동결」로 시작한다.
 *                                       운영자가 본인 확인을 마친 지갑만 풀어 준다(thaw) → 보유 자격 목록
 *   권한
 *     mint 권한 · 동결 권한 = 운영자 키. (실서비스는 멀티시그로 나눈다 — chain/README.md)
 *
 * Transfer Hook(Anchor 프로그램) 대신 기본 동결을 쓴 이유
 *   보유 자격이 없는 지갑은 계좌가 얼어 있어 받을 수도 보낼 수도 없다 — 같은 효과를 프로그램 배포 없이 얻는다.
 *   전송 때마다 조건을 따지는 세밀한 규칙(1인 한도 등)은 Hook 단계에서 더한다.
 *
 * 다시 실행해도 이미 발행한 mint 가 있으면 새로 만들지 않는다(BE 등록만 다시 한다).
 */

import {
  AccountState,
  ExtensionType,
  TOKEN_2022_PROGRAM_ID,
  createInitializeDefaultAccountStateInstruction,
  createInitializeMetadataPointerInstruction,
  createInitializeMintInstruction,
  getMintLen,
  getOrCreateAssociatedTokenAccount,
  mintTo,
  thawAccount,
  tokenMetadataInitializeWithRentTransfer,
} from "@solana/spl-token";
import { Keypair, SystemProgram, Transaction, sendAndConfirmTransaction } from "@solana/web3.js";

import { be, connection, ensureSol, explorerAddr, loadOrCreateKey, readDeployment, writeDeployment } from "./lib.ts";

/** BE 상품 — 발행량 · 이름을 BE 와 맞춘다 */
interface Product {
  product_id: string;
  name: string;
  token_supply: number;
  mint: string | null;
}

const DECIMALS = 0; // 1개 = 1조각, 소수 없음
const SYMBOL = "CSHIFT";
const URI = "https://github.com/COLDSHIFT-Busan/coldshift"; // 상품 설명 · 계산 근거가 있는 공개 저장소

async function main() {
  const operator = loadOrCreateKey("operator");
  const dep = readDeployment(operator.publicKey);
  const [product] = await be<Product[]>("/products", { role: "investor" });

  if (dep.mint) {
    console.log(`이미 발행됨 — mint ${dep.mint}`);
  } else {
    await ensureSol(operator.publicKey, 0.5);
    const mint = Keypair.generate();

    // ── 1) mint 계정 만들기 + 확장 초기화 + mint 초기화 (한 트랜잭션) ──
    // 확장 자리만 먼저 잡고, 메타데이터 크기만큼의 임대료는 2) 에서 더 보낸다
    const space = getMintLen([ExtensionType.MetadataPointer, ExtensionType.DefaultAccountState]);
    const lamports = await connection.getMinimumBalanceForRentExemption(space);
    const tx = new Transaction().add(
      SystemProgram.createAccount({
        fromPubkey: operator.publicKey,
        newAccountPubkey: mint.publicKey,
        space,
        lamports,
        programId: TOKEN_2022_PROGRAM_ID,
      }),
      // 메타데이터는 mint 자기 자신에 둔다
      createInitializeMetadataPointerInstruction(mint.publicKey, operator.publicKey, mint.publicKey, TOKEN_2022_PROGRAM_ID),
      // 새 토큰 계좌는 동결 상태로 시작 → 보유 자격 등록(thaw) 전에는 못 받는다
      createInitializeDefaultAccountStateInstruction(mint.publicKey, AccountState.Frozen, TOKEN_2022_PROGRAM_ID),
      createInitializeMintInstruction(mint.publicKey, DECIMALS, operator.publicKey, operator.publicKey, TOKEN_2022_PROGRAM_ID),
    );
    const sig = await sendAndConfirmTransaction(connection, tx, [operator, mint]);
    console.log(`mint 생성 ${mint.publicKey.toBase58()}`);

    // ── 2) 토큰 메타데이터 기록 (모자란 임대료는 함께 보낸다) ──
    await tokenMetadataInitializeWithRentTransfer(
      connection,
      operator,
      mint.publicKey,
      operator.publicKey, // 메타데이터 수정 권한
      operator, // mint 권한 서명
      product.name,
      SYMBOL,
      URI,
      [],
      { commitment: "confirmed" },
      TOKEN_2022_PROGRAM_ID,
    );
    console.log(`메타데이터 기록 — ${product.name} (${SYMBOL})`);

    // ── 3) 운영자 보관 계좌 → 동결 해제 → 발행량 전부 넣기 ──
    const treasury = await getOrCreateAssociatedTokenAccount(
      connection,
      operator,
      mint.publicKey,
      operator.publicKey,
      false,
      "confirmed",
      undefined,
      TOKEN_2022_PROGRAM_ID,
    );
    await thawAccount(connection, operator, treasury.address, mint.publicKey, operator, [], undefined, TOKEN_2022_PROGRAM_ID);
    await mintTo(connection, operator, mint.publicKey, treasury.address, operator, BigInt(product.token_supply), [], undefined, TOKEN_2022_PROGRAM_ID);
    console.log(`보관 계좌 ${treasury.address.toBase58()} 에 ${product.token_supply.toLocaleString()}개 발행`);

    Object.assign(dep, {
      operator: operator.publicKey.toBase58(),
      mint: mint.publicKey.toBase58(),
      treasury: treasury.address.toBase58(),
      decimals: DECIMALS,
      supply: product.token_supply,
      mint_signature: sig,
    });
    writeDeployment(dep);
  }

  // ── 4) BE 에 mint 주소 등록 → S-06 상품 카드 「토큰 주소」 ──
  await be("/admin/product/mint", { method: "POST", role: "operator", body: { mint: dep.mint } });
  console.log(`BE 등록 완료 — ${explorerAddr(dep.mint!)}`);
}

main().catch((e) => {
  console.error(e instanceof Error ? e.message : e);
  process.exit(1);
});
