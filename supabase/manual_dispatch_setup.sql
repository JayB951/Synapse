-- WORLD SHARDS public manual daily edition dispatch guard.
-- The Edge Function uses the service_role key; public clients receive no table access.
create table if not exists public.shard_manual_dispatches (
  dispatch_date date primary key,
  status text not null default 'dispatched'
    check (status in ('dispatched', 'failed')),
  requested_at timestamptz not null default now(),
  github_run_url text
);

alter table public.shard_manual_dispatches enable row level security;
revoke all on public.shard_manual_dispatches from anon, authenticated;
grant all on public.shard_manual_dispatches to service_role;
