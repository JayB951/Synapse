-- Database objects for the manually triggered WORLD SHARDS partial emergency publish.
create table if not exists public.shard_ai_quota_status (
  edition_date date primary key,
  groq_exhausted boolean not null default false,
  gemini_exhausted boolean not null default false,
  cloudflare_exhausted boolean not null default false,
  details jsonb not null default '{}'::jsonb,
  updated_at timestamptz not null default now()
);
alter table public.shard_ai_quota_status enable row level security;
revoke all on public.shard_ai_quota_status from anon, authenticated;

create table if not exists public.shard_partial_publish_requests (
  edition_date date primary key,
  status text not null default 'requested'
    check (status in ('requested','processing','published','failed')),
  completed_count integer not null default 0 check (completed_count >= 0),
  expected_count integer not null default 19 check (expected_count > 0),
  requested_at timestamptz not null default now(),
  published_at timestamptz,
  github_run_id text,
  error_message text
);
alter table public.shard_partial_publish_requests enable row level security;
revoke all on public.shard_partial_publish_requests from anon, authenticated;


-- Keep existing installations aligned with the new date-specific edition size.
alter table public.shard_partial_publish_requests alter column expected_count set default 19;
