\set ON_ERROR_STOP on

DO $$
DECLARE
  v jsonb;
  v_first uuid := '11111111-1111-4111-8111-111111111111';
  v_second uuid := '22222222-2222-4222-8222-222222222222';
  v_allowed boolean;
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
    WHERE n.nspname='public' AND c.relname='shard_topics' AND c.relkind='r'
  ) THEN RAISE EXCEPTION 'shard_topics table missing'; END IF;

  IF NOT (SELECT relrowsecurity FROM pg_class WHERE oid='public.shard_topics'::regclass) THEN
    RAISE EXCEPTION 'RLS is not enabled on shard_topics';
  END IF;
  IF has_table_privilege('anon','public.shard_topics','INSERT') THEN
    RAISE EXCEPTION 'anon unexpectedly has INSERT on shard_topics';
  END IF;
  IF NOT has_table_privilege('anon','public.shard_topics','SELECT') THEN
    RAISE EXCEPTION 'anon cannot read public topic library';
  END IF;
  IF has_table_privilege('anon','public.shard_content_operations','SELECT') THEN
    RAISE EXCEPTION 'anon can read private operation payloads';
  END IF;
  IF NOT has_table_privilege('anon','public.shard_content_operation_status','SELECT') THEN
    RAISE EXCEPTION 'anon cannot read safe operation status projection';
  END IF;
  IF has_function_privilege('anon','public.reserve_shard_ai_budget(text,date,text,uuid,integer,integer,numeric,numeric,numeric,numeric,integer)','EXECUTE') THEN
    RAISE EXCEPTION 'anon can execute privileged quota reservation RPC';
  END IF;
  IF NOT has_function_privilege('service_role','public.reserve_shard_ai_budget(text,date,text,uuid,integer,integer,numeric,numeric,numeric,numeric,integer)','EXECUTE') THEN
    RAISE EXCEPTION 'service_role cannot execute quota reservation RPC';
  END IF;
  IF EXISTS (
    SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
    WHERE n.nspname='public' AND p.proname IN ('reserve_shard_ai_budget','release_shard_ai_budget_reservation')
      AND NOT coalesce(array_to_string(p.proconfig, ','), '') LIKE '%search_path=""%'
  ) THEN RAISE EXCEPTION 'quota RPC must pin an empty search_path'; END IF;

  v := public.reserve_shard_ai_budget(
    'gemini', current_date, 'what_if', v_first, 7000, 10000,
    0.35, 0.25, 0.15, 0.08, 1500
  );
  IF (v->>'allowed')::boolean IS DISTINCT FROM true THEN
    RAISE EXCEPTION 'first reservation should be allowed: %', v;
  END IF;

  v := public.reserve_shard_ai_budget(
    'gemini', current_date, 'what_if', v_second, 701, 10000,
    0.35, 0.25, 0.15, 0.08, 1500
  );
  IF (v->>'allowed')::boolean IS DISTINCT FROM false THEN
    RAISE EXCEPTION 'second reservation should respect protected priority floors: %', v;
  END IF;

  v := public.reserve_shard_ai_budget(
    'gemini', current_date, 'what_if', v_second, 700, 10000,
    0.35, 0.25, 0.15, 0.08, 1500
  );
  IF (v->>'allowed')::boolean IS DISTINCT FROM true THEN
    RAISE EXCEPTION 'second reservation should fit exactly in remaining accessible pool: %', v;
  END IF;

  INSERT INTO public.shard_ai_usage_events
    (edition_date, section_code, provider, model, input_tokens, output_tokens, total_tokens, operation)
  VALUES
    (current_date, 'what_if', 'gemini', 'test-model', 5000, 1000, 6000,
     'manual_article_generation:' || v_first::text);

  IF NOT public.release_shard_ai_budget_reservation('gemini', v_first) THEN
    RAISE EXCEPTION 'reservation must release only after matching usage telemetry exists';
  END IF;
  IF EXISTS (
    SELECT 1 FROM public.shard_ai_budget_reservations
    WHERE operation_id=v_first AND provider='gemini' AND status='active'
  ) THEN RAISE EXCEPTION 'released reservation remains active'; END IF;
END $$;
