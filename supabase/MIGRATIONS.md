# Supabase migration policy

## Current state

The repository previously stored Supabase setup SQL as standalone files under `supabase/`; it did not contain a complete, authoritative migration history for the live project. The live project's migration ledger therefore remains the source of truth for what has actually been applied.

Do not fabricate historical migration files or mark an unverified baseline as applied. Do not run a full schema reset or apply a reconstructed baseline to production.

## Forward-only rule

- New schema changes must be added as timestamped, ordered SQL files under `supabase/migrations/`.
- Migrations must be safe to inspect and, where possible, idempotent (`create ... if not exists`, `create or replace`, explicit grants and RLS).
- Keep standalone setup scripts as historical/bootstrap references until each is reconciled with the live migration ledger.
- Before applying a migration to production, compare it with the live schema, confirm the migration ledger, take/verify a backup, and prepare a rollback or forward-fix plan.
- A migration file committed to Git is not proof that it has been applied to Supabase.

## First forward migration

`20261208151800_ai_usage_events.sql` formalizes the existing AI usage telemetry table and summary view. The live project was observed to already contain the table and view; this change only adds the versioned source file. It was **not** executed against production as part of this PR.

## Subsequent forward migration

`20261209100000_team_up_section_code.sql` adds `team_up` to the allowed section codes in both `shard_content_items` and `shard_edition_items`. It is committed as repository source only and **has not been applied to production**. A separate approval and live-schema check are required before execution.

## Reconciliation backlog

1. Export the live schema and migration ledger.
2. Map each existing standalone SQL setup file to the live objects it created or modified.
3. Rebuild the historical migration chain only from verifiable records, or keep it explicitly unbaselined.
4. Test a restore into a disposable/staging Supabase project before any production migration workflow is enabled.
