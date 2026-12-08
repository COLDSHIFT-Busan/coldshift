-- ════════════════════════════════════════════════════════════════════
-- COLDSHIFT 0002 — 해시 사슬 · 머클 루트
--
--   · audit_log    줄마다 prev_hash(직전 줄 hash) · hash(이 줄 내용 + prev_hash) 를 남긴다.
--                  추가 전용 트리거(0001)는 고치기 · 지우기를 막고,
--                  해시 사슬은 DB 관리자가 트리거를 끄고 고쳐도 그 자리부터 어긋나 드러나게 한다.
--   · settlements  baseline_merkle_root — 일별 기준선 입력 해시의 머클 루트 (체인 Memo 에 함께 기록)
--                  prev_hash           — 바로 앞에 만든 정산 원본 해시 (정산끼리 사슬)
--
-- 해시 계산은 BE(be/app/store.py · be/app/services/settlement.py)가 하고, DB 는 받은 값을 저장만 한다.
-- 0001 로 이미 쌓인 줄은 사슬 밖이라 두 열이 비어 있을 수 있다.
-- ════════════════════════════════════════════════════════════════════

alter table public.audit_log
  add column prev_hash char(64),
  add column hash      char(64);

-- 같은 해시가 두 줄에 있으면 사슬이 갈라진 것 — 막는다
create unique index audit_log_hash_key on public.audit_log (hash) where hash is not null;

alter table public.settlements
  add column baseline_merkle_root char(64),
  add column prev_hash            char(64);
