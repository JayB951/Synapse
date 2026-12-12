# Supabase migration policy

> Ez technikai migrációs runbook, nem termékszerződés. A World Shards követelményeket és a production audit státuszt a gyökérben lévő WORLD_SHARDS_CURRENT_SPEC.md határozza meg.

## Current state

The repository previously stored Supabase setup SQL as standalone files under `supabase/`; it did not contain a complete, authoritative migration history for the live project. The live project's migration ledger therefore remains the source of truth for what has actually been applied. The 2026-12-09 read-only production audit found seven ledger entries and only two SQL files under supabase/migrations/.

Do not fabricate historical migration files or mark an unverified baseline as applied. Do not run a full schema reset or apply a reconstructed baseline to production.

## 2026-12-09 production reconciliation snapshot

The live Supabase migration ledger contains these seven entries:

| Version | Ledger name |
|---|---|
| 20261202141242 | world_shards_editorial_section_codes_20261202 |
| 20261203152540 | world_shards_manual_partial_publish |
| 20261208081254 | world_shards_date_roster_20261208 |
| 20261208103341 | shard_ai_usage_events |
| 20261208103419 | shard_ai_usage_daily_summary |
| 20261209082936 | allow_editorial_oracle_section_code |
| 20261209093544 | team_up_section_code |

The repository currently contains two migration files:
- 20261208151800_ai_usage_events.sql
- 20261209100000_team_up_section_code.sql

The two repository files are later source artifacts for logical changes that already appear in the live ledger under earlier version identifiers. Do not execute either file again against production until its SQL is compared with the live schema and the ledger identity is reconciled. The remaining five ledger entries do not have matching migration files in the repository. This is a source-history/reproducibility gap, not permission to fabricate or backfill migrations.

## Forward-only rule

- New schema changes must be added as timestamped, ordered SQL files under `supabase/migrations/`.
- Migrations must be safe to inspect and, where possible, idempotent (`create ... if not exists`, `create or replace`, explicit grants and RLS).
- Keep standalone setup scripts as historical/bootstrap references until each is reconciled with the live migration ledger.
- Before applying a migration to production, compare it with the live schema, confirm the migration ledger, take/verify a backup, and prepare a rollback or forward-fix plan.
- A migration file committed to Git is not proof that it has been applied to Supabase.

## First forward migration

`20261208151800_ai_usage_events.sql` formalizes the existing AI usage telemetry table and summary view. The live project was observed to already contain the table and view; this change only adds the versioned source file. It was **not** executed against production as part of this PR.

## Subsequent forward migration

`20261209100000_team_up_section_code.sql` adds `team_up` to the allowed section codes in both `shard_content_items` and `shard_edition_items`. This exact repository version identifier does not appear in the live ledger. However, the production ledger already contains the logical entry `20261209093544_team_up_section_code`. Treat this as a source/ledger identity reconciliation item, not as an unapplied production change. **Do not execute the repository file again** until its SQL is compared with the live schema and the earlier ledger entry.

## Reconciliation backlog

1. Export the live schema and migration ledger.
2. Map each existing standalone SQL setup file to the live objects it created or modified.
3. Rebuild the historical migration chain only from verifiable records, or keep it explicitly unbaselined.
4. Test a restore into a disposable/staging Supabase project before any production migration workflow is enabled.

## Manual Topic Studio – forward schema (2026-12-12)

The product contract has moved from daily editions to the fully manual Topic Studio. The canonical contract is `WORLD_SHARDS_CURRENT_SPEC.md`; the previous daily-edition specification is preserved in `WORLD_SHARDS_DAILY_EDITION_ARCHIVE.md`.

New source migration:
- `20261212130000_manual_topic_studio.sql`
- Adds `shard_topics`, versioned `shard_articles` with human-review state/notes, and durable `shard_content_operations` for collection, generation, quality checks, revision, approval, rejection and publication.
- Adds the private `shard_ai_budget_reservations` table and service-role-only `reserve_shard_ai_budget` / `release_shard_ai_budget_reservation` RPCs. Reservations serialize on provider plus Budapest-local day, count active reservations alongside measured usage, release only after the usage event is present, and expire after 15 minutes.
- Exposes topic/article data as read-only to the public frontend.
- Keeps operation payloads private and exposes only the safe `shard_content_operation_status` projection.
- Exposes a second aggregate-only `shard_ai_usage_public_summary` view for per-section provider/model token diagnostics; raw AI telemetry rows, operation IDs and error details remain private. The Edge Function reads repository Actions variables server-side to show configured provider budgets and remaining section allocations.
- Grants writes only to the server-side service role.

**Not deployed:** this migration is committed to the feature branch only. It has not been applied to the live Supabase project. Do not apply it until the PR is reviewed, the live schema and RLS are checked, and the product owner explicitly approves production migration.

The schema and server-side dispatch are implemented on the feature branch, but are not deployed. No separate Supabase Auth login or owner-only allowlist is required; retain the existing application access model. The public frontend invokes the server-side Edge Function, which keeps GitHub, service-role and AI credentials off the browser. The GitHub Actions token must be allowed to read repository Actions variables and dispatch workflows. The Edge Function dispatches the manual-only GitHub workflow. The feature branch now includes manual collectors for all 22 sections: AGORA RSS, OpenAlex, Wikimedia Commons, iTunes Search, GBIF, NASA Exoplanet Archive, Wikipedia and curated creative topic seeds, plus RESTasaurus dinosaurs. These collectors are source-only and do not generate articles.

Provider budget variables are supported by the manual worker: `WS_GEMINI_DAILY_TOKEN_BUDGET`, `WS_CLOUDFLARE_DAILY_TOKEN_BUDGET`, and `WS_GROQ_DAILY_TOKEN_BUDGET`. A positive value activates a cross-run internal token budget; `0`/unset leaves the vendor-native free-tier limits authoritative. There are **no per-section hard limits**. Soft planning shares are AGORA 35%, Research Frontier 25%, and all other sections 40%; unused capacity is borrowable. The default protected priority floors are AGORA 15% and Research Frontier 8%, configurable with `WS_AGORA_PROTECTED_FLOOR_SHARE` and `WS_RESEARCH_PROTECTED_FLOOR_SHARE`. Unknown-token events reserve 1,500 tokens by default. Each provider attempt atomically reserves estimated headroom in `shard_ai_budget_reservations`; the reservation is released only after its usage event is recorded and expires after 15 minutes if the worker fails. Supported configuration variables also include `WS_AGORA_DAILY_TOKEN_SHARE`, `WS_RESEARCH_DAILY_TOKEN_SHARE`, and `WS_UNKNOWN_USAGE_TOKEN_RESERVE`. These local token budgets are internal guardrails, not a conversion of vendor-native quota units: Cloudflare Workers AI uses Neurons, Gemini has model/project-specific RPM/TPM/RPD limits, and Groq applies model/organization-level rate limits. Do not translate the Cloudflare 10,000-Neuron daily free allocation into 10,000 tokens. Set no hard provider cap until the exact account/model limits and units are verified. Do not deploy the migration or Edge Function until the product owner explicitly approves production changes.
