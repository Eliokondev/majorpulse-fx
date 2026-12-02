-- Round-7 SMC signals table (Postgres / Supabase). Not applied anywhere yet: the site is
-- static (GitHub Pages) and no round-7 cell has passed the gates. One row per payload;
-- status transitions are appended to smc_signal_events by the paper tracker.
create table if not exists smc_signals (
  signal_id            text primary key,
  created_at           timestamptz not null default now(),
  timestamp_est        timestamptz not null,
  symbol               text not null check (symbol in ('EURUSD','GBPUSD','USDJPY','GBPJPY','AUDUSD','XAUUSD','US500','NAS100')),
  model                text not null,
  session              text not null,
  direction            text not null check (direction in ('LONG','SHORT')),
  order_type           text not null default 'LIMIT',
  entry_price          numeric not null,
  stop_loss            numeric not null,
  take_profit_1        numeric not null,
  take_profit_primary  numeric not null,
  risk_reward_ratio    numeric not null,
  status               text not null default 'PENDING_LIMIT'
                       check (status in ('PENDING_LIMIT','ACTIVE','TP_HIT','SL_HIT','BE_HIT','CANCELLED','EXPIRED')),
  invalidation_rule    text not null,
  confluence_tags      text[] not null default '{}',
  chart_annotations    jsonb not null default '{}',
  research_cell        text not null,          -- model|gen|tf|tp|killzone|smt that approved it
  check ((direction = 'LONG'  and stop_loss < entry_price and entry_price < take_profit_primary) or
         (direction = 'SHORT' and stop_loss > entry_price and entry_price > take_profit_primary))
);
create index if not exists smc_signals_symbol_time on smc_signals (symbol, timestamp_est desc);

create table if not exists smc_signal_events (
  id          bigserial primary key,
  signal_id   text not null references smc_signals (signal_id) on delete cascade,
  at          timestamptz not null default now(),
  status      text not null,
  price       numeric,
  r_multiple  numeric
);
