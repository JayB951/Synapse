\set ON_ERROR_STOP on
CREATE ROLE anon NOLOGIN;
CREATE ROLE authenticated NOLOGIN;
CREATE ROLE service_role NOLOGIN BYPASSRLS;

CREATE TABLE public.shard_ai_usage_events (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  edition_date date NOT NULL,
  section_code text NOT NULL,
  provider text NOT NULL,
  model text NOT NULL,
  input_tokens bigint,
  output_tokens bigint,
  total_tokens bigint,
  tokens_estimated boolean NOT NULL DEFAULT false,
  status text NOT NULL DEFAULT 'response_received',
  content_outcome text,
  operation text NOT NULL DEFAULT 'content_generation',
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE VIEW public.shard_ai_usage_daily_summary AS
SELECT edition_date, section_code, provider, model,
       count(*)::bigint AS api_calls,
       count(*) FILTER (WHERE status = 'provider_error')::bigint AS provider_errors,
       count(*) FILTER (WHERE content_outcome LIKE 'rejected%')::bigint AS rejected_outputs,
       count(*) FILTER (WHERE content_outcome LIKE 'accepted%')::bigint AS accepted_outputs,
       coalesce(sum(input_tokens),0)::bigint AS input_tokens,
       coalesce(sum(output_tokens),0)::bigint AS output_tokens,
       coalesce(sum(total_tokens),0)::bigint AS total_tokens,
       count(*) FILTER (WHERE total_tokens IS NOT NULL AND NOT tokens_estimated)::bigint AS measured_calls,
       count(*) FILTER (WHERE total_tokens IS NOT NULL AND tokens_estimated)::bigint AS estimated_calls,
       count(*) FILTER (WHERE total_tokens IS NULL)::bigint AS unknown_usage_calls
FROM public.shard_ai_usage_events
GROUP BY edition_date, section_code, provider, model;
