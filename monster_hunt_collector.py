"""Daily offline monster-hunt edition content for WORLD SHARDS."""
import base64
import hashlib
import json
import logging
import os
import random
from datetime import datetime
from zoneinfo import ZoneInfo

import requests
from resilient_storage import create_resilient_client
from gemini_budget import mark_quota_exhausted, quota_exhausted
from groq_text import configured as groq_configured, quota_exhausted as groq_quota_exhausted, generate_json as groq_generate_json
from ai_provider_fallback import configured as cloudflare_configured, generate_json as cloudflare_generate_json

LOGGER = logging.getLogger("world-shards-monster-hunt")
TIMEZONE = ZoneInfo("Europe/Budapest")
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
CLOUDFLARE_MODEL = "@cf/black-forest-labs/flux-1-schnell"

CLASSES = {
    "warrior": {
        "name": "Harcos",
        "attacks": [
            {"id": "iron_arc", "name": "Vasívű csapás", "description": "Széles, súlyos kardvágás, amely áttöri a védelmet."},
            {"id": "shield_breaker", "name": "Pajzszúzó roham", "description": "Vállal és pengével végrehajtott, megállíthatatlan előretörés."},
            {"id": "thunder_hammer", "name": "Mennydörgő pöröly", "description": "Kétkezes kalapácsütés, amely megremegteti a talajt."},
            {"id": "crimson_counter", "name": "Bíbor visszavágás", "description": "Kivárt pillanatban indított, pontos ellenütés."},
            {"id": "lion_leap", "name": "Oroszlánugrás", "description": "Magasból érkező, teljes testsúlyú csapás."},
            {"id": "last_stand", "name": "Utolsó őrszem", "description": "Rendíthetetlen, minden erőt egyetlen támadásba sűrítő döfés."},
        ],
    },
    "mage": {
        "name": "Mágus",
        "attacks": [
            {"id": "ember_lance", "name": "Parázsdárda", "description": "Sűrű tűzenergiából formált, izzó lövedék."},
            {"id": "frost_cage", "name": "Jégbörtön", "description": "Dermesztő rúnákból felépülő mágikus csapda."},
            {"id": "storm_orb", "name": "Vihargömb", "description": "Örvénylő villámokkal telített energiaszféra."},
            {"id": "void_pulse", "name": "Ürességhullám", "description": "A tér rezdülését meglovagló, sötét lökéshullám."},
            {"id": "solar_sigil", "name": "Nappecsét", "description": "Vakító fényből rajzolt, ősi mágikus jel."},
            {"id": "arcane_chain", "name": "Arkán lánc", "description": "Egymásba fonódó energiakötések gyors sorozata."},
        ],
    },
    "thief": {
        "name": "Tolvaj",
        "attacks": [
            {"id": "silent_needle", "name": "Néma tű", "description": "Egyetlen pontos szúrás a megfelelő pillanatban."},
            {"id": "shadow_step", "name": "Árnyéklépés", "description": "Megtévesztő helyváltoztatásból indított gyors támadás."},
            {"id": "venom_flick", "name": "Méregvillanás", "description": "Villámgyors pengeív, amely mérgezett pengét rejt."},
            {"id": "crescent_cut", "name": "Holdkaréj", "description": "Két rövid pengével rajzolt, ívelt vágás."},
            {"id": "smoke_ambush", "name": "Füstből érkező", "description": "Füstfüggöny mögül előtörő, váratlan rajtaütés."},
            {"id": "silver_feint", "name": "Ezüst csel", "description": "Hamis mozdulattal kicsalt védekezés után érkező döfés."},
        ],
    },
}


def _request_json(url, *, headers=None, payload=None, timeout=90):
    response = requests.post(url, headers=headers or {}, json=payload, timeout=timeout)
    if response.status_code >= 400:
        raise RuntimeError(f"API-hiba {response.status_code}: {response.text[:1200]}")
    data = response.json()
    if data.get("success") is False:
        raise RuntimeError(f"API-hiba: {json.dumps(data.get('errors') or data, ensure_ascii=False)[:1200]}")
    return data


def _offline_monster_story(edition_date):
    seed = int(hashlib.sha256(edition_date.encode("utf-8")).hexdigest()[:8], 16)
    names = ("Ködbe Zárt", "Hamuszívű", "Üvegerdői", "Fekete Derengésű", "Holdtalan")
    creatures = ("vándor", "őrző", "árnyjáró", "mélységlakó", "harangfaló")
    name = f"{names[seed % len(names)]} {creatures[(seed // 7) % len(creatures)]}"
    return {
        "title": name,
        "summary": "A régi határkövek között valami minden éjjel közelebb húzza az elnémult harangok hangját.",
        "story": (
            "A hegyek közötti ösvényen egykor minden falunak saját harangja szólt, mígnem egy tél után "
            "mindegyik egyszerre elnémult. Azóta a ködös estéken lépések hallatszanak a kövek mögül, "
            "de a nyomok mindig visszavezetnek ugyanahhoz az üres harangtoronyhoz. A lény nem vadászik "
            "azokra, akik eltévednek: inkább emlékeket gyűjt, és minden elvett emlékkel egyre pontosabban "
            "utánozza az emberi hangokat. Aki meghallja benne egy régen elveszített szerette hangját, "
            "annak különösen nehéz felismernie, mikor szólítja már a köd túloldaláról. Hajnalban a torony "
            "ismét üres, de a harang kötelén friss, sáros kéznyom marad."
        ),
        "image_prompt": (
            f"An original dark fantasy bestiary creature called {name}, solitary mysterious humanoid "
            "shadow creature near an abandoned stone bell tower in dense mountain fog, eerie muted "
            "moonlight, intricate organic details, cinematic painterly realism, highly detailed, "
            "single creature, no text, no letters, no watermark, square composition."
        ),
    }


def generate_monster_story(edition_date):
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    prompt = f"""
Készíts egy teljesen új, magyar nyelvű napi szörnyet a WORLD SHARDS fantasy minijátékához.
Dátum: {edition_date}
Válasz kizárólag JSON objektum legyen title, summary, story, image_prompt mezőkkel.
- title: rövid, eredeti, emlékezetes szörny-név, ne tartalmazza a dátumot.
- summary: egy rövid, hangulatos, spoilermentes felvezetés, legfeljebb 2 mondat.
- story: 90–130 magyar szó, atmoszférikus, önálló háttértörténet. Ne nevezd meg a Harcos, Mágus vagy Tolvaj támadásait. Ne utalj a győzelem módjára, gyenge pontra, ellenállásra, elemre, testrészre, fegyverre vagy dobásértékre. A történet nem rejtvény és nem adhat taktikai tippet.
- image_prompt: részletes, angol nyelvű képleírás, amely a szörny egyedi megjelenését mutatja be. Egyetlen lény legyen a képen, fantasy bestiary concept art, cinematic painterly realism, dramatic lighting, highly detailed, no text, no letters, no watermark, square composition.
A lény legyen eredeti, vizuálisan karakteres, ne ismert franchise szereplője.
"""
    schema = {
        "type": "OBJECT",
        "properties": {
            "title": {"type": "STRING"}, "summary": {"type": "STRING"},
            "story": {"type": "STRING"}, "image_prompt": {"type": "STRING"},
        },
        "required": ["title", "summary", "story", "image_prompt"],
    }
    errors = []
    models = list(dict.fromkeys(
        model.strip() for model in (MODEL, os.getenv("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite"))
        if model and model.strip()
    )) if api_key and not quota_exhausted() else []
    for model in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        payload = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.9, "responseMimeType": "application/json", "responseSchema": schema},
        }
        try:
            response = _request_json(url, headers={"Content-Type": "application/json", "x-goog-api-key": api_key}, payload=payload)
            raw = "".join(part.get("text", "") for part in response["candidates"][0]["content"]["parts"] if part.get("text")).strip()
            result = json.loads(raw)
            if not isinstance(result, dict):
                raise RuntimeError("A Gemini szörnyadata nem JSON objektum.")
            for field in ("title", "summary", "story", "image_prompt"):
                if not isinstance(result.get(field), str) or not result[field].strip():
                    raise RuntimeError(f"A Gemini szörnyadata hiányos: {field}")
            LOGGER.info("Napi szörnyvadászat: Gemini modell sikeres: %s", model)
            return result
        except Exception as error:
            detail = str(error)
            errors.append(f"Gemini {model}: {detail}")
            if "429" in detail and any(marker in detail.lower() for marker in ("free_tier_requests", "quota exceeded", "per day limit", "daily limit")):
                mark_quota_exhausted(detail)
                LOGGER.warning("Napi szörnyvadászat: Gemini napi kvóta kimerült.")
                break
            LOGGER.warning("Napi szörnyvadászat: Gemini-hiba (%s): %s", model, error)

    if cloudflare_configured():
        try:
            result = cloudflare_generate_json(prompt, system_prompt="Készíts eredeti magyar fantasy bestiárium-szöveget. Csak JSON objektumot adj vissza.", max_tokens=1200, temperature=0.9, timeout=120)
            for field in ("title", "summary", "story", "image_prompt"):
                if not isinstance(result.get(field), str) or not result[field].strip():
                    raise RuntimeError(f"A Cloudflare szörnyadata hiányos: {field}")
            LOGGER.warning("Napi szörnyvadászat: Cloudflare fallback sikeres.")
            return result
        except Exception as error:
            errors.append(f"Cloudflare: {error}")
            LOGGER.warning("Napi szörnyvadászat: Cloudflare fallback sikertelen: %s", error)

    if groq_configured() and not groq_quota_exhausted():
        try:
            result = groq_generate_json(prompt, system_prompt="Készíts eredeti magyar fantasy bestiárium-szöveget. Csak JSON objektumot adj vissza.", max_tokens=1200, temperature=0.9, timeout=90)
            for field in ("title", "summary", "story", "image_prompt"):
                if not isinstance(result.get(field), str) or not result[field].strip():
                    raise RuntimeError(f"A Groq szörnyadata hiányos: {field}")
            LOGGER.warning("Napi szörnyvadászat: Groq fallback sikeres.")
            return result
        except Exception as error:
            errors.append(f"Groq: {error}")
            LOGGER.warning("Napi szörnyvadászat: Groq fallback sikertelen: %s", error)

    LOGGER.error("Napi szörnyvadászat: minden AI-szolgáltató sikertelen: %s", " | ".join(errors[-3:]))
    return _offline_monster_story(edition_date)

def generate_monster_image(prompt):
    account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    token = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    if not account_id or not token:
        raise RuntimeError("Hiányzik a CLOUDFLARE_ACCOUNT_ID vagy CLOUDFLARE_API_TOKEN GitHub Secret.")
    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{CLOUDFLARE_MODEL}"
    last_error = None
    for attempt in range(3):
        try:
            result = _request_json(
                url,
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                payload={"prompt": prompt, "steps": 4},
                timeout=180,
            )
            encoded = (result.get("result") or {}).get("image")
            if not encoded:
                raise RuntimeError("A Cloudflare FLUX nem adott vissza képadatot.")
            image_bytes = base64.b64decode(encoded, validate=True)
            if not image_bytes.startswith(b"\xff\xd8"):
                raise RuntimeError("A Cloudflare válasza nem érvényes JPEG-kép.")
            return image_bytes
        except Exception as error:
            last_error = error
            if attempt < 2:
                import time
                time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"A napi szörnykép generálása sikertelen: {last_error}")


def upload_image_to_github(image_bytes, edition_date):
    token = os.getenv("GITHUB_TOKEN", "").strip()
    repository = os.getenv("GITHUB_REPOSITORY", "JayB951/Synapse").strip()
    branch = os.getenv("GITHUB_REF_NAME", "main").strip()
    if not token:
        raise RuntimeError("A GitHub Actions GITHUB_TOKEN hiányzik a szörnykép tárolásához.")
    path = f"frontend/assets/monster-hunt/{edition_date}.jpg"
    url = f"https://api.github.com/repos/{repository}/contents/{path}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    existing = requests.get(url, headers=headers, params={"ref": branch}, timeout=30)
    sha = existing.json().get("sha") if existing.status_code == 200 else None
    if existing.status_code not in (200, 404):
        raise RuntimeError(f"A GitHub-képtároló ellenőrzése sikertelen: HTTP {existing.status_code} {existing.text[:500]}")
    payload = {
        "message": f"Add daily monster artwork for {edition_date}",
        "content": base64.b64encode(image_bytes).decode("ascii"),
        "branch": branch,
    }
    if sha:
        payload["sha"] = sha
    saved = requests.put(url, headers=headers, json=payload, timeout=60)
    if saved.status_code not in (200, 201):
        raise RuntimeError(f"A szörnykép GitHub-tárolása sikertelen: HTTP {saved.status_code} {saved.text[:1000]}")
    return f"https://raw.githubusercontent.com/{repository}/{branch}/{path}"


def build_daily_game(edition_date):
    seed = int(hashlib.sha256(f"world-shards-monster-hunt:{edition_date}".encode()).hexdigest()[:16], 16)
    rng = random.Random(seed)
    winning_rolls = rng.sample(range(1, 7), 3)
    classes = json.loads(json.dumps(CLASSES, ensure_ascii=False))
    roll_map = {}
    winners = {}
    for index, key in enumerate(("warrior", "mage", "thief")):
        attacks = classes[key]["attacks"]
        winner_attack = rng.choice(attacks)
        winning_roll = winning_rolls[index]
        remaining_attacks = [attack for attack in attacks if attack["id"] != winner_attack["id"]]
        remaining_rolls = [face for face in range(1, 7) if face != winning_roll]
        rng.shuffle(remaining_attacks)
        rng.shuffle(remaining_rolls)
        mapping = [{"roll": winning_roll, "attack_id": winner_attack["id"]}]
        mapping.extend(
            {"roll": face, "attack_id": attack["id"]}
            for face, attack in zip(remaining_rolls, remaining_attacks)
        )
        roll_map[key] = sorted(mapping, key=lambda entry: entry["roll"])
        winners[key] = {"roll": winning_roll, "attack_id": winner_attack["id"]}
    return {"monster_hunt": {"edition_date": edition_date, "classes": classes, "roll_map": roll_map, "winners": winners}}


def existing_daily_item(client, edition_date):
    # During a forced rebuild, never treat a stale SQLite-only record as an
    # already-published remote item. The section-code schema is now repaired,
    # so a missing remote record must be regenerated and persisted to Supabase.
    remote = getattr(client, "remote", None)
    source = remote if remote is not None else client
    response = (
        source.table("shard_content_items")
        .select("*")
        .eq("section_code", "monster_hunt")
        .contains("metadata", {"edition_date": edition_date, "content_type": "monster_hunt"})
        .limit(1)
        .execute()
    )
    return response.data[0] if response.data else None


def main():
    edition_date = datetime.now(TIMEZONE).date().isoformat()
    client = create_resilient_client(os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_SECRET_KEY"))
    existing = existing_daily_item(client, edition_date)
    if existing:
        LOGGER.info("A mai szörnyvadászat már elő van állítva: %s", existing.get("title"))
        return

    story = generate_monster_story(edition_date)
    image_bytes = generate_monster_image(story["image_prompt"])
    image_url = upload_image_to_github(image_bytes, edition_date)
    game = build_daily_game(edition_date)["monster_hunt"]
    game.update({"monster_name": story["title"], "story": story["story"], "image_url": image_url})
    metadata = {
        "content_type": "monster_hunt",
        "edition_date": edition_date,
        "monster_hunt": game,
        "image_provider": "Cloudflare Workers AI / FLUX.1 Schnell",
    }
    record = {
        "section_code": "monster_hunt",
        "title": f"Napi szörnyvadászat: {story['title']}",
        "summary": story["summary"],
        "body": story["story"],
        "source_name": "WORLD SHARDS – Napi szörnyvadászat",
        "source_url": image_url,
        "image_url": image_url,
        "status": "candidate",
        "relevance_score": 100,
        "metadata": metadata,
    }
    saved = client.table("shard_content_items").insert(record).execute()
    if not saved.data:
        raise RuntimeError("A napi szörny rekordját nem sikerült tartósan elmenteni.")
    LOGGER.info("Napi szörny elkészült: %s (%s), kép: %s", story["title"], edition_date, image_url)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    main()
