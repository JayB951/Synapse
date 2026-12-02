-- WORLD SHARDS – one anonymous vote per reader for each AGORA column and edition.
create table if not exists public.shard_agora_votes (
  id uuid primary key default gen_random_uuid(),
  edition_item_id uuid not null references public.shard_edition_items(id) on delete cascade,
  voter_token uuid not null,
  figure_id text not null check (length(trim(figure_id)) between 1 and 120),
  created_at timestamptz not null default now(),
  constraint shard_agora_votes_one_per_reader unique (edition_item_id, voter_token)
);
create index if not exists shard_agora_votes_item_idx on public.shard_agora_votes(edition_item_id);
alter table public.shard_agora_votes enable row level security;
revoke all on public.shard_agora_votes from anon, authenticated;
grant select on public.shard_agora_votes to anon;
drop policy if exists "Readers can view their own AGORA vote" on public.shard_agora_votes;
create policy "Readers can view their own AGORA vote" on public.shard_agora_votes
  for select to anon
  using (voter_token::text = coalesce(current_setting('request.headers', true)::json ->> 'x-reader-token', ''));
create or replace function public.submit_agora_vote(p_item_id uuid, p_voter_token uuid, p_figure_id text)
returns boolean language plpgsql security definer set search_path = public, pg_temp
as $$
declare allowed boolean; inserted_count integer;
begin
  if p_voter_token::text <> coalesce(current_setting('request.headers', true)::json ->> 'x-reader-token', '') then
    raise exception 'Voter token mismatch' using errcode = '42501';
  end if;
  select exists (
    select 1 from public.shard_edition_items sei
    join public.shard_editions se on se.id = sei.edition_id
    join public.shard_content_items sci on sci.id = sei.content_item_id
    where sei.id = p_item_id and se.status = 'published'
      and sei.section_code = 'research_frontier'
      and exists (select 1 from jsonb_array_elements(coalesce(sci.metadata->'historical_figures','[]'::jsonb)) f
                  where f->>'figure_id' = p_figure_id)
  ) into allowed;
  if not allowed then raise exception 'Invalid AGORA option or unpublished edition' using errcode = '22023'; end if;
  insert into public.shard_agora_votes(edition_item_id,voter_token,figure_id)
  values (p_item_id,p_voter_token,p_figure_id)
  on conflict (edition_item_id,voter_token) do nothing;
  get diagnostics inserted_count = row_count;
  return inserted_count = 1;
end;
$$;
create or replace function public.get_agora_vote_summaries(p_item_ids uuid[])
returns table(edition_item_id uuid, figure_id text, vote_count bigint)
language sql stable security definer set search_path = public, pg_temp
as $$
  select v.edition_item_id,v.figure_id,count(*)::bigint
  from public.shard_agora_votes v
  join public.shard_edition_items sei on sei.id=v.edition_item_id
  join public.shard_editions se on se.id=sei.edition_id
  where v.edition_item_id=any(p_item_ids) and se.status='published'
  group by v.edition_item_id,v.figure_id;
$$;
revoke all on function public.submit_agora_vote(uuid,uuid,text) from public,authenticated;
grant execute on function public.submit_agora_vote(uuid,uuid,text) to anon;
revoke all on function public.get_agora_vote_summaries(uuid[]) from public,authenticated;
grant execute on function public.get_agora_vote_summaries(uuid[]) to anon;
