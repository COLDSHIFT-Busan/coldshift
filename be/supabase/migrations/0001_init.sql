-- ════════════════════════════════════════════════════════════════════
-- COLDSHIFT 초기 스키마 (Supabase · PostgreSQL)
--
-- BE 명세서 v0.1 「03 데이터 모델」 · 「05 DB 설계 규칙」을 그대로 옮긴다.
--   · 시각       timestamptz + 15분 슬롯 번호(0~95)
--   · 금액       numeric — 실수형 금지
--   · 불변 기록  settlements · audit_log 는 추가만 허용 (트리거로 수정 · 삭제 차단, 정정은 새 버전)
--   · 유연 구조  순서표 항목 · 조정 사유 · 예측 근거는 jsonb
--   · 원본 파일  Storage 에 두고 DB 에는 경로 + SHA-256 만
--   · 접근 제어  RLS — 투자자는 자기 지갑 행만, 터미널 담당자는 자기 터미널만
--   · 개인정보   지갑 주소와 모의 본인 확인 결과만. 실명 등은 저장하지 않는다
-- ════════════════════════════════════════════════════════════════════

-- ── 역할 판별 함수 ──────────────────────────────────────────────────
-- JWT app_metadata 에 role · wallet · terminal_id 를 넣는다고 가정 (Supabase Auth 연동 단계)
create or replace function public.jwt_role() returns text language sql stable as $$
  select coalesce(auth.jwt() -> 'app_metadata' ->> 'role', 'public')
$$;
create or replace function public.jwt_wallet() returns text language sql stable as $$
  select auth.jwt() -> 'app_metadata' ->> 'wallet'
$$;
create or replace function public.jwt_terminal() returns text language sql stable as $$
  select auth.jwt() -> 'app_metadata' ->> 'terminal_id'
$$;

-- ── 추가 전용 강제 트리거 ───────────────────────────────────────────
create or replace function public.forbid_update_delete() returns trigger language plpgsql as $$
begin
  raise exception '% 는 추가만 허용됩니다. 정정은 새 버전으로 기록하세요', tg_table_name;
end $$;

-- ════════════════════════════════════════════════════════════════════
-- 터미널 · 예측 · 순서표
-- ════════════════════════════════════════════════════════════════════

create table public.terminals (
  terminal_id     text primary key,
  name            text not null,
  plug_count      integer not null check (plug_count > 0),
  contract_kw     numeric(12,3) not null,
  created_at      timestamptz not null default now()
);

create table public.tariffs (
  tariff_id          bigserial primary key,
  effective_from     date not null,
  band_by_slot       text[] not null check (array_length(band_by_slot, 1) = 96),
  energy_won_per_kwh jsonb not null,                -- {"off_peak": 95, "mid": 145, "peak": 210}
  demand_won_per_kw  numeric(12,2) not null,
  peak_start_hour    smallint not null,
  peak_end_hour      smallint not null,
  assumed            boolean not null default true,
  source_note        text not null,
  created_at         timestamptz not null default now()
);

create table public.vessels (
  terminal_id     text not null references public.terminals,
  vessel_id       text not null,
  service_date    date not null,
  berth           text not null,
  schedule_eta    timestamptz not null,
  predicted_eta   timestamptz,
  eta_low         timestamptz,
  eta_high        timestamptz,
  factors         jsonb not null default '[]',      -- 예측 근거 상위 3개
  actual_berth_at timestamptz,
  primary key (terminal_id, vessel_id, service_date)
);

create table public.reefers (
  reefer_id       text not null,
  terminal_id     text not null references public.terminals,
  service_date    date not null,
  vessel_id       text not null,
  cargo_class     text not null check (cargo_class in ('frozen', 'chilled', 'tropical')),
  set_temp_c      numeric(5,2) not null,
  tolerance_c     numeric(5,2) not null check (tolerance_c > 0),
  sensitive       boolean not null,
  block           text not null,
  primary key (terminal_id, service_date, reefer_id)
);

create table public.meter_15m (
  terminal_id     text not null references public.terminals,
  at              timestamptz not null,
  slot            smallint not null check (slot between 0 and 95),
  kw              numeric(12,3) not null,
  source          text not null check (source in ('simulation', 'meter')),
  primary key (terminal_id, at, source)
);

create table public.forecasts (
  terminal_id         text not null references public.terminals,
  service_date        date not null,
  created_at          timestamptz not null default now(),
  load_curve          numeric(12,3)[] not null check (array_length(load_curve, 1) = 96),
  baseline_curve      numeric(12,3)[] not null check (array_length(baseline_curve, 1) = 96),
  baseline_input_hash char(64) not null,
  peak_risk           boolean not null,
  peak_slot           smallint not null,
  model_version       text not null,
  primary key (terminal_id, service_date, created_at)
);

create table public.schedules (
  schedule_id     text primary key,
  terminal_id     text not null references public.terminals,
  service_date    date not null,
  version         integer not null,
  status          text not null check (status in ('recommended', 'approved', 'rejected', 'superseded')),
  trigger         text not null check (trigger in ('daily', 'recalc', 'modify')),
  method          text not null check (method in ('milp', 'rule')),
  supersedes      text references public.schedules,
  fixed_until     smallint,
  items           jsonb not null,   -- [{reefer_id, arrival_slot, plug_slot, delay_minutes, precool}]
  charge          jsonb not null,   -- [{truck_id, slot}]
  reasons         jsonb not null,   -- [{target_id, action, constraint, shifted_kw, saved_won}]
  expected_curve  numeric(12,3)[] not null check (array_length(expected_curve, 1) = 96),
  summary         jsonb not null,
  changed_ids     text[] not null default '{}',
  created_at      timestamptz not null default now(),
  unique (terminal_id, service_date, version)
);

-- 순서표는 상태(status) 전이만 허용 — 내용(items 등)은 바꿀 수 없다
create or replace function public.schedules_status_only() returns trigger language plpgsql as $$
begin
  if (new.items, new.charge, new.reasons, new.expected_curve, new.version)
     is distinct from (old.items, old.charge, old.reasons, old.expected_curve, old.version) then
    raise exception '순서표 내용은 바꿀 수 없습니다. 새 버전을 만드세요';
  end if;
  return new;
end $$;
create trigger schedules_status_only before update on public.schedules
  for each row execute function public.schedules_status_only();
create trigger schedules_no_delete before delete on public.schedules
  for each row execute function public.forbid_update_delete();

create table public.audit_log (
  id              bigserial primary key,
  at              timestamptz not null default now(),
  actor           text not null,
  action          text not null,
  target          text not null,
  before          jsonb,
  after           jsonb
);
create trigger audit_log_append_only before update or delete on public.audit_log
  for each row execute function public.forbid_update_delete();

-- ════════════════════════════════════════════════════════════════════
-- 정산 · 상품 · 보유 · 배분
-- ════════════════════════════════════════════════════════════════════

create table public.settlements (
  month            char(7) not null,             -- YYYY-MM
  version          integer not null,
  baseline_kwh     numeric(14,1) not null,
  actual_kwh       numeric(14,1) not null,
  saving           jsonb not null,               -- 분해 금액 (원, 정수)
  allocation       jsonb not null,
  total_saving_won numeric(16,0) not null,
  investor_won     numeric(16,0) not null,
  original_path    text not null,                -- Storage 경로
  original_hash    char(64) not null,
  created_at       timestamptz not null default now(),
  primary key (month, version)
);
create trigger settlements_append_only before update or delete on public.settlements
  for each row execute function public.forbid_update_delete();

-- 확정 · tx 서명은 별도 추가 전용 테이블로 남긴다 (settlements 행은 고치지 않는다)
create table public.settlement_events (
  id              bigserial primary key,
  month           char(7) not null,
  version         integer not null,
  kind            text not null check (kind in ('confirmed', 'tx_recorded')),
  tx_signature    text,
  at              timestamptz not null default now(),
  foreign key (month, version) references public.settlements
);
create trigger settlement_events_append_only before update or delete on public.settlement_events
  for each row execute function public.forbid_update_delete();

create table public.products (
  product_id      text primary key,
  name            text not null,
  mint            text unique,
  token_supply    integer not null,
  token_price_won numeric(14,0) not null,
  contract_url    text,
  methodology_url text
);

create table public.investors (
  wallet          text primary key,
  kyc_verified    boolean not null default false,
  kyc_at          timestamptz,
  frozen          boolean not null default false
);

create table public.holdings (
  wallet          text not null references public.investors,
  product_id      text not null references public.products,
  tokens          integer not null default 0 check (tokens >= 0),
  invested_won    numeric(16,0) not null default 0,
  primary key (wallet, product_id)
);

create table public.subscriptions (
  subscription_id text primary key,
  wallet          text not null,
  product_id      text not null references public.products,
  quantity        integer not null check (quantity > 0),
  amount_won      numeric(16,0) not null,
  status          text not null check (status in ('allocated', 'rejected')),
  reason          text,
  at              timestamptz not null default now()
);

create table public.distributions (
  month              char(7) not null,
  settlement_version integer not null,
  wallet             text not null,
  tokens_held        integer not null,
  amount_won         numeric(16,0) not null,
  tx_signature       text,
  primary key (month, settlement_version, wallet),
  foreign key (month, settlement_version) references public.settlements (month, version)
);

-- ════════════════════════════════════════════════════════════════════
-- 행 수준 보안 (RLS)
-- 서버(service_role)는 RLS 를 우회한다. 아래 정책은 브라우저가 Supabase 를 직접 읽는 경우에 대비한 것.
-- ════════════════════════════════════════════════════════════════════

alter table public.holdings      enable row level security;
alter table public.distributions enable row level security;
alter table public.subscriptions enable row level security;
alter table public.investors     enable row level security;
alter table public.schedules     enable row level security;
alter table public.forecasts     enable row level security;
alter table public.settlements   enable row level security;

-- 투자자: 자기 지갑 행만
create policy holdings_own      on public.holdings      for select using (wallet = public.jwt_wallet() or public.jwt_role() = 'operator');
create policy distributions_own on public.distributions for select using (wallet = public.jwt_wallet() or public.jwt_role() = 'operator');
create policy subscriptions_own on public.subscriptions for select using (wallet = public.jwt_wallet() or public.jwt_role() = 'operator');
create policy investors_own     on public.investors     for select using (wallet = public.jwt_wallet() or public.jwt_role() = 'operator');

-- 터미널 담당자: 자기 터미널만
create policy schedules_terminal on public.schedules for select
  using (terminal_id = public.jwt_terminal() or public.jwt_role() = 'operator');
create policy forecasts_terminal on public.forecasts for select
  using (terminal_id = public.jwt_terminal() or public.jwt_role() = 'operator');

-- 정산: 운영사 · 투자자 조회. 해시 대조용 공개 정보는 아래 뷰로 누구나
create policy settlements_read on public.settlements for select
  using (public.jwt_role() in ('operator', 'investor'));

create view public.public_records as
  select s.month, s.version, s.original_hash, s.original_path,
         (select e.tx_signature from public.settlement_events e
           where e.month = s.month and e.version = s.version and e.kind = 'tx_recorded'
           order by e.at desc limit 1) as tx_signature
    from public.settlements s
   where exists (select 1 from public.settlement_events e
                  where e.month = s.month and e.version = s.version and e.kind = 'confirmed');
grant select on public.public_records to anon, authenticated;
