/**
 * 누구나 대조 — SV-07 (npm run verify -- 2026-11)
 *
 * 운영자 키 없이 돌아간다. BE 와 체인 중 어느 쪽도 믿지 않고 세 값을 맞춰 본다.
 *
 *   ① 원본 파일을 내려받아 이 컴퓨터에서 SHA-256 계산
 *   ② BE 기록의 tx 서명으로 체인에서 트랜잭션을 직접 읽어 Memo 명령 본문 확인
 *   ③ 파일 지문 == Memo 지문 == BE 지문, 파일 안 머클 루트 == Memo 루트 인지
 *   ④ 그 트랜잭션이 finalized(되돌릴 수 없는 단계)이고 실패하지 않았는지
 *   ⑤ 운영자 주소가 서명했는지 — 같은 Memo 본문은 누구나 보낼 수 있으므로 「누가」를 따로 확인한다.
 *      운영자 주소는 공개 배포 기록(deployments/devnet.json) 또는 환경 변수 COLDSHIFT_OPERATOR 에서 얻는다.
 *
 * 하나라도 다르면 종료 코드 1.
 */

import { be, beBytes, explorerTx, parseMemo, readMemoTx, readPublicDeployment, sha256Hex } from "./lib.ts";

interface RecordView {
  month: string;
  version: number;
  original_hash: string;
  original_url: string;
  baseline_merkle_root: string;
  tx_signature: string | null;
}

function line(ok: boolean, label: string, detail = "") {
  console.log(`${ok ? "일치" : "불일치"}  ${label}${detail ? `  ${detail}` : ""}`);
  return ok;
}

async function main() {
  const month = process.argv[2];
  if (!month) throw new Error("사용법: npm run verify -- YYYY-MM");

  const rec = await be<RecordView>(`/records/${month}`);
  if (!rec.tx_signature) throw new Error(`${month} 정산은 아직 체인에 기록되지 않았습니다`);

  // ① 원본 파일 지문 + 파일 안 머클 루트
  const bytes = await beBytes(rec.original_url);
  const fileHash = sha256Hex(bytes);
  const original = JSON.parse(bytes.toString("utf-8"));
  const fileRoot: string = original?.baseline?.input_merkle_root;

  // ② 체인에서 직접 읽기 (finalized 기준, Memo 명령 본문)
  const tx = await readMemoTx(rec.tx_signature);
  if (!tx) throw new Error("체인에서 트랜잭션을 찾지 못했습니다 (아직 finalized 전이거나 잘못된 서명)");
  const memo = tx.memos.map(parseMemo).find((m) => m !== null) ?? null;
  if (!memo) throw new Error("트랜잭션에 COLDSHIFT 정산 Memo 가 없습니다");
  const operator = process.env.COLDSHIFT_OPERATOR ?? readPublicDeployment()?.operator;
  if (!operator) throw new Error("운영자 주소를 모릅니다 — deployments/devnet.json 또는 COLDSHIFT_OPERATOR 를 확인하세요");

  // ③ · ④ 대조
  const results = [
    line(fileHash === rec.original_hash, "원본 파일 지문 = BE 기록", fileHash),
    line(memo.originalHash === fileHash, "체인 Memo 지문 = 원본 파일 지문"),
    line(memo.merkleRoot === fileRoot && fileRoot === rec.baseline_merkle_root, "체인 Memo 루트 = 파일 · BE 루트", fileRoot),
    line(memo.month === month && memo.version === rec.version, "월 · 버전", `${memo.month} v${memo.version}`),
    line(!tx.failed, "finalized · 실패 없음", `slot ${tx.slot}`),
    line(tx.signers.includes(operator), "운영자 서명", operator),
  ];
  console.log(explorerTx(rec.tx_signature));
  if (results.some((r) => !r)) process.exit(1);
}

main().catch((e) => {
  console.error(e instanceof Error ? e.message : e);
  process.exit(1);
});
