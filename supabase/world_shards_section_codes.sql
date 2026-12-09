-- Allow all editorial sections used by the current WORLD SHARDS edition builder.
-- Keep shard_content_items and shard_edition_items section codes aligned.
begin;

alter table public.shard_content_items
  drop constraint if exists shard_content_items_section_code_check;

alter table public.shard_content_items
  add constraint shard_content_items_section_code_check
  check (section_code = any (array[
    'research_frontier',
    'art_of_the_day',
    'the_thinker',
    'battlefield',
    'fundamentals',
    'world_explorer',
    'unsolved',
    'closing',
    'music_of_the_day',
    'what_if',
    'monster_hunt',
    'vs',
    'captain_bridge',
    'language_of_the_day',
    'cisa_daily_challenge',
    'editorial_oracle',
    'team_up'
  ]::text[]));

alter table public.shard_edition_items
  drop constraint if exists shard_edition_items_section_code_check;

alter table public.shard_edition_items
  add constraint shard_edition_items_section_code_check
  check (section_code = any (array[
    'research_frontier',
    'art_of_the_day',
    'the_thinker',
    'battlefield',
    'fundamentals',
    'world_explorer',
    'unsolved',
    'closing',
    'music_of_the_day',
    'what_if',
    'monster_hunt',
    'vs',
    'captain_bridge',
    'language_of_the_day',
    'cisa_daily_challenge',
    'editorial_oracle',
    'team_up'
  ]::text[]));

commit;


-- The manual partial-publish request default follows the date-specific edition size.
alter table public.shard_partial_publish_requests alter column expected_count set default 17;
