# Topic Studio frontend and deployment checklist

## Frontend configuration

The page loads `config.js` from the same directory. It is intentionally not committed because it is environment-specific.

1. Copy `config.example.js` to `config.js`.
2. Set `supabaseUrl` to the Supabase project URL.
3. Set `supabaseAnonKey` to the project's publishable key (or legacy anon key).
4. Serve the contents of `frontend/` as static files.

Only the publishable/anon key belongs in this browser file. Never put a Supabase service-role/secret key, GitHub token, Gemini API key, Cloudflare token or Groq key in frontend assets. Those credentials belong only in Supabase Edge Function secrets or GitHub Actions secrets.

## Local visual preview

From the repository root, create `frontend/config.js` by copying `frontend/config.example.js` and setting the public Supabase URL and publishable/anon key, then run:

```bash
python -m http.server 8000 --directory frontend
```

Open `http://localhost:8000`. The frontend can be inspected without deployment, but data loading and buttons that call the backend will not work until the Topic Studio migration and Edge Function exist in the target Supabase environment. The current production Supabase project does not have those objects; use a separate staging project for an end-to-end click test.

## Required backend setup order

1. Review and apply `supabase/migrations/20261212130000_manual_topic_studio.sql` in a disposable/staging database first.
2. Confirm the new tables, RLS policies, public-safe views, and service-role-only quota reservation RPCs.
3. Configure the `manual-topic-studio` Edge Function secrets and deploy the function.
4. Configure the GitHub Actions secrets used by `.github/workflows/world-shards-topic-studio.yml`: `SUPABASE_URL`, `SUPABASE_SECRET_KEY`, `GEMINI_API_KEY`, `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN`, and `GROQ_API_KEY`.
5. Configure Edge Function secrets: `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, and `GITHUB_ACTIONS_TOKEN`. The GitHub token needs repository Actions read and workflow-dispatch permissions. Optional Edge Function environment values: `GITHUB_REPOSITORY` (defaults to `JayB951/Synapse`) and `GITHUB_WORKFLOW_REF` (defaults to `main`; use the feature branch for staging).
6. Create `frontend/config.js` for the target Supabase project and deploy the static frontend.
7. Run controlled end-to-end checks for topic collection, article generation, quality review, immutable revision, human approval and internal library publication.

## Important boundaries

- The Topic Studio does not send the daily email and does not publish to an external website. Its publish action changes only the internal library status.
- The old scheduled edition and WatchDog workflows are not disabled by this feature branch.
- Provider caps default to zero. Do not configure arbitrary per-section token limits. The shared dynamic pool and priority floors are documented in `WORLD_SHARDS_CURRENT_SPEC.md`.
- Do not deploy the migration or Edge Function to production until the product owner explicitly approves it.
