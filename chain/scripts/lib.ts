/**
 * chain 스크립트 공용 모듈 — 연결 · 키 · 배포 기록 · BE 호출 · Memo 형식.
 *
 * 실행: Node 23.6+ 는 .ts 를 타입만 지우고 바로 돌린다(빌드 없음). 그래서 enum · namespace 같은
 *       「지울 수 없는」 TS 문법은 쓰지 않는다.
 *
 * 파일
 *   .keys/operator-keypair.json   운영자 키(발행 · 동결 권한 · Memo 서명). .gitignore 의 *-keypair.json 로 제외
 *   deployments/devnet.json       mint 주소 · Memo tx 서명 같은 「공개값」만. 레포에 올려 누구나 대조하게 한다
 */

import { createHash } from "node:crypto";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { MEMO_PROGRAM_ID } from "@solana/spl-memo";
import { Connection, Keypair, LAMPORTS_PER_SOL, PublicKey, clusterApiUrl } from "@solana/web3.js";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");

/** RPC — 기본 Devnet 공개 노드. 막히면 SOLANA_RPC 로 바꾼다 */
export const RPC_URL = process.env.SOLANA_RPC ?? clusterApiUrl("devnet");
/** BE 주소 — 운영자 권한 호출(mint 등록 · tx 서명 등록)에 쓴다 */
export const API_URL = (process.env.COLDSHIFT_API ?? "http://localhost:8000").replace(/\/$/, "");
export const CLUSTER = "devnet";

export const connection = new Connection(RPC_URL, "confirmed");

// ──────────────────────────────────────────────────────────────────────
// 키
// ──────────────────────────────────────────────────────────────────────

/** 이름별 키를 읽고, 없으면 새로 만들어 저장한다. 파일 내용(비밀키)은 화면에 찍지 않는다. */
export function loadOrCreateKey(name: string): Keypair {
  const dir = join(ROOT, ".keys");
  const path = join(dir, `${name}-keypair.json`);
  if (existsSync(path)) {
    return Keypair.fromSecretKey(Uint8Array.from(JSON.parse(readFileSync(path, "utf-8"))));
  }
  mkdirSync(dir, { recursive: true });
  const kp = Keypair.generate();
  writeFileSync(path, JSON.stringify(Array.from(kp.secretKey)), { mode: 0o600 });
  console.log(`새 ${name} 키 생성 — 공개키 ${kp.publicKey.toBase58()} (비밀키는 .keys/ 에만 저장)`);
  return kp;
}

/**
 * 수수료용 SOL 이 모자라면 Devnet 에어드롭을 받는다.
 * 공개 노드는 에어드롭 한도가 자주 막힌다 — 실패하면 웹 faucet 안내를 띄우고 멈춘다.
 */
export async function ensureSol(pubkey: PublicKey, minSol = 0.5): Promise<void> {
  const bal = await connection.getBalance(pubkey);
  if (bal >= minSol * LAMPORTS_PER_SOL) return;
  console.log(`잔액 ${(bal / LAMPORTS_PER_SOL).toFixed(3)} SOL — 에어드롭 요청`);
  try {
    const sig = await connection.requestAirdrop(pubkey, 1 * LAMPORTS_PER_SOL);
    const bh = await connection.getLatestBlockhash();
    await connection.confirmTransaction({ signature: sig, ...bh }, "confirmed");
    console.log("에어드롭 1 SOL 완료");
  } catch (e) {
    throw new Error(
      `에어드롭 실패 (${(e as Error).message}). https://faucet.solana.com 에서 ${pubkey.toBase58()} 로 Devnet SOL 을 받은 뒤 다시 실행하세요.`,
    );
  }
}

// ──────────────────────────────────────────────────────────────────────
// 배포 기록 — 공개값만
// ──────────────────────────────────────────────────────────────────────

/** Memo 로 남긴 정산 지문 한 건 */
export interface MemoRecord {
  month: string;
  version: number;
  original_hash: string;
  merkle_root: string;
  memo: string;
  signature: string;
  slot: number;
  /** 체인이 되돌릴 수 없게 굳힌(finalized) 것을 확인한 시각 */
  finalized_at: string;
}

export interface Deployment {
  cluster: string;
  operator: string;
  mint?: string;
  treasury?: string;
  decimals?: number;
  supply?: number;
  mint_signature?: string;
  memos: MemoRecord[];
}

const DEPLOY_PATH = join(ROOT, "deployments", `${CLUSTER}.json`);

export function readDeployment(operator: PublicKey): Deployment {
  if (!existsSync(DEPLOY_PATH)) return { cluster: CLUSTER, operator: operator.toBase58(), memos: [] };
  return JSON.parse(readFileSync(DEPLOY_PATH, "utf-8")) as Deployment;
}

export function writeDeployment(d: Deployment): void {
  mkdirSync(dirname(DEPLOY_PATH), { recursive: true });
  writeFileSync(DEPLOY_PATH, JSON.stringify(d, null, 2) + "\n");
}

// ──────────────────────────────────────────────────────────────────────
// BE 호출
// ──────────────────────────────────────────────────────────────────────

/**
 * BE 호출. role 을 주면 시연용 모의 인증 머리글(X-Role)을 붙인다.
 * 실인증 연동 뒤에는 운영자 토큰으로 바꾼다.
 */
export async function be<T>(path: string, init: { method?: string; body?: unknown; role?: string } = {}): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, {
    method: init.method ?? "GET",
    headers: {
      "Content-Type": "application/json",
      ...(init.role ? { "X-Role": init.role } : {}),
    },
    body: init.body === undefined ? undefined : JSON.stringify(init.body),
  });
  if (!res.ok) throw new Error(`BE ${init.method ?? "GET"} ${path} → ${res.status} ${await res.text()}`);
  return (await res.json()) as T;
}

/** 원본 파일 바이트 그대로 */
export async function beBytes(path: string): Promise<Buffer> {
  const res = await fetch(`${API_URL}${path}`);
  if (!res.ok) throw new Error(`BE GET ${path} → ${res.status}`);
  return Buffer.from(await res.arrayBuffer());
}

export const sha256Hex = (b: Buffer | string) => createHash("sha256").update(b).digest("hex");

// ──────────────────────────────────────────────────────────────────────
// Memo 형식 — chain/README.md 「Memo 에 올리는 값」과 같아야 한다
// ──────────────────────────────────────────────────────────────────────

export const MEMO_PREFIX = "coldshift:settlement";

export function buildMemo(month: string, version: number, originalHash: string, merkleRoot: string): string {
  return `${MEMO_PREFIX}:${month}:v${version}:${originalHash}:${merkleRoot}`;
}

/** Memo 문자열 → 각 값. 형식이 다르면 null */
export function parseMemo(memo: string): { month: string; version: number; originalHash: string; merkleRoot: string } | null {
  const m = memo.match(/^coldshift:settlement:(\d{4}-\d{2}):v(\d+):([0-9a-f]{64}):([0-9a-f]{64})$/);
  return m ? { month: m[1], version: Number(m[2]), originalHash: m[3], merkleRoot: m[4] } : null;
}

/**
 * Memo 프로그램 주소 — 이 주소로 보낸 명령만 Memo 로 인정한다.
 *   spl-memo 라이브러리 기본값 + 널리 쓰이는 Memo v2 · v1 주소
 */
export const MEMO_PROGRAMS = new Set([
  MEMO_PROGRAM_ID.toBase58(),
  "MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr",
  "Memo1UhkJRfHyvLMcVucJwxXeuD728EqVDDwQDxFMNo",
]);

/** 체인에서 읽은 Memo 트랜잭션 — 대조에 쓰는 값만 */
export interface MemoTx {
  slot: number;
  failed: boolean;
  /** 트랜잭션에 서명한 주소 (서명 필수 계정) */
  signers: string[];
  /** 최상위 명령 중 Memo 프로그램으로 보낸 본문 */
  memos: string[];
}

/**
 * finalized 트랜잭션을 읽어 서명자 · Memo 본문을 꺼낸다. 없으면 null.
 *
 * 로그 문자열이 아니라 명령(instruction) 자체를 본다 — 프로그램 주소가 Memo 인 명령의 데이터만 본문으로 인정한다.
 * 로그는 다른 프로그램이 같은 모양의 문장을 찍어 흉내 낼 수 있기 때문이다.
 * 같은 본문을 누구나 보낼 수 있으므로, 「누가 보냈는가」(서명자)는 호출하는 쪽이 운영자 주소와 맞춰 본다.
 */
export async function readMemoTx(signature: string): Promise<MemoTx | null> {
  const tx = await connection.getTransaction(signature, { commitment: "finalized", maxSupportedTransactionVersion: 0 });
  if (!tx) return null;
  const msg = tx.transaction.message;
  const keys = msg.staticAccountKeys.map((k) => k.toBase58());
  const signers = keys.slice(0, msg.header.numRequiredSignatures);
  const memos = msg.compiledInstructions
    .filter((ix) => MEMO_PROGRAMS.has(keys[ix.programIdIndex] ?? ""))
    .map((ix) => Buffer.from(ix.data).toString("utf-8"));
  return { slot: tx.slot, failed: !!tx.meta?.err, signers, memos };
}

/** 공개 배포 기록만 읽는다(운영자 키 불필요) — 누구나 대조할 때 운영자 주소 · mint 를 여기서 얻는다 */
export function readPublicDeployment(): Deployment | null {
  return existsSync(DEPLOY_PATH) ? (JSON.parse(readFileSync(DEPLOY_PATH, "utf-8")) as Deployment) : null;
}

export const explorerTx = (sig: string) => `https://explorer.solana.com/tx/${sig}?cluster=${CLUSTER}`;
export const explorerAddr = (addr: string) => `https://explorer.solana.com/address/${addr}?cluster=${CLUSTER}`;

/** 문자열이 솔라나 공개키(32바이트 base58)인지 — 가상 투자자(DEMO-…)는 걸러진다 */
export function asPublicKey(s: string): PublicKey | null {
  try {
    const pk = new PublicKey(s);
    return pk.toBase58() === s ? pk : null;
  } catch {
    return null;
  }
}
