-- World Shards Manual Topic Studio – forward-only schema.
-- This migration is source control only until explicitly approved and applied.
create table if not exists public.shard_topics (
  id uuid primary key default gen_random_uuid(),
  section_code text not null,
  title text not null,
  summary text not null default '',
  source_name text,
  source_url text,
  source_id text,
  deduplication_key text not null,
  source_payload jsonb not null default '{}'::jsonb,
  attribution jsonb not null default '{}'::jsonb,
  topic_metadata jsonb not null default '{}'::jsonb,
  status text not null default 'candidate'
    check (status in ('candidate','ready','in_progress','used','rejected','failed')),
  collected_at timestamptz not null default now(),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint shard_topics_deduplication_key_unique unique (deduplication_key)
);

create index if not exists shard_topics_section_status_collected_idx
  on public.shard_topics (section_code, status, collected_at desc);
create index if not exists shard_topics_source_id_idx
  on public.shard_topics (section_code, source_id);

create table if not exists public.shard_articles (
  id uuid primary key default gen_random_uuid(),
  topic_id uuid not null references public.shard_topics(id) on delete restrict,
  section_code text not null,
  version integer not null check (version > 0),
  title text not null,
  summary text not null default '',
  body text not null,
  image_url text,
  source_attribution jsonb not null default '{}'::jsonb,
  provider text,
  model text,
  generation_operation_id uuid,
  quality_status text not null default 'pending'
    check (quality_status in ('pending','passed','failed','needs_review')),
  quality_report jsonb not null default '{}'::jsonb,
  human_review_status text not null default 'pending'
    check (human_review_status in ('pending','approved','rejected')),
  human_reviewed_at timestamptz,
  human_review_note text,
  status text not null default 'draft'
    check (status in ('draft','generating','quality_failed','ready_for_review','approved','published','archived')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  published_at timestamptz,
  unique (topic_id, version)
);

create index if not exists shard_articles_topic_version_idx
  on public.shard_articles (topic_id, version desc);
create index if not exists shard_articles_section_status_idx
  on public.shard_articles (section_code, status, created_at desc);

create table if not exists public.shard_content_operations (
  id uuid primary key default gen_random_uuid(),
  operation_type text not null
    check (operation_type in ('collect_topics','generate_article','quality_check','regenerate_article','revise_article','approve_article','reject_article','publish_article')),
  section_code text not null,
  topic_id uuid references public.shard_topics(id) on delete set null,
  article_id uuid references public.shard_articles(id) on delete set null,
  status text not null default 'queued'
    check (status in ('queued','running','succeeded','failed','cancelled')),
  idempotency_key text not null unique,
  request_payload jsonb not null default '{}'::jsonb,
  result_payload jsonb not null default '{}'::jsonb,
  error_message text,
  started_at timestamptz,
  completed_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists shard_content_operations_section_created_idx
  on public.shard_content_operations (section_code, created_at desc);
create index if not exists shard_content_operations_status_created_idx
  on public.shard_content_operations (status, created_at);

-- RLS permits public read-only rendering, but all writes must go through a
-- server-side function using the service role. No browser-side write policy.
alter table public.shard_topics enable row level security;
alter table public.shard_articles enable row level security;
alter table public.shard_content_operations enable row level security;

drop policy if exists "Public can read topic library" on public.shard_topics;
create policy "Public can read topic library" on public.shard_topics
  for select to anon, authenticated using (true);

drop policy if exists "Public can read article library" on public.shard_articles;
create policy "Public can read article library" on public.shard_articles
  for select to anon, authenticated using (true);

-- Operation payloads and error details can contain internal diagnostics. Keep
-- the base table private and expose only a safe status projection to the UI.
revoke all on public.shard_content_operations from anon, authenticated;
drop policy if exists "Public can read content operation status" on public.shard_content_operations;

create or replace view public.shard_content_operation_status
with (security_invoker = false) as
select id, operation_type, section_code, topic_id, article_id, status,
       started_at, completed_at, created_at, updated_at
from public.shard_content_operations;

grant select on public.shard_topics to anon, authenticated;
grant select on public.shard_articles to anon, authenticated;
grant select on public.shard_content_operation_status to anon, authenticated;
grant all on public.shard_topics to service_role;
grant all on public.shard_articles to service_role;
grant all on public.shard_content_operations to service_role;

comment on table public.shard_topics is 'Manually collected, section-scoped source topics. Does not represent a daily edition.';
comment on table public.shard_articles is 'Versioned articles generated manually from saved topics.';
comment on table public.shard_content_operations is 'Durable state for explicitly requested topic collection and article operations.';

-- Public-safe, aggregated AI usage only. Never expose raw telemetry rows,
-- operation IDs, error details, prompts or generated content to the browser.
create or replace view public.shard_ai_usage_public_summary
with (security_invoker = false) as
select edition_date, section_code, provider, model,
       count(*)::bigint as api_calls,
       coalesce(sum(input_tokens), 0)::bigint as input_tokens,
       coalesce(sum(output_tokens), 0)::bigint as output_tokens,
       coalesce(sum(total_tokens), 0)::bigint as total_tokens,
       count(*) filter (where total_tokens is null)::bigint as unknown_usage_calls,
       count(*) filter (where total_tokens is not null and tokens_estimated)::bigint as estimated_calls
from public.shard_ai_usage_events
group by edition_date, section_code, provider, model;

grant select on public.shard_ai_usage_public_summary to anon, authenticated;
