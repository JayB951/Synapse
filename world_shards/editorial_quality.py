"""Deterministic parsing and section-specific editorial review rules.

AI review requests are delegated back to the processor's established provider
adapter at call time. This preserves existing provider ordering, retry behavior,
and compatibility with tests and callers that patch edition_processor.call_gemini.
"""

import ast
import json
import logging
import re

from world_shards import source_content
from world_shards.quality_policy import editorial_quality_passes

logger = logging.getLogger("world_shards_processor")

def _groq_structured_review(prompt, section_code, boolean_fields, max_tokens=1600):
    """Retry an incomplete structured editorial verdict with the configured free Groq model."""
    from groq_text import configured, quota_exhausted, generate_json

    if not configured() or quota_exhausted():
        raise RuntimeError(
            f"{section_code}: az első AI-bírálat hiányos volt, és a Groq ellenőrző nem érhető el."
        )
    fields = ", ".join(boolean_fields)
    system = (
        f"Independent strict Hungarian editorial reviewer for {section_code}. "
        f"Return exactly one JSON object. Include every boolean field: {fields}. "
        "Also include severity as exactly NONE, MINOR, MAJOR, or CRITICAL, and a concise reason. "
        + ("For Battlefield, also include criterion_diagnostics as an object with a concise evidence string for every boolean field. "
           if section_code == "battlefield" else "")
        + "Never return null, omit a field, or add Markdown."
    )
    try:
        verdict = generate_json(
            prompt,
            system_prompt=system,
            max_tokens=max_tokens,
            temperature=0.1,
            timeout=90,
        )
    except Exception as error:
        raise RuntimeError(
            f"{section_code}: a hiányos első bírálat után a Groq ellenőrző is hibázott: {error}"
        ) from error
    if (
        not isinstance(verdict, dict)
        or any(not isinstance(verdict.get(field), bool) for field in boolean_fields)
        or str(verdict.get("severity") or "").upper() not in {"NONE", "MINOR", "MAJOR", "CRITICAL"}
        or not str(verdict.get("reason") or "").strip()
    ):
        raise RuntimeError(
            f"{section_code}: a Groq ellenőrző sem adott teljes, értékelhető minőségkapu-választ."
        )
    if section_code == "battlefield":
        diagnostics = verdict.get("criterion_diagnostics")
        if not isinstance(diagnostics, dict) or any(
            not str(diagnostics.get(field) or "").strip() for field in boolean_fields
        ):
            raise RuntimeError(
                "Battlefield: a Groq ellenőrző nem adott minden minőségi feltételhez konkrét indoklást."
            )
    logger.warning("%s: hiányos első bírálat után sikeres közvetlen Groq ellenőrző failover.", section_code)
    return verdict


def call_gemini(prompt, response_schema=None, max_output_tokens=None, model_override=None):
    """Late-bound compatibility bridge to the central AI gateway adapter."""
    import edition_processor
    return edition_processor.call_gemini(
        prompt,
        response_schema=response_schema,
        max_output_tokens=max_output_tokens,
        model_override=model_override,
    )


def build_source_text(source, max_length=12000):
    return source_content.build_source_text(source, max_length=max_length)


def build_prompt(*args, **kwargs):
    """Late-bound bridge to the processor's established section prompt builder."""
    import edition_processor
    return edition_processor.build_prompt(*args, **kwargs)


def clean_source_text(value):
    return source_content.clean_source_text(value)


def clean_multiline_source_text(value):
    return source_content.clean_multiline_source_text(value)


def clean_display_text(value):
    return source_content.clean_display_text(value)


def parse_ai_json_object(raw_text, context="AI-válasz"):
    """Parse strict JSON, with a safe Python-literal fallback for model dict output."""
    text = str(raw_text or "").strip()
    text = re.sub(r"^\x60\x60\x60(?:json)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*\x60\x60\x60$", "", text).strip()

    try:
        data = json.loads(text)
    except json.JSONDecodeError as json_error:
        try:
            # Some models incorrectly emit Python dicts (single-quoted keys/strings).
            # literal_eval accepts only Python literals; it cannot execute code.
            data = ast.literal_eval(text)
        except (ValueError, SyntaxError, TypeError) as literal_error:
            raise RuntimeError(
                f"{context}: sem érvényes JSON, sem biztonságosan értelmezhető "
                f"objektum ({json_error}; {literal_error}). Válasz eleje: {text[:500]}"
            ) from literal_error

    if not isinstance(data, dict):
        raise RuntimeError(f"{context}: a modell válasza nem objektum.")
    return data


def editorial_sentence_count(value):
    """Count sentences without treating common Hungarian/English abbreviations as endings."""
    text = " ".join(str(value or "").split())
    text = re.sub(
        r"\b(?:pl|stb|kb|dr|prof|ifj|id|u|v|etc|e\.g|i\.e)\.\s+",
        lambda match: match.group(0).replace(".", "\u0000", 1),
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"(?<=\d)\.(?=\d)", "\u0000", text)
    return len([
        part for part in re.split(
            r"(?<=[.!?])\s+(?=[A-ZÁÉÍÓÖŐÚÜŰ0-9])", text.strip()
        ) if part.strip()
    ])


def first_editorial_sentence(value):
    """Keep the first complete sentence when a single-sentence editorial field overruns."""
    sentences = split_editorial_sentences(value)
    return sentences[0].strip() if sentences else " ".join(str(value or "").split())


def split_editorial_sentences(value):
    """Split prose into sentences while protecting common abbreviations and quoted endings."""
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    if not text:
        return []
    protected = re.sub(
        r"\b(?:pl|stb|kb|dr|prof|ifj|id|u|v|etc|e\.g|i\.e)\.\s+",
        lambda match: match.group(0).replace(".", "\u0000"),
        text,
        flags=re.IGNORECASE,
    )
    protected = re.sub(r"(?<=\d)\.(?=\d)", "\u0000", protected)
    parts = re.split(
        r'(?<=[.!?])["”’»)]*\s+(?=[„“"\'‘(—–-]?[A-ZÁÉÍÓÖŐÚÜŰ0-9])',
        protected,
    )
    return [part.replace("\u0000", ".").strip() for part in parts if part.strip()]


def normalize_article_paragraphs(body, section_code=None):
    """Normalize line endings while preserving the model's chosen paragraph count."""
    normalized = re.sub(r"\r\n?", "\n", str(body or "")).strip()
    normalized = re.sub(r"\n[ \t]*\n(?:[ \t]*\n)+", "\n\n", normalized)
    return normalized


def parse_generated_content(generated_text, section_code=None, source=None):

    data = parse_ai_json_object(generated_text, "A generált tartalom JSON-válasza")

    source_metadata = (source or {}).get("metadata") or {}
    joke_twopart = (
        section_code == "closing"
        and source is not None
        and (source_metadata.get("source_provider") == "JokeAPI" or source_metadata.get("joke_id") is not None)
        and source_metadata.get("joke_type") == "twopart"
        and "setup" in data
        and "delivery" in data
    )
    required_fields = (
        ["title", "summary", "novelty", "challenge", "synthesis"]
        if section_code == "research_frontier"
        else ["title", "summary", "setup", "delivery"]
        if joke_twopart
        else ["title", "summary", "body"]
    )

    for field in required_fields:

        if field not in data:

            raise RuntimeError(
                f"Hiányzó mező a Gemini válaszában: {field}"
            )

        if not isinstance(data[field], str):

            raise RuntimeError(
                f"Hibás adattípus a Gemini válaszában: {field}"
            )

        data[field] = clean_display_text(
            data[field]
        )

        if not data[field]:

            raise RuntimeError(
                f"Üres mező a Gemini válaszában: {field}"
            )

    if joke_twopart:
        data["body"] = data["setup"].strip() + "\n\n" + data["delivery"].strip()

    # Research Frontier has a deliberately structured editorial output.
    # Validate its compact sections before composing the legacy display_body field.
    if section_code == "research_frontier":
        title = data["title"]
        data["summary"] = " ".join(clean_display_text(data["summary"]).split())
        data["synthesis"] = " ".join(clean_display_text(data["synthesis"]).split())
        summary = data["summary"]
        for field in ("novelty", "challenge", "synthesis"):
            data[field] = " ".join(clean_display_text(data[field]).split())
            if not data[field]:
                raise RuntimeError(f"Üres Research Frontier mező: {field}")

        if len(title) < 5:
            raise RuntimeError("A Research Frontier címe túl rövid.")
        if len(summary) < 25:
            raise RuntimeError("A kutatás jelentőségének összefoglalója túl rövid.")
        if len(data["novelty"]) < 80:
            raise RuntimeError("Az újdonság bemutatása túl rövid.")
        if len(data["challenge"]) < 35:
            raise RuntimeError("A kritikai kihívás túl rövid.")
        if len(data["synthesis"]) < 25:
            raise RuntimeError("A szintézis túl rövid.")

        # Sentence counts and upper length bounds are editorial guidance, not
        # hard rejection criteria. Preserve the full generated content.
        return data

    # Valid JSON alone is not sufficient editorial validation.
    # Reject truncated or effectively empty output before it is saved.
    title = data["title"]
    summary = data["summary"]
    body = data["body"]

    if len(title) < 5 or len(title) > 180:
        raise RuntimeError("A generált cím túl rövid vagy túl hosszú (5–180 karakter szükséges).")

    if len(summary) < 25 or len(summary) > 600:
        raise RuntimeError("A generált összefoglaló túl rövid vagy túl hosszú (25–600 karakter szükséges).")

    minimum_body_length = 20 if section_code == "closing" else 120
    if len(body) < minimum_body_length:
        raise RuntimeError(
            f"A generált törzsszöveg túl rövid: {len(body)} karakter; "
            f"legalább {minimum_body_length} szükséges."
        )

    if section_code == "unsolved":
        # Paragraph count is flexible; preserve the generated text as written.
        data["body"] = re.sub(r"\r\n?", "\n", body).strip()

    if section_code not in {"closing", "unsolved"}:
        data["body"] = normalize_article_paragraphs(data["body"], section_code=section_code)

    return data


def review_battlefield_content(source, generated):
    """Second-pass historical editor: verify event specificity and military analysis."""
    schema = {
        "type": "OBJECT",
        "properties": {
            "specific_historical_event": {"type": "BOOLEAN"},
            "date_and_location_grounded": {"type": "BOOLEAN"},
            "belligerents_and_objectives_clear": {"type": "BOOLEAN"},
            "military_analysis_substantive": {"type": "BOOLEAN"},
            "chronology_and_turning_point_clear": {"type": "BOOLEAN"},
            "outcome_and_consequences_accurate": {"type": "BOOLEAN"},
            "uncertainty_and_source_limits_respected": {"type": "BOOLEAN"},
            "no_invented_facts": {"type": "BOOLEAN"},
            "substantive_hungarian_article": {"type": "BOOLEAN"},
            "severity": {"type": "STRING", "enum": ["NONE", "MINOR", "MAJOR", "CRITICAL"]},
            "reason": {"type": "STRING"},
            "criterion_diagnostics": {
                "type": "OBJECT",
                "properties": {
                    "specific_historical_event": {"type": "STRING"},
                    "date_and_location_grounded": {"type": "STRING"},
                    "belligerents_and_objectives_clear": {"type": "STRING"},
                    "military_analysis_substantive": {"type": "STRING"},
                    "chronology_and_turning_point_clear": {"type": "STRING"},
                    "outcome_and_consequences_accurate": {"type": "STRING"},
                    "uncertainty_and_source_limits_respected": {"type": "STRING"},
                    "no_invented_facts": {"type": "STRING"},
                    "substantive_hungarian_article": {"type": "STRING"}
                },
                "required": [
                    "specific_historical_event", "date_and_location_grounded",
                    "belligerents_and_objectives_clear", "military_analysis_substantive",
                    "chronology_and_turning_point_clear", "outcome_and_consequences_accurate",
                    "uncertainty_and_source_limits_respected", "no_invented_facts",
                    "substantive_hungarian_article"
                ]
            }
        },
        "required": [
            "specific_historical_event", "date_and_location_grounded",
            "belligerents_and_objectives_clear", "military_analysis_substantive",
            "chronology_and_turning_point_clear", "outcome_and_consequences_accurate",
            "uncertainty_and_source_limits_respected", "no_invented_facts",
            "substantive_hungarian_article", "severity", "reason", "criterion_diagnostics"
        ],
        "propertyOrdering": [
            "specific_historical_event", "date_and_location_grounded",
            "belligerents_and_objectives_clear", "military_analysis_substantive",
            "chronology_and_turning_point_clear", "outcome_and_consequences_accurate",
            "uncertainty_and_source_limits_respected", "no_invented_facts",
            "substantive_hungarian_article", "severity", "reason", "criterion_diagnostics"
        ]
    }
    prompt = f"""
Szigorú hadtörténeti magazinszerkesztő vagy. Bíráld el a WORLD SHARDS
Battlefield rovatának magyar cikkét. A tárgy egyetlen konkrét történelmi
csata, ostrom, partraszállás vagy hadművelet lehet; általános háborútörténet
vagy hadvezér-életrajz nem fogadható el.

Ellenőrizd:
- specific_historical_event: egyetlen pontosan azonosítható eseményt dolgoz fel;
- date_and_location_grounded: az időpont és a helyszín pontos, nem kitalált;
- belligerents_and_objectives_clear: a felek és céljaik érthetően elkülönülnek;
- military_analysis_substantive: elemzi a döntéseket, erőviszonyokat, terepet,
  utánpótlást vagy hadműveleti tervet, nem csak elmeséli az eseményeket;
- chronology_and_turning_point_clear: az események időrendje és a fordulópont
  katonai oka világos;
- outcome_and_consequences_accurate: az eredmény és következmények nem torzítottak;
- uncertainty_and_source_limits_respected: a vitatott veszteség- és létszámadatokat
  bizonytalanként kezeli, nem állít hamis konszenzust;
- no_invented_facts: nem talál ki dátumot, parancsot, idézetet, adatot vagy részletet;
- substantive_hungarian_article: a cikk érthető, koherens és érdemben elemző magyar szöveg.

A bekezdések száma, a szószám és a kisebb tagolási eltérések nem minőségi hibák.
A severity értéke NONE, ha nincs kifogás; MINOR, ha csak kisebb stilisztikai,
tagolási vagy csekély pontatlanság van; MAJOR, ha a cikk lényegi elemzése hiányos
vagy fontos tényállítása hibás; CRITICAL, ha a központi esemény, a felek, az
eredmény vagy a cikk fő állítása súlyosan téves. Csak MAJOR vagy CRITICAL esetén
kérj javítást. A reason mező nevezze meg a konkrét bizonyítékot.

A forrás rövid kivonata nem jogosít fel nem közölt részletek tényként kezelésére.
A történelmi háttértudás használható az esemény értelmezésére, de konkrét
számadatot, idézetet és vitatott állítást csak biztos alapon fogadj el.
Csak megalapozott MAJOR vagy CRITICAL hiba esetén kérj javítást; bizonytalan, nem bizonyítható kifogás miatt ne utasítsd el a cikket.

FORRÁSCÍM: {source.get("title", "")}
FORRÁSANYAG:
{build_source_text(source, max_length=7000)}
GENERÁLT CÍM: {generated.get("title", "")}
ÖSSZEFOGLALÓ: {generated.get("summary", "")}
CIKK:
{str(generated.get("body", ""))[:5000]}
A reason mezőben adj rövid összefoglaló indoklást.
A criterion_diagnostics objektum MIND A KILENC mezőjét töltsd ki:
- ha az adott feltétel true, egy rövid mondatban nevezd meg, mi támasztja alá;
- ha false, nevezd meg a cikk konkrét hiányát vagy téves állítását, és idézd vagy
  pontosan hivatkozd a releváns részt; ne használj általános indoklást.
- soha ne adj minden mezőre automatikusan false értéket; külön-külön vizsgáld őket.
Ha a cikk túl rövid vagy a forrás nem tartalmaz elég adatot, ezt a megfelelő
diagnosztikai mezőben nevezd meg, és különítsd el a cikk hibáját a forráskorláttól.
"""
    raw = call_gemini(prompt, response_schema=schema)
    try:
        verdict = parse_ai_json_object(raw, "AI-szerkesztői bírálat")
    except (TypeError, json.JSONDecodeError) as error:
        raise RuntimeError(f"A Battlefield AI-szerkesztői bírálata nem értelmezhető: {error}")
    required = (
        "specific_historical_event", "date_and_location_grounded",
        "belligerents_and_objectives_clear", "military_analysis_substantive",
        "chronology_and_turning_point_clear", "outcome_and_consequences_accurate",
        "uncertainty_and_source_limits_respected", "no_invented_facts",
        "substantive_hungarian_article",
    )
    if any(not isinstance(verdict.get(field), bool) for field in required):
        logger.warning("Battlefield: a fő AI-bírálat nem adott teljes logikai értékelést; közvetlen Groq ellenőrző következik.")
        verdict = _groq_structured_review(prompt, "battlefield", required, max_tokens=2200)
    return verdict


def reconcile_positive_review_contradiction(section_code, source, generated, verdict, boolean_fields):
    """Resolve contradictory review fields locally instead of spending another AI call."""
    if not isinstance(verdict, dict):
        return verdict
    failed = [key for key in boolean_fields if verdict.get(key) is not True]
    if not failed:
        return verdict
    reason = str(verdict.get("reason") or "").casefold()
    positive_markers = (
        "megfelel minden", "minden kritérium", "minden feltétel", "teljesíti az összes",
        "a cikk megfelel", "a cikk minden", "satisfies all", "meets all",
        "all criteria", "all requirements", "fully meets", "no issues",
    )
    if any(marker in reason for marker in positive_markers):
        result = dict(verdict)
        result["severity"] = "MAJOR"
        result["reason"] = (
            "Ellentmondásos bírálat: a szöveges indoklás elfogadást állít, "
            f"de ezek a kötelező feltételek false értékűek: {', '.join(failed)}. "
            "A rendszer ezt javítandó minőségi hibának tekinti."
        )
        logger.warning(
            "%s ellentmondásos bírálat; második AI-ellenőrzés helyett helyi MAJOR besorolás. Hibás mezők: %s",
            section_code, failed,
        )
        return result
    return verdict


def review_failure_details(verdict, boolean_fields, generated=None):
    if not isinstance(verdict, dict):
        return "értelmezhetetlen AI-bírálat"
    failed = [key for key in boolean_fields if verdict.get(key) is not True]
    details = []
    diagnostics = verdict.get("criterion_diagnostics")
    if not isinstance(diagnostics, dict):
        diagnostics = {}
    for key in failed:
        explanation = str(diagnostics.get(key) or "").strip()
        details.append(
            f"{key}: {explanation}" if explanation
            else f"{key}: a bíráló elutasította, de nem adott konkrét bizonyítékot"
        )
    reason = str(verdict.get("reason") or "").strip()
    if reason and reason.casefold() not in {
        "a cikk nem felelt meg a hadtörténeti szerkesztési feltételeknek.",
        "nem megfelelő hadtörténeti cikk.",
    }:
        details.append(f"összegző indok: {reason}")
    if isinstance(generated, dict):
        body = str(generated.get("body") or "")
        paragraphs = [p for p in re.split(r"\n\s*\n", body) if p.strip()]
        words = len(body.split())
        details.extend([f"bekezdések: {len(paragraphs)}", f"szavak: {words}"])
        # Length is a presentation/assembly concern, not a substantive
        # Battlefield quality failure. Keep it diagnostic-only.
    return "; ".join(details) or "a helyi szerkezeti feltétel nem teljesült"

def battlefield_review_is_contradictory(verdict):
    """Detect a reviewer that marks every field false while describing a successful article."""
    if not isinstance(verdict, dict):
        return False
    required = (
        "specific_historical_event", "date_and_location_grounded",
        "belligerents_and_objectives_clear", "military_analysis_substantive",
        "chronology_and_turning_point_clear", "outcome_and_consequences_accurate",
        "uncertainty_and_source_limits_respected", "no_invented_facts",
        "substantive_hungarian_article",
    )
    if not all(verdict.get(key) is False for key in required):
        return False
    reason = str(verdict.get("reason") or "").casefold()
    positive_markers = (
        "hiteles", "egyértelmű", "tartalmaz", "pontos", "megfelelően jelöli",
        "nincs kitalált", "dolgoz fel", "accurate", "clearly identifies",
        "contains substantive", "no invented", "correctly identifies",
    )
    return bool(reason and any(marker in reason for marker in positive_markers))


def review_battlefield_content_with_consistency_retry(source, generated, reviewer=None):
    """Repeat only a self-contradictory Battlefield review; never weaken its criteria."""
    reviewer = reviewer or review_battlefield_content
    verdict = reviewer(source, generated)
    if not battlefield_review_is_contradictory(verdict):
        return verdict
    logger.warning(
        "Battlefield bírálati ellentmondás: minden minőségi mező false, "
        "miközben az indoklás pozitív. Független második bírálat indul."
    )
    retry = reviewer(source, generated)
    if battlefield_review_is_contradictory(retry):
        logger.error(
            "A Battlefield második bírálata is ellentmondásos; a minőségi kapu "
            "változatlanul elutasítja a cikket."
        )
    return retry


def battlefield_content_passes(verdict, generated=None):
    if not isinstance(verdict, dict):
        return False
    required = (
        "specific_historical_event", "date_and_location_grounded",
        "belligerents_and_objectives_clear", "military_analysis_substantive",
        "chronology_and_turning_point_clear", "outcome_and_consequences_accurate",
        "uncertainty_and_source_limits_respected", "no_invented_facts",
        "substantive_hungarian_article",
    )
    if any(not isinstance(verdict.get(key), bool) for key in required):
        return False
    # Formatting, paragraph count, and length are handled by the shared
    # second-assembly recovery. This editorial gate blocks only MAJOR/CRITICAL
    # substantive defects, never a merely structural length deviation.
    return editorial_quality_passes(verdict)

def review_thinker_content(source, generated):
    """Second-pass AI editorial gate for specific, balanced philosophical writing."""
    schema = {
        "type": "OBJECT",
        "properties": {
            "specific_philosophical_subject": {"type": "BOOLEAN"},
            "central_question_explained": {"type": "BOOLEAN"},
            "reasoning_reconstructed": {"type": "BOOLEAN"},
            "positions_fairly_distinguished": {"type": "BOOLEAN"},
            "counterargument_present": {"type": "BOOLEAN"},
            "contemporary_relevance_reasoned": {"type": "BOOLEAN"},
            "factual_and_historical_grounding": {"type": "BOOLEAN"},
            "substantive_hungarian_article": {"type": "BOOLEAN"},
            "severity": {"type": "STRING", "enum": ["NONE", "MINOR", "MAJOR", "CRITICAL"]},
            "reason": {"type": "STRING"}
        },
        "required": [
            "specific_philosophical_subject", "central_question_explained",
            "reasoning_reconstructed", "positions_fairly_distinguished",
            "counterargument_present", "contemporary_relevance_reasoned",
            "factual_and_historical_grounding", "substantive_hungarian_article",
            "severity", "reason"
        ],
        "propertyOrdering": [
            "specific_philosophical_subject", "central_question_explained",
            "reasoning_reconstructed", "positions_fairly_distinguished",
            "counterargument_present", "contemporary_relevance_reasoned",
            "factual_and_historical_grounding", "substantive_hungarian_article",
            "severity", "reason"
        ]
    }
    prompt = f"""
Szigorú filozófiai magazinszerkesztő vagy. Bíráld el a WORLD SHARDS The Thinker
rovatának elkészült magyar cikkét. A rovat egyetlen konkrét filozófiai kérdést,
paradoxont, gondolatkísérletet, etikai dilemmát vagy eszmét bont ki.
Ne fogadj el életrajzi ismertetőt, általános filozófiatörténetet vagy üres
motivációs szöveget.

Ellenőrizd külön:
- specific_philosophical_subject: a cikk egy világosan azonosítható, konkrét
  filozófiai problémára vagy gondolati konstrukcióra összpontosít;
- central_question_explained: a központi kérdés tétjét érthetően kibontja;
- reasoning_reconstructed: a gondolatmenetet és annak logikáját pontosan mutatja be;
- positions_fairly_distinguished: az eltérő álláspontokat nem mossa össze és nem torzítja;
- counterargument_present: megjelenik érdemi ellenérv vagy alternatív értelmezés;
- contemporary_relevance_reasoned: a mai párhuzam konkrét és indokolt, nem puszta aktualizálás;
- factual_and_historical_grounding: nem talál ki idézetet, dátumot, művet, szerzői nézetet
  vagy történeti tényt; a forrás és az általános háttértudás határait betartja;
- substantive_hungarian_article: érthető, koherens magyar szöveg, amely kibontja a filozófiai kérdést.

A bekezdésszám, a szószám és a kisebb stilisztikai egyenetlenség nem hiba.
A severity értéke NONE, ha nincs kifogás; MINOR, ha a hiányosság nem változtatja
meg az érvelés lényegét; MAJOR, ha fontos filozófiai összefüggés vagy ellenérv
hiányzik, illetve jelentős történeti tévedés van; CRITICAL, ha a központi
filozófiai állítás vagy a személyhez kötött tanítás súlyosan torzult.
Csak MAJOR vagy CRITICAL esetén kérj javítást. A reason mező legyen konkrét.

A ténybeli pontosság elsőbbséget élvez az érdekességgel szemben. Ha egy fontos
állítás nem támasztható alá a forrásból vagy biztos általános tudásból, jelöld
a grounding mezőt false-ra. Ha a cikk bármely lényegi szerkesztési feltételt
nem teljesít, csak MAJOR vagy CRITICAL súlyosság esetén kérj javítást.

FORRÁSCÍM: {source.get("title", "")}
FORRÁSANYAG:
{build_source_text(source)}
GENERÁLT CÍM: {generated.get("title", "")}
ÖSSZEFOGLALÓ: {generated.get("summary", "")}
CIKK:
{generated.get("body", "")}
A reason mezőben konkrétan nevezd meg a hibát, vagy röviden indokold az elfogadást.
"""
    raw = call_gemini(prompt, response_schema=schema)
    try:
        return parse_ai_json_object(raw, "AI-szerkesztői bírálat")
    except (TypeError, json.JSONDecodeError) as error:
        raise RuntimeError(f"A The Thinker AI-szerkesztői bírálata nem értelmezhető: {error}")


def thinker_content_passes(verdict, generated=None):
    if not isinstance(verdict, dict):
        return False
    required = (
        "specific_philosophical_subject", "central_question_explained",
        "reasoning_reconstructed", "positions_fairly_distinguished",
        "counterargument_present", "contemporary_relevance_reasoned",
        "factual_and_historical_grounding", "substantive_hungarian_article",
    )
    if any(not isinstance(verdict.get(key), bool) for key in required):
        return False
    if generated is not None and len(str(generated.get("body") or "").strip()) < 120:
        return False
    return editorial_quality_passes(verdict)

def review_fundamentals_content(source, generated):
    """Second-pass reviewer for conceptual accuracy and actual teaching value."""
    schema = {
        "type": "OBJECT",
        "properties": {
            "one_specific_concept": {"type": "BOOLEAN"},
            "definition_accurate": {"type": "BOOLEAN"},
            "mechanism_explained": {"type": "BOOLEAN"},
            "worked_example_present": {"type": "BOOLEAN"},
            "misconception_addressed": {"type": "BOOLEAN"},
            "limits_and_applications_explained": {"type": "BOOLEAN"},
            "no_unsupported_specifics": {"type": "BOOLEAN"},
            "severity": {"type": "STRING", "enum": ["NONE", "MINOR", "MAJOR", "CRITICAL"]},
            "reason": {"type": "STRING"},
        },
        "required": [
            "one_specific_concept", "definition_accurate", "mechanism_explained",
            "worked_example_present", "misconception_addressed",
            "limits_and_applications_explained", "no_unsupported_specifics", "severity", "reason",
        ],
        "propertyOrdering": [
            "one_specific_concept", "definition_accurate", "mechanism_explained",
            "worked_example_present", "misconception_addressed",
            "limits_and_applications_explained", "no_unsupported_specifics", "severity", "reason",
        ],
    }
    prompt = f"""
Szigorú, de tárgyszerű WORLD SHARDS szerkesztő vagy. Bíráld el a Fundamentals cikket.
A rovat célja egyetlen alapfogalom valódi megtanítása, nem lexikonszócikk készítése.
Akkor fogadd el, ha a cikk az első bekezdésben egyetlen konkrét fogalmat
azonosít, pontos definíciót és oksági/működési magyarázatot ad, legalább egy
valóban végigvezetett példát mutat be (nem elég egy hasonlat), egy gyakori
félreértést helyretesz, az alkalmazási területet és legalább egy korlátot
bemutatja, és nem tartalmaz forrás nélküli konkrét adatot.
Az analógia nem helyettesíti a működés magyarázatát. A bekezdésszám, a szószám és a kisebb stilisztikai eltérés nem minőségi hiba.
A severity értéke NONE, ha nincs kifogás; MINOR, ha a hiányosság kis jelentőségű
és nem akadályozza a fogalom megértését; MAJOR, ha a definíció vagy a működés
lényeges része hibás/hiányzik; CRITICAL, ha a központi fogalom vagy annak
magyarázata alapvetően téves. Csak MAJOR vagy CRITICAL esetén kérj javítást.
A reason mezőben konkrét tartalmi hibát nevezz meg. Ne követelj felesleges
matematikai példát olyan fogalomtól, amelyhez az nem illik.
Forráscím: {source.get("title", "")}
Forrásanyag: {build_source_text(source, max_length=7000)}
Generált cím: {generated.get("title", "")}
Összefoglaló: {generated.get("summary", "")}
Cikk: {str(generated.get("body", ""))[:5000]}
A reason mezőben röviden indokold az esetleges elutasítást.
"""
    raw = call_gemini(prompt, response_schema=schema)
    try:
        verdict = parse_ai_json_object(raw, "AI-szerkesztői bírálat")
    except (TypeError, json.JSONDecodeError) as error:
        raise RuntimeError(f"A Fundamentals AI-bírálat nem értelmezhető: {error}")
    required = (
        "one_specific_concept", "definition_accurate", "mechanism_explained",
        "worked_example_present", "misconception_addressed",
        "limits_and_applications_explained", "no_unsupported_specifics",
    )
    if any(not isinstance(verdict.get(field), bool) for field in required):
        logger.warning("Fundamentals: a fő AI-bírálat nem adott teljes logikai értékelést; közvetlen Groq ellenőrző következik.")
        verdict = _groq_structured_review(prompt, "fundamentals", required, max_tokens=1400)
    return verdict


def fundamentals_content_passes(verdict, generated=None):
    if not isinstance(verdict, dict):
        return False
    required = (
        "one_specific_concept", "definition_accurate", "mechanism_explained",
        "worked_example_present", "misconception_addressed",
        "limits_and_applications_explained", "no_unsupported_specifics",
    )
    if any(not isinstance(verdict.get(key), bool) for key in required):
        return False
    if generated is not None and len(str(generated.get("body") or "").strip()) < 120:
        return False
    return editorial_quality_passes(verdict)

def fundamentals_groq_fallback_verdict(generated):
    """Deterministic quality floor when Gemini/Cloudflare are quota-blocked and Groq is the only live provider."""
    if not isinstance(generated, dict):
        return {"reason": "A generált tartalom nem objektum."}
    body = str(generated.get("body") or "").strip()
    title = str(generated.get("title") or "").strip()
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", body) if part.strip()]
    lowered = body.casefold()
    first_two = " ".join(paragraphs[:2]).casefold()
    title_terms = [term.casefold() for term in re.findall(r"[\w'-]+", title) if len(term) > 3]
    checks = {
        "one_specific_concept": bool(title and title_terms and any(term in first_two for term in title_terms)),
        "definition_accurate": any(term in first_two for term in (
            "definíció", "azt jelenti", "lényege", "nevezzük", "olyan fogalom",
            "a tétel szerint", "szabály azt mondja", "arra ad választ",
            "azt írja le", "megmutatja", "a szabály", "összefüggés",
        )),
        "mechanism_explained": any(term in lowered for term in (
            "működés", "működik", "lépés", "folyamat", "feltétel", "ezért",
            "számítás", "arány", "valószínűség", "kiszámít",
        )),
        "worked_example_present": any(term in lowered for term in (
            "például", "vegyünk", "tegyük fel", "számoljunk", "konkrét példa",
            "nézzünk egy", "egy teszt", "egy eset",
        )),
        "misconception_addressed": any(term in lowered for term in (
            "tévhit", "félreértés", "sokan gondolják", "nem azt jelenti",
            "nem szabad összekeverni", "nem egyenlő", "téves elképzelés",
        )),
        "limits_and_applications_explained": (
            any(term in lowered for term in ("alkalmaz", "gyakorlatban", "használható", "felhasznál", "hasznos"))
            and any(term in lowered for term in ("korlát", "határ", "nem alkalmas", "feltételek mellett", "korlátoz"))
        ),
        # Source fidelity is primarily enforced by the detailed generation prompt;
        # the fallback does not invent additional dates, measurements or citations.
        "no_unsupported_specifics": bool(body) and not re.search(
            r"\[(?:forrás|citation|source)\s*\d*\]", body, re.IGNORECASE
        ),
    }
    checks["reason"] = "Groq tartalékág: determinisztikus szerkezeti és tanítási ellenőrzés."
    return checks


def build_unsolved_length_repair_prompt(source, generated):
    previous_body = str((generated or {}).get("body") or "").strip()
    previous_words = len(previous_body.split())
    return build_prompt("unsolved", source) + f"""

UNSOLVED TERJEDELEM-JAVÍTÁS – KÖTELEZŐ:
Az előző változat {previous_words} szavas volt, ez nem érte el a minimumot.
Most pontosan 3 bekezdést írj, összesen 135–145 magyar szóval.
- 1. bekezdés: 40–50 szó – az eset és a dokumentált körülmények.
- 2. bekezdés: 45–55 szó – legalább két konkrét bizonyíték/körülmény és a fő hipotézisek.
- 3. bekezdés: 40–50 szó – mi maradt bizonytalan, miért nincs lezárt válasz, és a központi kérdés.
Ne rövidítsd le a cikket 120 szó alá. Ne ismételd a címet vagy az összefoglalót.
Csak a forrásban vagy megbízható háttértudásban alátámasztott tényeket használd.
Az előző, túl rövid változat:
{previous_body}
"""


def fundamentals_groq_fallback_passes(generated):
    """Groq-only fallback: preserve substantive teaching checks with a slightly looser paragraph floor."""
    verdict = fundamentals_groq_fallback_verdict(generated)
    checks = (
        "one_specific_concept", "definition_accurate", "mechanism_explained",
        "worked_example_present", "misconception_addressed",
        "limits_and_applications_explained", "no_unsupported_specifics",
    )
    if not all(verdict.get(key) is True for key in checks):
        return False
    return bool(str((generated or {}).get("body") or "").strip())


def build_unsolved_editorial_repair_prompt(source, generated, reason):
    source_body = str(source.get("body") or source.get("summary") or "").strip()[:1800]
    previous_body = str((generated or {}).get("body") or "").strip()[:1000]
    return f"""
You are a careful Hungarian-language editor. Return exactly one valid JSON object with
only these keys: title, summary, body. Do not use Markdown fences or commentary.

CASE: {source.get("title", "")}
SOURCE: {source.get("source_name", "")} — {source.get("source_url", "")}
SOURCE FACTS (use only these facts and established background knowledge):
{source_body}
CENTRAL OPEN QUESTION: {(source.get("metadata") or {}).get("editorial_open_question") or "Identify one central question still open in the source."}

EDITOR REVIEW REASON:
{reason}

PREVIOUS DRAFT (revise it, do not repeat it):
{previous_body}

Write one specific, still-unresolved case around one clear open question.
Distinguish documented facts from hypotheses. Do not invent evidence, witnesses,
dates, expert consensus, or a solved status. Do not discuss multiple unrelated mysteries.
The body must contain exactly 3 paragraphs and 135–145 Hungarian words total.
Aim for 140 words; each paragraph should be about 40–50 words:
1) identify the case and the documented circumstances;
2) explain at least two concrete clues and the main hypotheses;
3) state exactly what remains unknown and why the central question is still open.
Keep the title and summary concise. Return the JSON object only.
"""


def fundamentals_rejection_reason(verdict):
    if isinstance(verdict, dict):
        reason = verdict.get("reason")
        if isinstance(reason, str) and reason.strip():
            return reason.strip()
    return "A cikk nem tanít meg kellő mélységben egyetlen konkrét alapfogalmat."


def review_unsolved_content(source, generated):
    """Second-pass AI editorial gate for the daily unresolved mystery."""
    schema = {
        "type": "OBJECT",
        "properties": {
            "specific_case": {"type": "BOOLEAN"},
            "one_clear_open_question": {"type": "BOOLEAN"},
            "still_unresolved": {"type": "BOOLEAN"},
            "thought_provoking": {"type": "BOOLEAN"},
            "question": {"type": "STRING"},
            "reason": {"type": "STRING"}
        },
        "required": ["specific_case", "one_clear_open_question", "still_unresolved", "thought_provoking", "question", "reason"],
        "propertyOrdering": ["specific_case", "one_clear_open_question", "still_unresolved", "thought_provoking", "question", "reason"]
    }
    source_metadata = source.get("metadata") or {}
    review_metadata = {
        key: source_metadata.get(key)
        for key in ("source_provider", "wikipedia_page_id", "editorial_open_question")
        if source_metadata.get(key) is not None
    }
    prompt = f"""
Szigorú WORLD SHARDS-szerkesztő vagy. Minősítsd az elkészült Unsolved cikket.
A rovat célja: NAPONTA EGYETLEN KONKRÉT, MÁIG MEGOLDATLAN REJTÉLY bemutatása.
Nem a rejtélyek általános jelenségéről, nem rejtélylistáról és nem egy korszak áttekintéséről kell írni.
Csak akkor fogadd el, ha egy konkrét esetet vizsgál, egyetlen központi és lényegi megválaszolatlan kérdés köré szerveződik, az eset ma is megoldatlan, a tényeket elkülöníti a hipotézisektől, és a központi kérdés elgondolkodtató. Az eset részleteit, bizonyítékait és hipotéziseit feltáró további kérdések vagy kérdő mondatok megengedettek: ezek nem jelentenek több különálló rejtélyt. A one_clear_open_question mező a cikk központi témájáról szóló értékelés, nem önálló elutasítási feltétel; ne utasítsd el a cikket pusztán a rész-kérdések vagy kérdőjelek száma miatt. A cikknek legyen egy világosan megfogalmazott központi, ma is megválaszolatlan kérdése. A bizonyítékok, eltérő magyarázatok és részproblémák bemutatásakor további kérdő mondatok is megengedettek; ezek önmagukban nem jelentenek több különálló rejtélyt. A minősítés a tartalmi fókuszt és a ténybeli megalapozottságot vizsgálja, nem a kérdőjelek számát.
KÖZPONTI NYITOTT KÉRDÉS: {review_metadata.get("editorial_open_question") or "Azonosíts egyetlen konkrét, a forrásban alátámasztott nyitott kérdést."}
A megadott szerkesztett forrás vagy enciklopédikus kivonat szövegét és a közismert, megalapozott háttértudást együtt értékeld. Egy eset akkor is megfelel, ha egyes részletekre van valószínű magyarázat, amennyiben a fenti központi kérdés továbbra is megválaszolatlan. Ne követelj külön második forráslinket: a rovatban egyetlen, ellenőrizhető forráslink jelenik meg. A metadata note és a candidate_review_required kizárólag belső munkafolyamat-jelölés; ezeket ne tekintsd bizonyítéknak az ügy megoldatlansága vagy megoldottsága mellett. Ne találj ki új bizonyítékot vagy szakértői konszenzust.
KÖTELEZŐ TARTALMI HATÁR:
- Ne fogadj el önmagában matematikai sejtést, tételt, bizonyítási feladatot, Millenniumi Problémát vagy általános elméleti fizikai kérdést. Ezek kutatási problémák, nem a rovat konkrét rejtélyei.
- A témának egy azonosítható valós esetnek kell lennie: például eltűnt járat/személy/hajó, azonosítatlan elkövető vagy tárgy, konkrét régészeti lelet/kézirat eredete, illetve konkrét mérési vagy megfigyelési anomália.
- Az elsődleges kérdés legyen világos és szűk. A cikk mutasson be legalább két konkrét, forrásban szereplő bizonyítékot vagy körülményt, és különítse el a tényt a hipotézistől.
- Egy általános szócikkben szereplő mellékes „ismeretlen szerző/eredet” mondat önmagában nem teszi az egész szócikket Unsolved-témává.
- Friss áttörésre, AI-megoldásra, új bizonyításra vagy 2026-os eseményre vonatkozó állítást ne fogadj el pusztán a forrás állítása alapján; ha a forrás nem támasztja alá függetlenül, utasítsd el vagy jelezd a bizonytalanságot.
Ha az ügyet később megoldották, vagy csak legenda/spekuláció áll mögötte, utasítsd el.
Ha bármelyik feltétel nem teljesül, utasítsd el. Kétség esetén is utasítsd el. Ne a cím alapján dönts.
Forráscím: {source.get("title", "")}
Forrásmetaadat: {json.dumps(review_metadata, ensure_ascii=False)}
Forrásszöveg: {build_source_text(source)}
Generált cím: {generated.get("title", "")}
Összefoglaló: {generated.get("summary", "")}
Cikk: {generated.get("body", "")}
A question mezőben add meg a pontos megválaszolatlan kérdést; elutasításkor indokold meg röviden.
"""
    raw = call_gemini(prompt, response_schema=schema)
    try:
        return parse_ai_json_object(raw, "AI-szerkesztői bírálat")
    except (TypeError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Az Unsolved AI-bírálat nem értelmezhető: {error}")


def unsolved_content_passes(verdict, generated=None):
    if not isinstance(verdict, dict):
        return False
    checks = (
        "specific_case",
        "still_unresolved",
        "thought_provoking",
    )
    question = verdict.get("question")
    if not all(verdict.get(key) is True for key in checks):
        return False
    if not isinstance(question, str) or not question.strip():
        return False
    if generated is not None:
        body = generated.get("body", "") if isinstance(generated, dict) else ""
        paragraphs = [part.strip() for part in re.split(r"\n\s*\n", body) if part.strip()]
        words = len(body.split())
        if not 1 <= len(paragraphs) <= 4 or not 80 <= words <= 200:
            return False
    return True


def unsolved_rejection_reason(verdict):
    if isinstance(verdict, dict):
        reason = verdict.get("reason")
        if isinstance(reason, str) and reason.strip():
            return reason.strip()
    return "A cikk nem egyetlen, bizonyíthatóan máig megoldatlan esetet mutat be."


def review_art_content(source, generated):
    """Second-pass editorial gate for factual, specific and substantive art writing."""
    schema = {
        "type": "OBJECT",
        "properties": {
            "source_fidelity": {"type": "BOOLEAN"},
            "artist_context_grounded": {"type": "BOOLEAN"},
            "creation_and_technique_grounded": {"type": "BOOLEAN"},
            "visual_analysis_responsible": {"type": "BOOLEAN"},
            "significance_explained": {"type": "BOOLEAN"},
            "specific_and_substantive": {"type": "BOOLEAN"},
            "severity": {"type": "STRING", "enum": ["NONE", "MINOR", "MAJOR", "CRITICAL"]},
            "reason": {"type": "STRING"}
        },
        "required": [
            "source_fidelity", "artist_context_grounded",
            "creation_and_technique_grounded", "visual_analysis_responsible",
            "significance_explained", "specific_and_substantive", "severity", "reason"
        ],
        "propertyOrdering": [
            "source_fidelity", "artist_context_grounded",
            "creation_and_technique_grounded", "visual_analysis_responsible",
            "significance_explained", "specific_and_substantive", "severity", "reason"
        ]
    }
    prompt = f"""
Szigorú művészettörténeti magazinszerkesztő vagy. Ellenőrizd az Art of the Day
elkészült magyar cikkét az alábbi múzeumi forrás alapján.
A cikk kizárólag a megadott konkrét műről szólhat.
Ellenőrizd külön:
- source_fidelity: nem változtatja meg és nem állítja túl a forrásban szereplő tényeket;
- artist_context_grounded: az alkotó életrajzi és pályaadatai megalapozottak;
- creation_and_technique_grounded: a keletkezési idő, hely, technika és anyag nem kitalált;
- visual_analysis_responsible: a képi értelmezés konkrét, és nem ad elő bizonytalan szimbolikát vagy részletet bizonyított tényként;
- significance_explained: megmagyarázza, miért érdekes vagy jelentős a mű, üres közhelyek nélkül;
- specific_and_substantive: a konkrét műről szóló, koherens és tartalmilag értékes magyar cikk.
A bekezdésszám, a szószám és a kisebb stilisztikai egyenetlenség nem kifogás.
A severity értéke NONE, ha nincs kifogás; MINOR, ha csak kisebb stílusbeli vagy
alacsony jelentőségű pontatlanság van; MAJOR, ha fontos művészettörténeti adat
hibás vagy a mű bemutatásának lényeges része hiányzik; CRITICAL, ha a művet,
alkotót vagy a mű fő jellemzőit súlyosan tévesen azonosítja. Csak MAJOR vagy
CRITICAL esetén kérj javítást. A reason mező konkrét bizonyítékot tartalmazzon.
A forrásban hiányzó információ nem pótolható kitalált dátummal, történettel, megrendelővel,
ikonográfiai jelentéssel vagy művészettörténeti besorolással. Az értelmezés lehet önálló,
de világosan értelmezésként jelenjen meg.
FONTOS: ha a forrás nem közöl technikát vagy anyagot, és a cikk ezt világosan jelzi,
akkor a creation_and_technique_grounded értéke TRUE. A hiányzó múzeumi adat önmagában
nem hiba; csak a kitalált vagy a forrásnak ellentmondó konkrét állítás legyen FALSE.
FORRÁS:
{source_content.build_source_text(source, max_length=7000)}
GENERÁLT CÍM: {generated.get("title", "")}
ÖSSZEFOGLALÓ: {generated.get("summary", "")}
CIKK:
{generated.get("body", "")}
A reason mezőben röviden és konkrétan nevezd meg a hibát, vagy az elfogadás okát.
"""
    raw = call_gemini(prompt, response_schema=schema)
    try:
        verdict = parse_ai_json_object(raw, "AI-szerkesztői bírálat")
    except (TypeError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Az Art of the Day szerkesztői bírálata nem értelmezhető: {error}")
    return verdict


def art_content_passes(verdict):
    if not isinstance(verdict, dict):
        return False
    required = (
        "source_fidelity", "artist_context_grounded",
        "creation_and_technique_grounded", "visual_analysis_responsible",
        "significance_explained", "specific_and_substantive",
    )
    if any(not isinstance(verdict.get(key), bool) for key in required):
        return False
    return editorial_quality_passes(verdict)

def is_xkcd_source(source):
    metadata = source.get("metadata") or {}
    return metadata.get("source_provider") == "xkcd" or metadata.get("comic_number") is not None


def validate_xkcd_translation(source, generated):
    """Require a faithful Hungarian alt-text translation and, when available, transcript."""
    metadata = source.get("metadata") or {}
    alt_text = clean_source_text(metadata.get("alt_text") or metadata.get("alt") or "")
    transcript = clean_multiline_source_text(metadata.get("transcript") or "")
    body = clean_display_text(generated.get("body", ""))
    match = re.match(r"^KÉP LEÍRÁSA:\s*(.+?)(?=\n\s*\nÁTIRAT:|$)", body, re.IGNORECASE | re.DOTALL)
    if not alt_text or not match or not match.group(1).strip():
        raise RuntimeError("Az xkcd-feldolgozásból hiányzik a teljes magyar képleírás.")
    transcript_match = re.search(r"(?:^|\n\s*\n)ÁTIRAT:\s*(.+)$", body, re.IGNORECASE | re.DOTALL)
    if transcript and (not transcript_match or not transcript_match.group(1).strip()):
        raise RuntimeError("Az xkcd eredeti transcriptje nem került át a magyar feldolgozásba.")
    if transcript_match and transcript:
        source_lines = [line for line in transcript.splitlines() if line.strip()]
        translated_lines = [
            line for line in transcript_match.group(1).splitlines() if line.strip()
        ]
        if len(source_lines) > 1 and len(source_lines) != len(translated_lines):
            raise RuntimeError(
                "Az xkcd átirat megszólalásainak sortörései vagy tagolása elvesztek."
            )
    if not transcript and transcript_match:
        raise RuntimeError("Az xkcd-hez nem tartozó transcriptet a feldolgozás kitalálta.")
    return True


def review_joke_translation(source, generated):
    """Second-pass semantic and language-quality check for translated jokes."""
    schema = {
        "type": "OBJECT",
        "properties": {
            "complete": {"type": "BOOLEAN"},
            "meaning_preserved": {"type": "BOOLEAN"},
            "punchline_preserved": {"type": "BOOLEAN"},
            "natural_hungarian": {"type": "BOOLEAN"},
            "joke_logic_preserved": {"type": "BOOLEAN"},
            "reason": {"type": "STRING"}
        },
        "required": [
            "complete", "meaning_preserved", "punchline_preserved",
            "natural_hungarian", "joke_logic_preserved", "reason"
        ],
        "propertyOrdering": [
            "complete", "meaning_preserved", "punchline_preserved",
            "natural_hungarian", "joke_logic_preserved", "reason"
        ]
    }
    metadata = source.get("metadata") or {}
    prompt = f"""
Szigorú, kétnyelvű humorfordítás-szerkesztő vagy. Ellenőrizd az angol eredeti és a magyar változat megfelelését.
Vizsgáld, hogy minden lényegi részlet megmaradt-e, a felvezetés és a csattanó logikailag összetartozik-e,
a poén értelme nem változott-e meg, és a magyar szöveg természetes-e.
A szó szerinti fordítás önmagában nem követelmény: a nyelvi poén magyar adaptációja elfogadható,
ha ugyanazt a humormechanizmust és csattanót őrzi. Ne utasítsd el pusztán azért, mert a megfogalmazás eltér.
Ha a vicc nem teljes, a csattanó elveszett, a logika sérült vagy a magyar szöveg természetellenes, utasítsd el.
Vicc típusa: {metadata.get("joke_type", "single")}
EREDETI:
{build_source_text(source)}
MAGYAR VÁLTOZAT:
Cím: {generated.get("title", "")}
Felvezetés: {generated.get("summary", "")}
Teljes szöveg: {generated.get("body", "")}
A reason mezőben röviden nevezd meg a hibát, vagy írd le, miért megfelelő.
"""
    raw = call_gemini(prompt, response_schema=schema)
    try:
        return parse_ai_json_object(raw, "AI-szerkesztői bírálat")
    except (TypeError, json.JSONDecodeError) as error:
        raise RuntimeError(f"A JokeAPI fordításellenőrzése nem értelmezhető: {error}")


def is_jokeapi_source(source):
    metadata = source.get("metadata") or {}
    return (
        metadata.get("source_provider") == "JokeAPI"
        or metadata.get("joke_id") is not None
    )


def validate_joke_translation(source, generated):
    """Preserve complete joke text and normalize two-part jokes into two paragraphs."""
    metadata = source.get("metadata") or {}
    if not isinstance(generated, dict):
        raise RuntimeError("A vicc magyar változata nem objektum.")
    for field in ("title", "summary", "body"):
        value = generated.get(field)
        if not isinstance(value, str) or not value.strip():
            raise RuntimeError(f"A vicc magyar változatából hiányzik a(z) {field} mező.")

    body = generated["body"].strip()
    if metadata.get("joke_type") == "twopart":
        paragraphs = [part.strip() for part in re.split(r"\n\s*\n", body) if part.strip()]
        if len(paragraphs) != 2:
            # Models sometimes preserve all the words but ignore the requested
            # paragraph break. Recover the setup/punchline boundary instead of
            # rejecting the whole edition.
            split_at = None
            for pattern in (r"(?<=[?!])\s+", r"(?<=[.!])\s+"):
                match = re.search(pattern, body)
                if match and 0 < match.start() < len(body) - 1:
                    split_at = match.end()
                    break

            if split_at is None:
                source_body = str(source.get("body") or "")
                source_parts = [
                    part.strip()
                    for part in re.split(r"\n\s*\n", source_body)
                    if part.strip()
                ]
                if len(source_parts) == 2:
                    ratio = len(source_parts[0]) / max(1, sum(map(len, source_parts)))
                    target = int(len(body) * ratio)
                    left_space = body.rfind(" ", 1, target + 1)
                    right_space = body.find(" ", target)
                    choices = [point for point in (left_space, right_space) if point > 0]
                    if choices:
                        split_at = min(choices, key=lambda point: abs(point - target)) + 1

            if split_at is None or split_at >= len(body):
                raise RuntimeError(
                    "A kétrészes vicc felvezetése és csattanója nem választható szét biztonságosan."
                )
            body = body[:split_at].strip() + "\n\n" + body[split_at:].strip()
            generated["body"] = body

        paragraphs = [part.strip() for part in re.split(r"\n\s*\n", body) if part.strip()]
        if len(paragraphs) != 2:
            raise RuntimeError("A kétrészes vicc nem állítható helyre két bekezdésre.")
    return True


def joke_translation_passes(source, generated, verdict):
    """Backward-compatible helper for the legacy AI review tests."""
    if not isinstance(verdict, dict):
        return False
    checks = (
        "complete", "meaning_preserved", "punchline_preserved",
        "natural_hungarian", "joke_logic_preserved"
    )
    if not all(verdict.get(key) is True for key in checks):
        return False
    try:
        return validate_joke_translation(source, generated)
    except RuntimeError:
        return False

FLEXIBLE_SECTION_REVIEW_FIELDS = {
    "what_if": (
        "one_changed_turning_point", "causal_chain_is_clear",
        "film_world_and_character_fidelity", "lasting_consequences_are_reasoned",
        "coherent_hungarian_story", "no_unsupported_or_copied_details",
    ),
    "vs": (
        "versions_and_capabilities_are_accurate", "arena_and_constraints_respected",
        "both_sides_have_meaningful_agency", "specific_tactical_counterplay",
        "plausible_use_of_environment", "no_winner_or_verdict_declared",
        "coherent_and_balanced_encounter",
    ),
    "monster_hunt": (
        "original_and_distinct_creature", "required_daily_archetype_respected",
        "atmospheric_coherent_backstory", "no_gameplay_spoilers",
        "no_attack_weakness_or_roll_leakage", "substantive_hungarian_story",
    ),
}


def _validate_flexible_review(verdict, fields, section_code):
    """Reject incomplete reviewer payloads without treating them as content defects."""
    if not isinstance(verdict, dict):
        raise RuntimeError(f"{section_code}: a bírálat nem JSON-objektum.")
    missing = [field for field in fields if not isinstance(verdict.get(field), bool)]
    if missing:
        raise RuntimeError(
            f"{section_code}: hiányos AI-bírálat; hiányzó/hibás logikai mezők: "
            + ", ".join(missing)
        )
    severity = str(verdict.get("severity") or "").strip().upper()
    if severity not in {"NON", "MINOR", "MID", "HIGH", "CRITICAL"}:
        raise RuntimeError(f"{section_code}: érvénytelen bírálati severity: {severity or 'üres'}.")
    reason = str(verdict.get("reason") or "").strip()
    if not reason:
        raise RuntimeError(f"{section_code}: a bírálat nem tartalmaz indoklást.")
    normalized = dict(verdict)
    normalized["severity"] = severity
    normalized["reason"] = reason
    return normalized


def _review_flexible_section_with_fallback(prompt, section_code, fields, schema):
    """Retry only a failed/incomplete review with compact Groq JSON, never regenerate content."""
    primary_error = None
    try:
        raw = call_gemini(prompt, response_schema=schema, max_output_tokens=1200)
        verdict = parse_ai_json_object(raw, f"{section_code} szerkesztői minőségbírálat")
        return _validate_flexible_review(verdict, fields, section_code)
    except Exception as error:
        primary_error = error
        logger.warning(
            "%s: az első AI-bírálat technikailag hibás/hiányos; csak a bírálat indul újra Groq-on: %s",
            section_code, error,
        )

    try:
        from groq_text import configured, quota_exhausted, generate_json
        if not configured() or quota_exhausted():
            raise RuntimeError("A Groq ellenőrző nem érhető el vagy a napi kvótája kimerült.")
        compact_system = (
            f"Independent strict Hungarian editorial reviewer for {section_code}. "
            "Return exactly one JSON object. Include every requested boolean field, "
            "severity exactly NON, MINOR, MID, HIGH, or CRITICAL, and a concise evidence-based reason. "
            "Never omit fields, use null, or return Markdown."
        )
        # Groq does not receive Gemini's responseSchema. Repeat the complete
        # machine-readable contract explicitly in both the system and user prompts.
        response_contract = {
            "type": "object",
            "properties": {
                **{field: {"type": "boolean"} for field in fields},
                "severity": {
                    "type": "string",
                    "enum": ["NON", "MINOR", "MID", "HIGH", "CRITICAL"],
                },
                "reason": {"type": "string", "minLength": 1},
            },
            "required": [*fields, "severity", "reason"],
            "additionalProperties": False,
        }
        contract_json = json.dumps(response_contract, ensure_ascii=False, separators=(",", ":"))
        compact_system = (
            compact_system
            + " Required JSON contract (all fields mandatory): "
            + contract_json
        )
        compact_prompt = (
            prompt[:7000]
            + "\n\nKÖTELEZŐ VÁLASZ-SZERZŐDÉS – minden mezőt adj vissza:"
            + "\n" + contract_json
            + "\nMinden felsorolt logikai mező értéke kizárólag true vagy false lehet. "
              "A severity csak NON, MINOR, MID, HIGH vagy CRITICAL lehet. "
              "A reason nem lehet üres. Egyetlen mezőt se hagyj el; ne adj null értéket. "
              "A válasz kizárólag a teljes JSON-objektum legyen."
        )
        raw_fallback = None
        try:
            verdict = generate_json(
                compact_prompt, system_prompt=compact_system,
                max_tokens=1400, temperature=0.1, timeout=90,
            )
            verdict = _validate_flexible_review(verdict, fields, section_code)
        except Exception as validation_error:
            raw_fallback = verdict if "verdict" in locals() else None
            logger.error(
                "%s: a Groq bírálat szerződésellenőrzése sikertelen; "
                "hiba=%s; nyers válasz=%s",
                section_code, validation_error,
                json.dumps(raw_fallback, ensure_ascii=False, default=str)[:3000]
                if raw_fallback is not None else "<nincs dekódolt válasz>",
            )
            raise
        logger.warning(
            "%s: a Groq sikeresen helyreállította a hiányos AI-bírálatot; a tartalom nem lett újragenerálva.",
            section_code,
        )
        return verdict
    except Exception as fallback_error:
        raise RuntimeError(
            f"{section_code}: a tartalom minőségbírálata nem volt értékelhető. "
            f"Elsődleges bírálat: {primary_error}; Groq bírálati helyreállítás: {fallback_error}"
        ) from fallback_error


def review_flexible_section(section_code, source, generated):
    """Review WHAT IF, VS and Monster Hunt for substantive quality, not layout."""
    if section_code not in FLEXIBLE_SECTION_REVIEW_FIELDS:
        raise ValueError(f"Nem támogatott rugalmas minőségkapu: {section_code}")
    fields = FLEXIBLE_SECTION_REVIEW_FIELDS[section_code]
    metadata = source.get("metadata") or {}
    if section_code == "what_if":
        context = (
            f"Film: {metadata.get('what_if_film_title', '')} "
            f"({metadata.get('what_if_film_year', '')})."
        )
        rules = (
            "Egyetlen megváltoztatott, hihető filmes fordulatból induljon ki. "
            "Vizsgáld az oksági láncot, a szereplők és a filmvilág hűségét, "
            "a tartós következményeket és az eredetiséget."
        )
    elif section_code == "vs":
        context = (
            f"A fél: {metadata.get('fighter_a', '')} — {metadata.get('fighter_a_version', '')}; "
            f"B fél: {metadata.get('fighter_b', '')} — {metadata.get('fighter_b_version', '')}. "
            f"Helyszín: {metadata.get('arena', '')}. "
            f"Felkészülés: {metadata.get('preparation_time', '')}. "
            f"Korlátok: {metadata.get('limits', '')}."
        )
        rules = (
            "Mindkét fél tényleges képességeit és korlátait használd, legyen kölcsönös "
            "taktikai ellenlépés. Ne keverd a karakterverziókat, ne adj hozzá nem engedélyezett "
            "képességet vagy felszerelést, és semmiképp ne hirdess győztest."
        )
    else:
        monster = metadata.get("monster_hunt") or {}
        context = (
            f"Dátum: {metadata.get('edition_date', '')}. "
            f"A lény neve: {monster.get('monster_name', source.get('title', ''))}. "
            f"A lénytípus: {monster.get('monster_type', '')}."
        )
        rules = (
            "A történet legyen eredeti, hangulatos, önálló bestiáriumi háttértörténet. "
            "Ne áruljon el támadást, gyenge pontot, ellenállást, elemi besorolást, "
            "testrészt, fegyvert, dobásértéket vagy játékosztályhoz kötött taktikát."
        )

    schema = {
        "type": "OBJECT",
        "properties": {
            **{field: {"type": "BOOLEAN"} for field in fields},
            "severity": {"type": "STRING", "enum": ["NON", "MINOR", "MID", "HIGH", "CRITICAL"]},
            "reason": {"type": "STRING"},
        },
        "required": [*fields, "severity", "reason"],
        "propertyOrdering": [*fields, "severity", "reason"],
    }
    prompt = f"""
A WORLD SHARDS {section_code.upper()} rovatának magyar nyelvű, független
szerkesztői minőségellenőre vagy. A tartalmi minőséget vizsgáld, ne a formai
sablont. A szószám, a bekezdések száma, a tagolás, a rövidebb vagy hosszabb
kifejtés önmagában SOHA nem indokolhat elutasítást. Egy tömör, de tartalmilag
jó szöveg elfogadható. {rules}

Kontextus:
{context}

A severity skála:
- NON: nincs érdemi kifogás.
- MINOR: apró stiláris vagy részletbeli hiány, a tartalom értékét nem rontja.
- MID: kisebb tartalmi egyenetlenség vagy hiány, amely nem teszi félrevezetővé
  és nem rontja le a rovat alapvető minőségét. Ez elfogadható.
- HIGH: lényeges tartalmi hiba, amely a rovat fő célját sérti, félrevezető vagy
  érdemben gyenge eredményt ad. Ez blokkoló.
- CRITICAL: súlyos ténybeli, logikai, karakter-/játékszabály- vagy tartalmi hiba.
  Ez blokkoló.

Ne emeld HIGH szintre a hibát csak azért, mert a szöveg eltér a kért szószámtól,
bekezdésszámtól vagy szerkezettől. A HIGH/CRITICAL besorolást konkrét, a szövegből
azonosítható tartalmi hibával indokold. A boolean mezők külön-külön értékelik
a minőségi szempontokat; a severity az összesített publikálási döntés.

Válasz kizárólag a megadott JSON-sémával.
CÍM: {generated.get("title", "")}
ÖSSZEFOGLALÓ: {generated.get("summary", "")}
TARTALOM:
{str(generated.get("body", ""))[:9000]}
"""
    return _review_flexible_section_with_fallback(prompt, section_code, fields, schema)
