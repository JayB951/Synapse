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


-- Atomic cross-run AI budget reservations. This closes the race between two
-- manually started workflows that both read the same remaining quota.
create table if not exists public.shard_ai_budget_reservations (
  id uuid primary key default gen_random_uuid(),
  operation_id uuid not null,
  provider text not null,
  edition_date date not null,
  section_code text not null,
  reserved_tokens integer not null check (reserved_tokens > 0),
  status text not null default 'active' check (status in ('active','released','expired')),
  created_at timestamptz not null default now(),
  expires_at timestamptz not null default (now() + interval '15 minutes'),
  released_at timestamptz,
  unique (operation_id, provider)
);

create index if not exists shard_ai_budget_reservations_active_idx
  on public.shard_ai_budget_reservations (provider, edition_date, expires_at)
  where status = 'active';

alter table public.shard_ai_budget_reservations enable row level security;
revoke all on public.shard_ai_budget_reservations from anon, authenticated;
grant all on public.shard_ai_budget_reservations to service_role;

create or replace function public.reserve_shard_ai_budget(
  p_provider text,
  p_edition_date date,
  p_section_code text,
  p_operation_id uuid,
  p_requested_tokens integer,
  p_daily_budget integer,
  p_agora_share numeric default 0.35,
  p_research_share numeric default 0.25,
  p_agora_floor numeric default 0.15,
  p_research_floor numeric default 0.08,
  p_unknown_usage_reserve integer default 1500
) returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_bucket text;
  v_agora_used bigint := 0;
  v_research_used bigint := 0;
  v_general_used bigint := 0;
  v_total_used bigint := 0;
  v_bucket_used bigint := 0;
  v_share numeric;
  v_base_remaining bigint;
  v_total_remaining bigint;
  v_agora_floor_remaining bigint;
  v_research_floor_remaining bigint;
  v_protected bigint;
  v_accessible bigint;
begin
  if p_provider not in ('gemini','cloudflare','groq')
     or p_requested_tokens <= 0 or p_daily_budget <= 0
     or p_agora_share < 0 or p_research_share < 0
     or p_agora_share + p_research_share >= 1
     or p_agora_floor < 0 or p_research_floor < 0
     or p_agora_floor + p_research_floor >= 1
     or p_unknown_usage_reserve < 0 then
    raise exception 'Invalid AI budget reservation arguments';
  end if;

  perform pg_advisory_xact_lock(hashtext(p_provider || ':' || p_edition_date::text));

  update public.shard_ai_budget_reservations
     set status = 'expired'
   where provider = p_provider and edition_date = p_edition_date
     and status = 'active' and expires_at <= now();

  select coalesce(sum(coalesce(total_tokens,0) + coalesce(unknown_usage_calls,0) * p_unknown_usage_reserve),0)
    into v_agora_used
    from public.shard_ai_usage_daily_summary
   where provider = p_provider and edition_date = p_edition_date
     and section_code like 'agora\_%' escape '\';

  select coalesce(sum(coalesce(total_tokens,0) + coalesce(unknown_usage_calls,0) * p_unknown_usage_reserve),0)
    into v_research_used
    from public.shard_ai_usage_daily_summary
   where provider = p_provider and edition_date = p_edition_date
     and section_code = 'research_frontier';

  select coalesce(sum(coalesce(total_tokens,0) + coalesce(unknown_usage_calls,0) * p_unknown_usage_reserve),0)
    into v_general_used
    from public.shard_ai_usage_daily_summary
   where provider = p_provider and edition_date = p_edition_date
     and section_code not like 'agora\_%' escape '\'
     and section_code <> 'research_frontier';

  select
    v_agora_used + coalesce(sum(reserved_tokens) filter (where section_code like 'agora\_%' escape '\'),0),
    v_research_used + coalesce(sum(reserved_tokens) filter (where section_code = 'research_frontier'),0),
    v_general_used + coalesce(sum(reserved_tokens) filter (where section_code not like 'agora\_%' escape '\' and section_code <> 'research_frontier'),0)
  into v_agora_used, v_research_used, v_general_used
  from public.shard_ai_budget_reservations
  where provider = p_provider and edition_date = p_edition_date
    and status = 'active' and expires_at > now()
    and operation_id <> p_operation_id;

  v_total_used := v_agora_used + v_research_used + v_general_used;
  if p_section_code like 'agora\_%' escape '\' then
    v_bucket := 'agora';
    v_bucket_used := v_agora_used;
    v_share := p_agora_share;
    v_protected := 0;
  elsif p_section_code = 'research_frontier' then
    v_bucket := 'research';
    v_bucket_used := v_research_used;
    v_share := p_research_share;
    v_protected := greatest(0, floor(p_daily_budget * p_agora_floor) - v_agora_used);
  else
    v_bucket := 'general';
    v_bucket_used := v_general_used;
    v_share := 1 - p_agora_share - p_research_share;
    v_protected := greatest(0, floor(p_daily_budget * p_agora_floor) - v_agora_used)
                 + greatest(0, floor(p_daily_budget * p_research_floor) - v_research_used);
  end if;

  v_total_remaining := greatest(0, p_daily_budget - v_total_used);
  v_base_remaining := greatest(0, floor(p_daily_budget * v_share) - v_bucket_used);
  v_accessible := least(v_total_remaining, greatest(v_base_remaining, v_total_remaining - v_protected));

  if v_accessible < p_requested_tokens then
    return jsonb_build_object(
      'allowed', false, 'bucket', v_bucket, 'remaining', v_accessible,
      'total_remaining', v_total_remaining, 'protected_reserve_remaining', v_protected,
      'reason', 'A közös szolgáltatói keretből jelenleg nem áll rendelkezésre elegendő szabad kapacitás.'
    );
  end if;

  insert into public.shard_ai_budget_reservations
    (operation_id, provider, edition_date, section_code, reserved_tokens, status, expires_at)
  values
    (p_operation_id, p_provider, p_edition_date, p_section_code, p_requested_tokens, 'active', now() + interval '15 minutes')
  on conflict (operation_id, provider) do update
    set edition_date = excluded.edition_date,
        section_code = excluded.section_code,
        reserved_tokens = excluded.reserved_tokens,
        status = 'active',
        created_at = now(),
        expires_at = now() + interval '15 minutes',
        released_at = null;

  return jsonb_build_object(
    'allowed', true, 'bucket', v_bucket, 'remaining', v_accessible - p_requested_tokens,
    'total_remaining', v_total_remaining, 'reserved_tokens', p_requested_tokens,
    'protected_reserve_remaining', v_protected
  );
end;
$$;

create or replace function public.release_shard_ai_budget_reservation(
  p_provider text,
  p_operation_id uuid
) returns boolean
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_released integer;
begin
  -- Keep the reservation until telemetry confirms that the provider attempt
  -- was recorded. A missing telemetry write expires safely after 15 minutes.
  update public.shard_ai_budget_reservations r
     set status = 'released', released_at = now()
   where r.provider = p_provider
     and r.operation_id = p_operation_id
     and r.status = 'active'
     and exists (
       select 1 from public.shard_ai_usage_events e
        where e.provider = p_provider
          and e.operation = 'manual_article_generation:' || p_operation_id::text
          and e.created_at >= r.created_at
     );
  get diagnostics v_released = row_count;
  return v_released > 0;
end;
$$;

revoke all on function public.reserve_shard_ai_budget(text,date,text,uuid,integer,integer,numeric,numeric,numeric,numeric,integer) from public, anon, authenticated;
revoke all on function public.release_shard_ai_budget_reservation(text,uuid) from public, anon, authenticated;
grant execute on function public.reserve_shard_ai_budget(text,date,text,uuid,integer,integer,numeric,numeric,numeric,numeric,integer) to service_role;
grant execute on function public.release_shard_ai_budget_reservation(text,uuid) to service_role;

comment on table public.shard_ai_budget_reservations is 'Atomic short-lived reservations against a shared daily free-provider budget; service-role only.';
