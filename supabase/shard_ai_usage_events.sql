create table if not exists public.shard_ai_usage_events (
    id uuid primary key default gen_random_uuid(),
    edition_date date not null,
    section_code text not null,
    section_detail text,
    provider text not null check (provider in ('gemini', 'cloudflare', 'groq')),
    model text not null,
    input_tokens bigint,
    output_tokens bigint,
    total_tokens bigint,
    tokens_estimated boolean not null default false,
    status text not null default 'response_received',
    content_outcome text,
    content_error text,
    operation text not null default 'content_generation',
    request_id text,
    duration_ms bigint,
    error_message text,
    workflow_run_id text,
    input_characters bigint,
    output_characters bigint,
    metadata jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now()
);

create index if not exists shard_ai_usage_events_date_section_idx
    on public.shard_ai_usage_events (edition_date, section_code);
create index if not exists shard_ai_usage_events_date_provider_idx
    on public.shard_ai_usage_events (edition_date, provider);
create index if not exists shard_ai_usage_events_workflow_idx
    on public.shard_ai_usage_events (workflow_run_id);

alter table public.shard_ai_usage_events enable row level security;
revoke all on public.shard_ai_usage_events from anon, authenticated;
grant select, insert, update on public.shard_ai_usage_events to service_role;

 
create or replace view public.shard_ai_usage_daily_summary
with (security_invoker = true)
as
select
    edition_date,
    section_code,
    provider,
    model,
    count(*)::bigint as api_calls,
    count(*) filter (where status = 'provider_error')::bigint as provider_errors,
    count(*) filter (where content_outcome like 'rejected%')::bigint as rejected_outputs,
    count(*) filter (where content_outcome like 'accepted%')::bigint as accepted_outputs,
    coalesce(sum(input_tokens), 0)::bigint as input_tokens,
    coalesce(sum(output_tokens), 0)::bigint as output_tokens,
    coalesce(sum(total_tokens), 0)::bigint as total_tokens,
    count(*) filter (where total_tokens is not null and not tokens_estimated)::bigint as measured_calls,
    count(*) filter (where total_tokens is not null and tokens_estimated)::bigint as estimated_calls,
    count(*) filter (where total_tokens is null)::bigint as unknown_usage_calls
from public.shard_ai_usage_events
group by edition_date, section_code, provider, model;

grant select on public.shard_ai_usage_daily_summary to service_role;
