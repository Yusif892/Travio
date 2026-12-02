-- 0003_feedback_idempotency.sql
-- Owner: Person 2 (feedback idempotency) with Person 5 (persistence).
--
-- Durable feedback replay cache. The API idempotency store used to be
-- process-local (in-memory); when PostgreSQL is configured this table backs the
-- feedback idempotency cache so replays work across API workers and restarts.

create table feedback_idempotency_keys (
  cache_key   text primary key,
  result      jsonb not null,
  expires_at  timestamptz not null,
  created_at  timestamptz not null default now()
);

create index feedback_idempotency_keys_expires_at_idx
  on feedback_idempotency_keys (expires_at);
