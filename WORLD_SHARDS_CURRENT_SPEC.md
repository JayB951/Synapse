# WORLD SHARDS – CURRENT CANONICAL SPECIFICATION

**Spec version:** 2.0 – Manual Topic Studio  
**Approved operating model:** A – fully manual  
**Timezone for display/audit:** Europe/Budapest  
**Baseline audited:** `600b3bda86221760e1ab1aad50d30795da7b1c32`

> This specification supersedes the former daily magazine/edition contract. The previous specification is preserved in `WORLD_SHARDS_DAILY_EDITION_ARCHIVE.md` for historical reference only. Its daily counts, rotations, edition deadlines, automatic publication and WatchDog rules are not active product requirements.

## 1. Product definition

World Shards is a manually operated topic discovery, topic library and article production system. It is not a daily magazine, daily edition generator or automatic newsletter.

**Every operation is explicitly user initiated:**
1. Collect topics for one selected section and source.
2. Select a topic from the topic library.
3. Generate an article from that topic.
4. Run its section-specific quality check, revise or regenerate.
5. Review and optionally publish an individual article through a separate explicit action.

There is no scheduled topic collection, scheduled AI generation, daily edition assembly, automatic email delivery, automatic publication or scheduled WatchDog. Loading the frontend must never start collection or generation.

**Transition status:** this is the approved target operating model, not yet the live production state. The legacy scheduled edition and WatchDog workflows remain unchanged on `main` while the replacement is being built and validated. They will be disabled only after the manual Topic Studio is deployed, accepted and able to replace their required functions. The feature branch does not claim that production automation has already been stopped.

A section is a permanent content category, not a daily slot. Any section can contain any number of topics and articles. One collection may return multiple topics (e.g. 10 dinosaurs). Multiple article versions may be created from a topic. Existing topics and approved articles must never be overwritten by a retry.

## 2. Canonical source of truth

- This file is the sole normative product and operating contract.
- `world_shards/roster.py` is the machine-readable section catalogue and section policy source. Do not duplicate the catalogue in unrelated modules.
- Database migrations define persistent topics, articles, operation records and AI telemetry.
- Frontend navigation and labels must derive from the catalogue.
- `AGORA_IMPLEMENTATION.md`, `supabase/MIGRATIONS.md`, README and workflows are implementation supplements and must agree with this file.
- Legacy daily edition requirements are historical only. Remove or clearly mark them as retired; do not silently keep them as live constraints.
- Existing historical articles, editions and feedback must be preserved. No destructive data migration.

## 3. Section catalogue

Each entry is an independent section with its own topic collection, article generation, history and quality policy. Hungarian AGORA and World AGORA are two distinct sections, not two blocks of one section.

| Code | Display name | Subject |
|---|---|---|
| `agora_hungary` | Magyar AGORA | Hungarian current affairs, two historical debate personas |
| `agora_world` | Világ AGORA | International current affairs, two historical debate personas |
| `research_frontier` | Research Frontier | Scientific research |
| `art_of_the_day` | Art of the Day | Artworks and artists |
| `what_if` | What If | Counterfactuals based on recognizable films |
| `vs` | VS | Balanced comparisons; no predetermined winner |
| `music_of_the_day` | Music of the Day | Artists, songs and music context |
| `world_explorer_places` | World Explorer – Helyek | Places and cultures |
| `world_explorer_life` | World Explorer – Élővilág | Species and living organisms |
| `world_explorer_exoplanets` | World Explorer – Exobolygók | Confirmed exoplanets |
| `world_explorer_dinosaurs` | World Explorer – Dinoszauruszok | Dinosaur topics from RESTasaurus |
| `the_thinker` | The Thinker | Philosophy and ideas |
| `fundamentals` | Alapok | Explanatory fundamentals |
| `battlefield` | Battlefield | Historical battle analysis |
| `unsolved` | Unsolved | Unresolved mysteries |
| `language_of_the_day` | Language of the Day | Languages and linguistic discoveries |
| `cisa_daily_challenge` | CISA Challenge | IT audit exercises |
| `monster_hunt` | Napi szörnyvadászat | Warrior/Mage/Thief game content |
| `captain_bridge` | Kapitány a hídon | Command decision scenarios |
| `team_up` | Team UP | Team-building challenges within one fictional universe |
| `closing_comic` | Képregény | Comics |
| `closing_joke` | Vicc | Humour |

The former World Explorer destination/life/exoplanet rotation is retired. Its content types are separate categories; dinosaurs are a fourth independent category. Former Closing comic and joke content are independent categories. The former Fantasy Challenge rotation is retired; Captain, Monster Hunt and Team UP are independent categories.

## 4. Topic collection and topic library

### 4.1 Manual collection

The user selects a section and explicitly presses **Témák gyűjtése**. The user may select a source and quantity where supported. Sources may include REST APIs, RSS, research databases, curated catalogues or manually entered ideas.

A collection operation:
- affects only its selected section;
- may create multiple topic records;
- stores source payload and attribution;
- deduplicates by stable source identifier and canonical URL;
- never triggers article generation;
- never deletes or overwrites an existing topic or article;
- records operation status, duration, errors and returned count.

### 4.2 Topic states

`candidate`, `ready`, `in_progress`, `used`, `rejected`, `failed`.

Every topic stores section code, title, description, source name/URL, source identifier, collection time, raw source data, attribution/licence metadata, status and deduplication key. A failed collection can be retried independently.

### 4.3 RESTasaurus – dinosaur topics

Documentation: https://vikiru.github.io/restasaurus/  
Base URL: `https://restasaurus.onrender.com/api/v1`  
Random endpoint: `GET /dinosaurs/random/{count}`, count 1–10. Documented limit: 20 requests/hour. The Render free instance may need 30–45 seconds to wake after inactivity.

A manual collection requests 1–10 dinosaurs and saves each returned dinosaur as a separate `world_explorer_dinosaurs` topic. Collection does not use AI. Article generation is a separate manual action and must use the saved source payload; it must not call RESTasaurus again.

Preserve, when supplied: dinosaur ID/name, temporal range, diet, locomotion, description, taxonomy, image title/description/URL, image author and author URL, image source URL, image licence and licence URL, Wikipedia source/page URL, source author/publisher/licence, permalink and revision metadata.

RESTasaurus states that dinosaur text is sourced from Wikipedia and is CC BY-SA 4.0 unless otherwise noted; images originate from Wikimedia Commons and have individual licences. The API project itself is MIT licensed, but that does not replace the licence of individual content. Every article must retain source attribution and comply with the exact image licence. If image attribution/licence is absent or unusable, keep the topic but do not display/reuse that image.

Use a timeout of at least 60 seconds for cold starts. Respect the 20/hour limit; retries must be bounded and visible. Do not run a background warm-up request.

## 5. Article generation and quality

Generation accepts one selected topic and one section code. It must not collect more topics. Each attempt creates a new article version; it never overwrites an earlier version. Failed generation must not delete the topic or a previously approved article.

Article states: `draft`, `generating`, `quality_failed`, `ready_for_review`, `approved`, `published`, `archived`.

Generation and quality review must be separately invokable. The UI shows the model/provider, attempts, token usage, quality result and error. Regeneration is a new operation with optional user feedback describing the defect.

**AGORA rules**
- `agora_hungary` and `agora_world` have separate topic collection, records, histories, prompts and quality gates.
- Each article contains two historical debate personas, with biographical identity and birth/death years where known.
- Required content includes distinct positions, a provocative question and a logically coherent debate.
- Exactly one source is required and one source is displayed. The old two-source requirement is retired.
- AGORA uses a stricter factual, translation, structure and argument-consistency gate.

**Other sections**
- Check factual grounding, source preservation, section-specific completeness and basic readability.
- Minor style or formatting deviations alone should not block an otherwise sound article.
- Store structured quality results, reasons and gate version per article version.

## 6. AI model allocation and free quota management

No paid model may be used. Retain the existing Gemini, Cloudflare Workers AI and Groq integrations, including the approved Groq default `openai/gpt-oss-120b`. Replace a single global model assumption with a section/task-specific policy.

Policy:
- Do not use AI for deterministic collection, validation, formatting or deduplication.
- Route simple classification and short descriptions to a suitable small/free model.
- Reserve stronger available free models for complex reasoning, especially AGORA.
- Allow provider/model overrides per section and task.
- Track provider, model, section, operation, attempt, input/output tokens, status and quality result.
- Track real provider limits separately from locally configured budgets. Provider-native limits are not interchangeable: Gemini enforces model/project-specific RPM, input TPM and RPD (RPD resets at midnight Pacific); Cloudflare Workers AI Free uses a daily Neuron allocation (10,000 Neurons/day, reset at 00:00 UTC as of 2026-12-12); Groq applies organization/model-level RPM, RPD, TPM and TPD. The exact Gemini/Groq limits must be read from the user's account dashboards. A local token budget is only an internal safety estimate, never a claim about the vendor's exact free quota.
- The Cloudflare Neuron allocation must not be copied into a token budget: Neurons are not tokens. Until per-model Neuron consumption is measured reliably, leave the Cloudflare application token cap unset and rely on Cloudflare's own quota response/circuit breaker. Cloudflare Workers Free stops requests when the 10,000-Neuron daily allocation is exhausted; Workers Paid bills overage at the published rate. A strict no-cost deployment therefore requires the account to remain on Workers Free (or Cloudflare fallback to be disabled). The application does not currently meter Neurons, so a zero token cap is not a no-overage guarantee on a Paid account.
- Local application budgets use the World Shards Europe/Budapest editorial day. They are an additional internal guard, not a synchronized representation of provider reset windows.
- Unknown token usage must not be recorded as zero; reserve a conservative amount for calls whose usage cannot be read.
- Do not require per-section token limits. Use one shared daily budget per provider with soft baseline shares (AGORA 35%, Research Frontier 25%, all other sections 40%). These are planning shares, not hard caps.
- Allow sections to borrow unused capacity dynamically while preserving a configurable priority floor (default 15% for AGORA and 8% for Research Frontier). AGORA may use the full remaining provider pool; Research Frontier may borrow beyond its baseline while preserving the AGORA floor; other sections may borrow beyond their baseline while preserving both priority floors.
- The budget guard fails closed if a positive local cap is configured but usage telemetry cannot be read. If no verified local cap is configured, the vendor-native quota/circuit breaker remains authoritative.
- Reserve estimated prompt plus completion headroom atomically in the database before every provider attempt. Reservations are serialized per provider/day, released only after the usage event is recorded, and expire after 15 minutes if a worker crashes or telemetry cannot confirm the attempt.

## Public access and abuse boundary

The Topic Studio retains the product owner's requested public access model: the Edge Function is configured with `verify_jwt = false`, CORS allows browser access, and no user login or allowlist is introduced. This is not an access-control boundary. Anyone who obtains the public Supabase URL and publishable/anon key can call the Edge Function directly, including write and workflow-dispatch actions. Before public production exposure, add an abuse-control layer that does not require full user accounts (for example, server-side rate limiting and a separate owner-controlled operation key), or keep the frontend/API behind a private access layer. This protection is not implemented in the current branch and must be treated as a deployment risk, not as a tested safeguard.

Gemini API keys are sent in the `x-goog-api-key` header, never in the request URL. Telemetry sanitizes query-string keys and Google API key patterns from persisted error messages. Historical telemetry rows created before this change may still contain old URL-formatted key values; rotate the Gemini key and consider redacting historical error rows after owner approval.

## 7. Frontend contract

The primary frontend is a section catalogue. Opening a section shows:
- manual topic collection controls (currently RESTasaurus dinosaurs; other section-specific collectors are added incrementally);
- topic list, search, source and status;
- topic details and **Cikk generálása** action;
- article versions and quality results;
- explicit regenerate/review/approve/publish actions;
- operation history and section/provider quota diagnostics.

Long operations must show queued/running/succeeded/failed state, error and operation ID. Closing/reloading the browser must not lose persisted state. Every button runs only its own operation. There is no daily edition button.

Retire the daily-edition status, daily recovery, partial emergency publication, daily archive navigation and automatic email/WatchDog panels from the primary product flow. Preserve old published editions and articles as read-only historical content.

## 8. Backend, security and operations

Long-running collection/generation runs server-side. The browser must never receive GitHub tokens, Supabase service-role keys or AI keys. No separate Supabase Auth login or owner-only allowlist is required for the Topic Studio; retain the existing application access model. The server-side operation endpoint validates the section, operation and quantity, creates a durable operation record and dispatches a runner. Keep provider credentials exclusively on the server.

Operations use `queued`, `running`, `succeeded`, `failed`, `cancelled` states and idempotency keys. A retry applies only to the selected operation. RLS is required for all new tables; service role credentials stay server-side.

Production Supabase migrations and Edge Function deployment require separate explicit approval. A merged PR is not evidence that production schema/functions were deployed.

## 9. Current implementation boundary

The feature branch contains the Topic Studio interface, shared 22-section catalogue, manual topic entry, durable operation dispatch and manual-only GitHub Actions worker. Manual collection is implemented for all 22 sections: AGORA uses its Hungarian/international RSS source registries; Research Frontier uses OpenAlex; Daily Art uses Wikimedia Commons; Music uses iTunes Search; World Explorer has separate places, GBIF life, NASA exoplanet and RESTasaurus dinosaur collectors; factual knowledge sections use Wikipedia search/extracts; and creative/game sections use curated editorial topic seeds. Collection saves source payloads and does not call AI or generate articles. Article generation has section guidance and free-provider ordering; a section-specific review checklist now covers AGORA, research, art, film counterfactuals, VS, music, World Explorer, battlefield, Unsolved, language, CISA and creative/game sections. AGORA is always marked `needs_review` and must not be auto-approved. Daily provider token caps are configurable with `WS_GEMINI_DAILY_TOKEN_BUDGET`, `WS_CLOUDFLARE_DAILY_TOKEN_BUDGET` and `WS_GROQ_DAILY_TOKEN_BUDGET`; zero/unset means vendor-native limits only. When a positive cap is configured, the worker checks cross-run telemetry before using that provider, atomically reserves estimated prompt plus completion headroom for each provider attempt. Reservations are released only after the matching usage event is stored and expire after 15 minutes if the worker fails. The worker fails closed if usage cannot be checked, reservation cannot be acquired, or the remaining shared allocation is too small. Default baseline shares are 35% for both AGORA sections together, 25% for Research Frontier, and 40% for all other sections. They are soft shares, not per-section hard limits: unused capacity is borrowable. The default protected floors are 15% for AGORA and 8% for Research Frontier, configurable with `WS_AGORA_PROTECTED_FLOOR_SHARE` and `WS_RESEARCH_PROTECTED_FLOOR_SHARE`. The baseline shares are configurable with `WS_AGORA_DAILY_TOKEN_SHARE` and `WS_RESEARCH_DAILY_TOKEN_SHARE`; unknown-usage calls reserve 1,500 tokens by default (`WS_UNKNOWN_USAGE_TOKEN_RESERVE`). The workflow currently defaults provider caps to `0`, so repository variables must be populated with verified free-tier budgets before application-level caps become active. Article editing creates a new immutable version; the prior version is preserved. Human approval/rejection is explicit and recorded with timestamp/note. Only a human-approved article can be marked published. This publication state is internal to the Topic Studio library; it does not send email or publish to an external site.

This feature branch is not deployed. The database migration, Edge Function and frontend are not live until separately approved and deployed.

## 10. Retirement of daily edition automation

The following are no longer active product workflows:
- scheduled collection/generation in `.github/workflows/world-shards-daily.yml`;
- daily edition builder/processor/publisher and date-based roster;
- automatic daily email and resend;
- scheduled WatchDog and recovery dispatch;
- 17-item manifest, parity/three-day rotations and daily publishing thresholds;
- daily partial publish and daily section recovery.

Disable or convert these workflows to manual-only after the new topic studio is implemented and tested. Do not delete historical content, editions, feedback or usage telemetry. Individual article publication remains a separate explicit user action.

## 11. Acceptance tests

1. No scheduled trigger starts topic collection, article generation or publication.
2. Frontend load causes no source/API/AI calls.
3. Collecting one section changes only that section.
4. RESTasaurus accepts only 1–10; 0 and 11 are rejected.
5. Every returned dinosaur becomes its own topic and keeps source/image attribution.
6. Generating from a saved dinosaur topic does not call RESTasaurus again.
7. Multiple topics/articles per section and multiple article versions are supported; manual edits create a new version and preserve the original.
8. An article cannot be marked published before a human approval; rejection and approval are recorded with timestamp/note. Topic Studio publication state does not trigger external email or website delivery.
9. Hungarian and World AGORA are separate section codes, lists and quality policies.
10. Failed generation does not delete a topic or approved article.
11. AI usage is traceable by section, provider, model and operation.
12. Legacy daily schedules cannot run after retirement.
13. Historical content remains intact.
14. Full tests run without production credentials.

## 12. Delivery and release sequence

Implement on a feature branch and submit a PR:
1. Canonical contract, shared 22-section catalogue and forward-only database schema.
2. Manual source collectors for every section, including RESTasaurus dinosaurs.
3. Durable manual operations, section-aware AI routing, cross-run free-provider budgets and section-specific quality checks.
4. Topic Studio frontend with manual topic entry/search, article versions, editor, human approval/rejection and library publication state.
5. Validate external source behavior and run full integration checks in a disposable/staging environment.
6. Retire daily automation only after the manual replacement is deployed and accepted.

No production database migration, Edge Function deployment, main-branch schedule change or live generation is performed without separate explicit approval.
