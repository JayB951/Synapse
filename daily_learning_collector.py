"""Date-stable Language of the Day and independently reviewed CISA challenge."""
import hashlib
import json
import logging
import os
from datetime import datetime
from urllib.parse import quote
from zoneinfo import ZoneInfo

import requests
from resilient_storage import create_resilient_client
from edition_schedule import edition_manifest, CISA_DOMAIN_WEIGHTS, CISA_DOMAIN_NAMES
from groq_text import configured as groq_configured, quota_exhausted as groq_quota_exhausted, generate_json as groq_generate_json
from world_shards.ai_gateway import generate_cloudflare_text, cloudflare_quota_exhausted, mark_cloudflare_quota_exhausted

LOG = logging.getLogger("daily-learning")
TZ = ZoneInfo("Europe/Budapest")
HEADERS = {"User-Agent": "WORLD-SHARDS/1.0 (daily educational editorial)"}
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
GEMINI_FALLBACK = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite")
LAST_CISA_GENERATION_PROVIDER = None
LANGUAGE_MEDIA = {
    "egyptian": "https://commons.wikimedia.org/wiki/Special:FilePath/Ankh_(SVG)_01.svg",
    "quenya": "https://commons.wikimedia.org/wiki/Special:FilePath/Tengwar_alphabet_with_row_and_column_headings.svg",
    "klingon": "https://commons.wikimedia.org/wiki/Special:FilePath/KLI_pIqaD.svg",
}
LANGUAGE_IMAGE_ATTRIBUTION = {
    "egyptian": "Alexi Helligar – CC BY-SA 3.0, Wikimedia Commons",
    "quenya": "Chiswick Chap, Matharon és BlownIntoSpace – CC BY-SA 4.0, Wikimedia Commons",
    "klingon": "Lieven – közkincs (public domain), Wikimedia Commons",
}
LANGUAGE_SOURCE = {
    "egyptian": "https://commons.wikimedia.org/wiki/File:Ankh_(SVG)_01.svg",
    "quenya": "https://commons.wikimedia.org/wiki/File:Tengwar_alphabet_with_row_and_column_headings.svg",
    "klingon": "https://commons.wikimedia.org/wiki/File:KLI_pIqaD.svg",
}

LANGUAGE_ENTRIES = {
    "egyptian": {
        "title": "𓋹 – az élet jele az óegyiptomi írásban",
        "summary": "Az ankh jel az élet fogalmához kapcsolódik; hangértéke és szójelként való használata is van.",
        "body": (
            "AZ ALAK ÉS A JELENTÉS\n"
            "A 𓋹 jel a Gardiner-féle jeljegyzék S34 jele, hagyományos neve ankh. "
            "Az óegyiptomi ꜥnḫ szó jelentése „élni”, illetve főnévként „élet”. "
            "A jel legismertebb ikonográfiai szerepe az élet és az életadás jelképe.\n\n"
            "MIT JELÖL A JEL?\n"
            "Nem helyes egyszerűen úgy leírni, hogy minden hieroglifa egy hangot vagy egy teljes szót jelent. "
            "Az egyiptomi írásban léteztek egyhangú, két- és háromhangú fonogramok, szójelek és "
            "determinativumok. Az ankh jel a ꜥnḫ hangsort jelölő fonogramként, illetve az „élet” "
            "szó logogramjaként is használható. A determinativumok ezzel szemben hangtalan "
            "osztályozó jelek: segítenek megadni, milyen jelentéskörbe tartozik az adott szó.\n\n"
            "NYELVTANI ÉS NYELVTÖRTÉNETI HÁTTÉR\n"
            "A ꜥnḫ az egyiptomi gyök mássalhangzóit tudományos átírásban jelöli. "
            "A magánhangzókat az írás rendszerint nem rögzítette teljes pontossággal, ezért "
            "a modern „ankh” kiejtés konvencionális olvasat, nem hangfelvétel az ókorból. "
            "A szó igei és főnévi használata az élet, életben levés és életadás jelentésmezőjéhez kapcsolódik.\n\n"
            "HOL TALÁLKOZUNK VELE?\n"
            "A jel templomi és sírművészeti ábrázolásokon is gyakori: istenek gyakran tartják "
            "az ankh-t az uralkodó orra elé, az élet átadásának képi gesztusaként. "
            "A konkrét jelenet jelentését mindig a teljes felirat és képi környezet alapján kell értelmezni."
        ),
        "image_alt": "Az ankh, az óegyiptomi életjel",
        "source_name": "Wikimedia Commons – Ankh (SVG) 01.svg",
    },
    "quenya": {
        "title": "Elen – „csillag” Quenyául",
        "summary": "Az elen Tolkien Quenya nyelvének „csillag” jelentésű szava; alakja a tünde nyelvek hangtani és ragozási rendszerébe illeszkedik.",
        "body": (
            "A SZÓ\n"
            "A Quenya elen jelentése „csillag”. Tolkien nyelvtervezésében a szó nem puszta "
            "fantázianév: egy nagyobb, rokon alakokat és hangtani mintákat összekapcsoló "
            "tünde nyelvi rendszer része.\n\n"
            "NYELVTANI FELÉPÍTÉS\n"
            "Az elen főnév. A Quenya többes szám egyik alapvető jelölője az -i végződés; "
            "a szó többes száma ezért eleni. A végződés nem külön szó, hanem a főnévhez "
            "kapcsolódó nyelvtani morféma. A Quenya többes számképzése azonban nem minden "
            "főnévnél mechanikusan azonos: a szóvégi hangok és a nyelvtörténeti alakok is számítanak.\n\n"
            "KIEJTÉS ÉS ÍRÁS\n"
            "A Quenya magánhangzói tisztán, nagyjából az olasz vagy magyar magánhangzókhoz "
            "hasonlóan ejtendők; az e rövid, tiszta hang. Az elen két szótagja: e-len. "
            "Tolkien a Quenyát többféle írásrendszerrel, köztük a Tengwarral is leírta. "
            "A Tengwar nem egyszerű, egyetlen betű–egyetlen hang megfeleltetésű ábécé: "
            "az egyes használati módokban a mássalhangzókat és magánhangzókat eltérően jelölik.\n\n"
            "ETIMOLÓGIA ÉS NYELVI KAPCSOLATOK\n"
            "Az elen az eldarin nyelvek közös csillag-szókincséhez tartozik; rokon alakjai "
            "Tolkien több nyelvi rétegében is megjelennek. A Quenya és a Sindarin nem "
            "felcserélhető változatok: külön hangtani és nyelvtani fejlődéstörténetük van. "
            "Ezért egy Quenya alakot nem szabad automatikusan Sindarin szabályok szerint elemezni."
        ),
        "image_alt": "Tengwar írásminta Quenya módban",
        "source_name": "Wikimedia Commons – Tengwar alphabet chart.svg",
    },
    "klingon": {
        "title": "Qapla’ – siker és győzelem klingonul",
        "summary": "A Qapla’ a klingon nyelv ismert jókívánsága: sikert, eredményes küldetést kíván.",
        "body": (
            "A KIFEJEZÉS\n"
            "A Qapla’ (gyakran Qapla' alakban írva) jelentése „siker”, illetve a mindennapi "
            "használatban „sok sikert!”. A klingon nyelv neve tlhIngan Hol; a nyelvet Marc "
            "Okrand dolgozta ki a Star Trek világához, következetes hangtani és nyelvtani szabályokkal.\n\n"
            "KIEJTÉS\n"
            "A Q nagybetű nem díszítés: a klingon helyesírásban külön hangot jelöl, amely "
            "nem azonos a magyar k-val. A q és Q megkülönböztetése jelentésmegkülönböztető. "
            "A ’ aposztróf a glottális zárhangot jelöli, vagyis rövid hangelzárást a hangképzésben. "
            "A szó kiejtését ezért nem szabad egyszerűen magyar betűzéssel visszaadni.\n\n"
            "MORFOLÓGIA ÉS ETIMOLÓGIA\n"
            "A Qapla’ önálló lexikai egységként szerepel a klingon szókincsben. "
            "Nem bontom fel olyan toldalékokra, amelyekhez nincs megbízható nyelvtani alap: "
            "a hasonló hangzás önmagában nem bizonyít morfémahatárt. "
            "A klingon nyelvben a szóalkotás és a toldalékolás szabályozott, de az egyes "
            "szavak történeti eredetéről csak akkor állítható etimológia, ha azt a nyelv "
            "dokumentációja alátámasztja.\n\n"
            "ÍRÁSRENDSZER\n"
            "A latin betűs átírás a tanulás és a nyelvészeti leírás bevett formája. "
            "A pIqaD a klingonhoz társított íráskép neve, de a képernyőn látható díszítő "
            "feliratok nem mindig követnek egységes, nyelvileg teljes írásrendszert. "
            "A mellékelt KLI-tábla a Klingon Language Institute által használt pIqaD "
            "betűkészletet mutatja; ez nem jelenti azt, hogy minden Star Trek-produkció "
            "háttérfelirata ugyanazt a szabványt követi."
        ),
        "image_alt": "A Klingon Language Institute pIqaD betűkészletének táblázata",
        "source_name": "Wikimedia Commons – KLI pIqaD.svg",
    },
}


def get_client():
    return create_resilient_client(os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_SECRET_KEY"))


def gemini_json(prompt, temperature=0.2):
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY nincs beállítva.")
    last = None
    for model in (GEMINI_MODEL, GEMINI_FALLBACK):
        if not model:
            continue
        try:
            response = requests.post(
                "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent" % model,
                params={"key": key},
                headers=HEADERS,
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"responseMimeType": "application/json", "temperature": temperature},
                },
                timeout=90,
            )
            if response.status_code == 429:
                raise RuntimeError("Gemini kvótakorlát: " + response.text[:300])
            response.raise_for_status()
            raw = "".join(
                part.get("text", "")
                for part in response.json()["candidates"][0]["content"]["parts"]
            )
            return json.loads(raw)
        except Exception as exc:
            last = exc
            if "kvótakorlát" in str(exc):
                break
    raise RuntimeError("Gemini JSON-generálás sikertelen: %s" % last)


def groq_json(prompt, temperature=0.2):
    return groq_generate_json(
        prompt, system_prompt="You are a precise CISA exam-item author and reviewer. Return only valid JSON.",
        max_tokens=2600, temperature=temperature, timeout=90,
    )

def cloudflare_json(prompt, temperature=0.2):
    raw = generate_cloudflare_text(prompt, max_output_tokens=2800, temperature=temperature, quota_marker=mark_cloudflare_quota_exhausted)
    return json.loads(raw)

def generate_json(prompt, temperature=0.2, exclude_provider=None):
    """Use Gemini, Groq and Cloudflare; independent QA must use another provider."""
    global LAST_CISA_GENERATION_PROVIDER
    if exclude_provider == "gemini":
        providers = ("groq", "cloudflare")
    elif exclude_provider == "groq":
        providers = ("gemini", "cloudflare")
    elif exclude_provider == "cloudflare":
        providers = ("gemini", "groq")
    else:
        providers = ("gemini", "groq", "cloudflare")
    errors = []
    for provider in providers:
        try:
            if provider == "gemini":
                if not os.getenv("GEMINI_API_KEY"): continue
                result = gemini_json(prompt, temperature)
            elif provider == "groq":
                if not groq_configured() or groq_quota_exhausted(): continue
                result = groq_json(prompt, temperature)
            else:
                if not (os.getenv("CLOUDFLARE_ACCOUNT_ID") and os.getenv("CLOUDFLARE_API_TOKEN")) or cloudflare_quota_exhausted(): continue
                result = cloudflare_json(prompt, temperature)
            if exclude_provider is None:
                LAST_CISA_GENERATION_PROVIDER = provider
            return result, provider
        except Exception as exc:
            errors.append("%s: %s" % (provider, exc))
    raise RuntimeError("Nem érhető el megfelelő AI-szolgáltató: " + "; ".join(errors))
def choose_domain(edition_date):
    value = int(datetime.strptime(edition_date, "%Y-%m-%d").date().strftime("%j")) % 100
    cursor = 0
    for domain, weight in CISA_DOMAIN_WEIGHTS.items():
        cursor += weight
        if value < cursor:
            return domain
    return "5"


def question_fingerprint(question):
    normalized = " ".join(str(question).casefold().split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def generate_cisa_question(domain, edition_date, variation=0):
    prompt = (
        "Készíts EREDETI, magyar nyelvű, CISA-szintű IT audit vizsgakérdést. "
        "Ne másolj, ne parafrazálj és ne utánozz konkrét ISACA Review Manual vagy kérdésbank tételt. "
        "A tartalom a megadott domainhez illeszkedjen, egy valós audithelyzetből induljon. "
        "Négy válasz legyen (A-D), pontosan egy legjobb válasszal. A kérdés a LEGMEGFELELŐBB "
        "auditori lépésre vagy következtetésre kérdezzen rá. A rationale szakmai, konkrét és "
        "magyarázza el, miért jobb a helyes válasz a többi opciónál. Ne legyen trükkös vagy kétértelmű. "
        "Csak JSON: domain, topic, title, scenario, question, options (A-D), answer, rationale. "
        "A domain azonosítója: %s – %s. Kiadás dátuma: %s. "
        "A scenario legyen 90-150 szó, a rationale 100-160 szó. Variációs kulcs: %s."
    ) % (domain, CISA_DOMAIN_NAMES[domain], edition_date, variation)
    result, _provider = generate_json(prompt, temperature=0.45)
    required = ("topic", "title", "scenario", "question", "options", "answer", "rationale")
    if any(not str(result.get(key) or "").strip() for key in required):
        raise RuntimeError("Hiányos CISA kérdéskimenet.")
    options = result.get("options")
    if not isinstance(options, dict) or set(options) != {"A", "B", "C", "D"}:
        raise RuntimeError("A CISA kérdésnek pontosan A-D válaszlehetőségeket kell tartalmaznia.")
    answer = str(result.get("answer", "")).strip().upper()
    if answer not in options:
        raise RuntimeError("A CISA válaszkulcs nem A-D betű.")
    if len({str(value).strip().casefold() for value in options.values()}) != 4:
        raise RuntimeError("A CISA válaszlehetőségek nem egyediek.")
    scenario_words = len(str(result["scenario"]).split())
    rationale_words = len(str(result["rationale"]).split())
    question_words = len(str(result["question"]).split())
    if not 90 <= scenario_words <= 150:
        raise RuntimeError("A CISA audithelyzet terjedelme nem megfelelő: %s szó." % scenario_words)
    if not 100 <= rationale_words <= 160:
        raise RuntimeError("A CISA indoklás terjedelme nem megfelelő: %s szó." % rationale_words)
    if not 10 <= question_words <= 50:
        raise RuntimeError("A CISA kérdés megfogalmazása túl rövid vagy túl hosszú.")
    return result


def independently_review_question(question, domain):
    prompt = (
        "Független CISA-szakmai minőségellenőr vagy. Ne generálj új kérdést. "
        "Ellenőrizd a következő eredeti kérdést: szakmailag helyes-e, a megadott domainhez "
        "tartozik-e, pontosan egy válasz a legjobb-e, a válaszkulcs és az indoklás összhangban van-e, "
        "és a többi három válasz egyértelműen gyengébb-e. Ha bármelyik másik válasz is védhető, "
        "vagy hiányzik a szükséges feltétel, reject. Csak JSON: approved (boolean), "
        "best_answer (A-D), reason (rövid magyar indoklás). Domain: %s. Kérdésadatok: %s"
    ) % (domain, json.dumps(question, ensure_ascii=False))
    review, reviewer_provider = generate_json(prompt, temperature=0.0, exclude_provider=LAST_CISA_GENERATION_PROVIDER)
    if review.get("approved") is not True or not str(review.get("reason") or "").strip():
        raise RuntimeError("A független CISA ellenőrzés elutasította vagy nem indokolta: %s" % review.get("reason", "nincs indok"))
    if str(review.get("best_answer", "")).strip().upper() != str(question["answer"]).strip().upper():
        raise RuntimeError("A független ellenőr eltérő helyes választ jelölt meg.")
    review["reviewer_provider"] = reviewer_provider
    return review


def recent_cisa_fingerprints(client, limit=120):
    response = (
        client.table("shard_content_items").select("metadata")
        .eq("section_code", "cisa_daily_challenge")
        .order("collected_at", desc=True).limit(limit).execute()
    )
    return {
        (row.get("metadata") or {}).get("question_fingerprint")
        for row in (response.data or [])
        if (row.get("metadata") or {}).get("question_fingerprint")
    }
def save_record(client, record):
    meta = record["metadata"]
    code = record["section_code"]
    existing = (
        client.table("shard_content_items").select("id")
        .eq("section_code", code)
        .contains("metadata", {"edition_date": meta["edition_date"]})
        .limit(1).execute()
    )
    if existing.data:
        LOG.info("A napi %s rekord már létezik; változatlanul megőrzöm.", code)
        return
    client.table("shard_content_items").insert(record).execute()
    LOG.info("Napi rekord elmentve: %s – %s", code, record["title"])


def make_language_record(manifest):
    language = manifest["language"]
    entry = LANGUAGE_ENTRIES[language]
    return {
        "section_code": "language_of_the_day",
        "title": entry["title"],
        "summary": entry["summary"],
        "body": entry["body"],
        "source_name": entry["source_name"],
        "source_url": LANGUAGE_SOURCE[language],
        "source_language": "en",
        "image_url": LANGUAGE_MEDIA[language],
        "status": "candidate",
        "relevance_score": 100,
        "metadata": {
            "edition_date": manifest["edition_date"],
            "language_of_day": language,
            "preedited_record": True,
            "image_alt": entry["image_alt"],
            "image_attribution": LANGUAGE_IMAGE_ATTRIBUTION[language],
            "image_license": "https://creativecommons.org/licenses/by-sa/3.0/" if language == "egyptian" else "https://creativecommons.org/licenses/by-sa/4.0/" if language == "quenya" else "Public domain",
        },
    }


def make_cisa_record(manifest, recent_fingerprints=None):
    domain = choose_domain(manifest["edition_date"])
    recent_fingerprints = recent_fingerprints or set()
    question = None
    fingerprint = None
    for variation in range(3):
        try:
            candidate = generate_cisa_question(domain, manifest["edition_date"], variation)
            candidate_fingerprint = question_fingerprint(candidate["scenario"] + candidate["question"])
            if candidate_fingerprint not in recent_fingerprints:
                question, fingerprint = candidate, candidate_fingerprint
                break
            LOG.warning("CISA challenge duplicate detected; generating variation %s.", variation + 1)
        except Exception as exc:
            LOG.warning("CISA question attempt %s rejected: %s", variation + 1, exc)
    if question is None:
        raise RuntimeError("Három próbálkozás után is ismétlődő CISA kérdés született; publikálás helyett elutasítva.")
    review = independently_review_question(question, domain)
    options = question["options"]
    body = (
        "AUDITHELYZET\n%s\n\nKÉRDÉS\n%s\n\n"
        "VÁLASZLEHETŐSÉGEK\nA) %s\nB) %s\nC) %s\nD) %s\n\n"
        "HELYES VÁLASZ ÉS INDOKLÁS\n%s) %s\n\n%s"
    ) % (
        question["scenario"], question["question"],
        options["A"], options["B"], options["C"], options["D"],
        question["answer"], options[question["answer"]],
        question["rationale"], review["reason"],
    )
    return {
        "section_code": "cisa_daily_challenge",
        "title": question["title"],
        "summary": question["scenario"][:420],
        "body": body,
        "source_name": "WORLD SHARDS – eredeti CISA gyakorlókérdés",
        "source_url": "https://www.isaca.org/credentialing/cisa/cisa-exam-content-outline",
        "source_language": "hu",
        "status": "candidate",
        "relevance_score": 100,
        "metadata": {
            "edition_date": manifest["edition_date"],
            "cisa_domain": domain,
            "cisa_domain_name": CISA_DOMAIN_NAMES[domain],
            "cisa_domain_weight": CISA_DOMAIN_WEIGHTS[domain],
            "cisa_topic": question["topic"],
            "cisa_options": options,
            "cisa_answer": question["answer"],
            "cisa_rationale": question["rationale"],
            "cisa_independent_review": review,
            "question_fingerprint": fingerprint,
            "preedited_record": True,
        },
    }


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    edition_date = os.getenv("EDITION_DATE") or datetime.now(TZ).date().isoformat()
    manifest = edition_manifest(edition_date)
    client = get_client()
    save_record(client, make_language_record(manifest))
    try:
        record = make_cisa_record(manifest, recent_cisa_fingerprints(client))
        save_record(client, record)
    except Exception:
        LOG.exception("A CISA Daily Challenge nem ment át a generálási és független QA-kapun.")
        raise


if __name__ == "__main__":
    main()
