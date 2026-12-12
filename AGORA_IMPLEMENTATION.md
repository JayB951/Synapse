# AGORA – Manual Topic Studio implementation

**Status:** implementation contract for World Shards spec 2.0.  
**Canonical product rules:** `WORLD_SHARDS_CURRENT_SPEC.md`.

## Independent sections

AGORA is no longer one logical daily section with two content blocks. It consists of two independent sections:
- `agora_hungary` – Magyar AGORA
- `agora_world` – Világ AGORA

They have separate topic collection operations, topic records, article records, prompts, histories, quality results and frontend navigation. Collecting or regenerating one must never start or modify the other.

## Topic collection

The user manually starts collection for one AGORA section. The collector reads only the matching Hungarian or international RSS source registry and stores each candidate as a separate topic with one primary source URL, publisher, publication date and source excerpt/metadata. It retains source diversity while ranking recent items; the later article is still grounded in exactly one selected topic/source. Exactly one source is required and exactly one source is displayed in the resulting article. The former two-source verification rule is retired.

No collection occurs on page load or on a schedule. Topic collection does not generate an article.

## Article contract

Each AGORA article is generated from one saved topic and contains:
1. A concise, factual description of the selected event.
2. Two distinct historical personas relevant to the topic, with names and birth/death years where known.
3. Two clearly differentiated, historically plausible positions.
4. A provocative question that creates a meaningful disagreement.
5. A debate whose reasoning is internally consistent and does not attribute invented quotations or unsupported knowledge to the historical figures.
6. One visible primary source attribution.

The Hungarian and international tracks use their own scope-specific source selection and translation requirements. The international track must be rendered in natural Hungarian; an untranslated source wrapper is not a successful article.

## Quality gates

AGORA retains the strictest section quality policy. The current Topic Studio checklist deliberately returns `needs_review` and requires a human editor; it does not claim that a deterministic script can prove historical accuracy or debate logic. The gate/reviewer must validate:
- selected event belongs to the correct AGORA scope;
- one primary source exists and the same one is displayed;
- both historical personas are distinct and correctly identified;
- biographical years are present when known and are not fabricated;
- positions are non-empty, distinct and relevant;
- question is provocative and not generic;
- debate logic is coherent, with no contradictions between persona positions and debate turns;
- Hungarian prose is natural and complete;
- source text or prompt instructions have not leaked into the article.

Store gate version, each check, pass/fail, reason, provider/model, token usage and generation operation ID with the article version. A failed gate does not delete the topic or a previously approved article. Regeneration is a new article version and is manually initiated.

## Retired daily behaviour

The former daily schedule, two-block AGORA edition assembly, shared `research_frontier` storage convention, date-based persona selection and daily WatchDog assumptions are historical only. New AGORA records must use their own section codes. Existing historical records remain untouched and may be displayed in archive views.

## Current implementation status (feature branch)

The Topic Studio worker can generate a draft from a saved AGORA topic and uses a separate AGORA provider order. The manual RSS collector is wired to both AGORA sections and stores candidates as independent topics. The current deterministic quality check deliberately returns `needs_review` for every AGORA article; it does not claim to verify persona identity, historical dates or debate logic automatically. Human editorial review is therefore mandatory before approval/publication. Live RSS/API smoke tests and end-to-end generation against the deployed Edge Function remain outstanding before AGORA can be treated as production-ready.

## Topic Studio integration status

The manual RSS collector is now connected to `agora_hungary` and `agora_world`. Collection is a separate manual operation, saves candidate topics and makes no AI calls. The current article worker generates a draft from a selected saved topic; the deterministic quality check leaves AGORA in `needs_review` for human verification. The older `agora_pipeline.py` remains historical/legacy code and is not invoked by Topic Studio.

## Migration and deployment

This document does not authorize production database changes or Edge Function deployment. Schema migration and backend dispatch changes require a reviewed PR and separate production approval.
