"""Daily offline monster-hunt edition content for WORLD SHARDS."""
import base64
import hashlib
import json
import logging
import os
import random
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import requests
from resilient_storage import create_resilient_client
from gemini_budget import mark_http_429, gemini_unavailable
from ai_usage_telemetry import record_usage, set_usage_context
from groq_text import configured as groq_configured, quota_exhausted as groq_quota_exhausted, generate_json as groq_generate_json
from ai_provider_fallback import configured as cloudflare_configured, generate_json as cloudflare_generate_json

LOGGER = logging.getLogger("world-shards-monster-hunt")
TIMEZONE = ZoneInfo("Europe/Budapest")
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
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


MONSTER_ARCHETYPES = (
    {
        "type": "űrbéli hüllő",
        "title": "Vörös Hold pikkelyőre",
        "summary": "A kiszáradt kráter peremén valami úgy figyeli az éjszakát, mintha az egész bolygó csak vadászterület volna.",
        "story": "A régi bányászállomás műszerei minden hajnalban ugyanazt a szabálytalan hőjelet rögzítik a kráter túloldalán. A kutatók először föld alatti gázkitörésre gyanakodtak, míg egy éjszakai felvételen meg nem jelent a pikkelyes lény, amely a vörös kőzet repedései között mozog. Nem támad azonnal: napokig követi a fényforrásokat, megtanulja az állomás ritmusát, majd pontosan akkor bukkan elő, amikor a külső generátorok leállnak. A felszínen csak háromkaromnyi nyom marad, de a megfigyelőtorony üvegén belülről húzódó karcolások jelennek meg.",
        "image_prompt": "A solitary alien reptilian predator with red mineral scales on a rust-colored moon crater, luminous eyes, strange but believable anatomy, cinematic science-fantasy bestiary art, no text."
    },
    {
        "type": "vulkáni elementál",
        "title": "Bazaltszívű izzás",
        "summary": "A hegy gyomrából nem láva, hanem valami lassan lélegző, parázsló alak emelkedik elő.",
        "story": "A hegyi falvak évszázadok óta ismerik a vulkán hangjait, de az idei morajlásnak szabályos ritmusa van. A pásztorok szerint a fekete kőmező éjszakánként elmozdul, a repedésekből pedig vörös fény szivárog. Egy kutatócsoport hőkamerája végül egy emberformájú alakot rögzít, amelynek testét izzó bazaltlemezek borítják. Amerre jár, a hó azonnal gőzzé válik, de a környező kövek nem olvadnak meg: mintha a lény maga választaná ki, mit hevít fel. A hegy nem kitörni készül. Valami odalent helyet keres magának a felszínen.",
        "image_prompt": "A towering volcanic elemental made of cracked black basalt and glowing magma seams on a mountain ridge, dramatic ash and ember atmosphere, cinematic fantasy bestiary art, no text."
    },
    {
        "type": "mélytengeri ragadozó",
        "title": "Kékhasadék árnyéka",
        "summary": "A kutatóhajó alatt egy hatalmas árnyék követi a fényt, de soha nem úszik teljesen a felszínre.",
        "story": "A mélytengeri bóják hetek óta olyan hangokat rögzítenek, amelyek nem illenek semmilyen ismert bálna vagy tengeri emlős jeléhez. A legénység először a víz alatti földcsuszamlásra gyanakszik, ám a szonárképen egy hosszú, áttetsző test jelenik meg a kék hasadék peremén. A lény nem üldözi a hajót; inkább a fénykúp szélén marad, mintha a lámpák ritmusát tanulmányozná. Amikor a kutatók lekapcsolják a reflektorokat, a műszerek egyszerre minden irányból közeledő mozgást jeleznek. A tenger felszíne közben teljesen sima marad.",
        "image_prompt": "A gigantic bioluminescent deep-sea predator with translucent fins and deep blue luminous markings rising from an abyssal trench, cinematic underwater fantasy bestiary art, no text."
    },
    {
        "type": "óriás rovar",
        "title": "Rézszárnyú zengő",
        "summary": "A nyári mező fölött rézszínű szárnyak árnyéka borítja be a napot.",
        "story": "A gabonaföldek fölött először csak mély, elektromos zúgást hallanak. A gazdák drónjai rendre elveszítik a kapcsolatot, a kerítésekre pedig szabályos hatszögmintákban rakódik le a fényes por. Aztán megérkezik a lény: akkora, mint egy kisebb vitorlázógép, páncélja rézszínű, szárnyai áttetszők, és minden fordulónál úgy változtatja a hangját, mintha válaszolna a földből érkező rezgésekre. Nem falja fel a termést. A mező közepén köröz, majd a talajba rejtett üregek fölött megáll. A kérdés már nem az, honnan jött, hanem hogy miért ébredt fel éppen most.",
        "image_prompt": "A colossal copper-winged insect hovering above a golden field, intricate hexagonal armor, translucent wings, cinematic fantasy bestiary concept art, no text."
    },
    {
        "type": "élő erdei növénylény",
        "title": "Gyökérkorona őre",
        "summary": "Az erdőben egyetlen fa sem mozdul, mégis minden ösvény lassan eltűnik.",
        "story": "Az erdészek azt veszik észre, hogy a régi turistaút egyik napról a másikra más helyre vezet. A jelzőtáblák sértetlenek, a fák évgyűrűi mégis új irányba fordulnak. A tisztáson végül előbukkan a gyökérkoronás lény: törzse több fatörzsből fonódik össze, ágai alatt apró levelek világítanak, mozgását pedig a föld alatt futó gyökérhálózat irányítja. Nem üldözi az embereket, hanem átrendezi körülöttük az erdőt. Aki ugyanazon az úton próbál visszatérni, mindig egy új tisztásra jut. Az erdő mintha eldöntötte volna, kit enged tovább.",
        "image_prompt": "A majestic living forest creature formed from intertwined trunks, roots and luminous leaves, standing in an ancient woodland clearing, cinematic fantasy bestiary art, no text."
    },
    {
        "type": "mechanikus őrszem",
        "title": "Óramű-bástya",
        "summary": "Az elhagyott erőd órája száz éve áll, de ma éjjel újra elindult.",
        "story": "A hegyi erődben minden fogaskerék berozsdásodott, a főtorony órája mégis pontosan éjfélkor megmozdul. A falak mögül fémes lépések visszhangzanak, majd előlép az őrszem, amelyet valaha egy ismeretlen mérnök épített. Teste páncélozott lemezekből és rugókból áll, arcán nincs szem, csak egy forgó számlap. Nem követi a parancsokat, csupán a régi védelmi útvonalat járja be, és minden ajtót bezár, amely nyitva maradt. A furcsa az, hogy az erőd térképe szerint ilyen folyosó sosem létezett. Valaki új szintet épített a falak mögé.",
        "image_prompt": "An imposing ancient clockwork sentinel made of brass gears, iron plates and a rotating clock-face mask inside a ruined mountain fortress, cinematic fantasy bestiary art, no text."
    },
    {
        "type": "sivatagi bestia",
        "title": "Üveghomok futója",
        "summary": "A dűnék között egy gyors árnyék fut, amely után üveggé olvad a homok.",
        "story": "A karavánok már rég elkerülik a fehér sivatag közepét, mert a homok ott minden hajnalra sima üveglappá dermed. A kutatók egy hosszú, keskeny lábnyomsort találnak, amely a széllel szemben halad, majd hirtelen eltűnik. Napnyugtakor felbukkan a futó: csontszínű páncélja visszaveri a fényt, hosszú végtagjai alig érintik a talajt. Nem támad a táborra, csak körbejárja, és minden körrel közelebb húzza a dűnéket. A régi térképek szerint a sivatag ezen a ponton véget ér. A homok azonban napról napra tovább terjeszkedik.",
        "image_prompt": "A fast desert beast with ivory armor and long agile limbs racing across glass-like dunes at sunset, cinematic fantasy bestiary concept art, no text."
    },
    {
        "type": "jégóriás",
        "title": "Hógerinc vándora",
        "summary": "A hegycsúcs fölött egy mozgó jégfal árnyéka takarja el a csillagokat.",
        "story": "A gleccser kutatói egyetlen éjszaka alatt több száz méteres elmozdulást mérnek, de a jég nem lefelé csúszik: felfelé kapaszkodik a hegygerincen. A viharban végül kirajzolódik egy óriási alak, amelynek válláról jégcsapok lógnak, lépései alatt pedig új repedések nyílnak. A lény nem üvölt, nem vadászik, csak lassan halad egy távoli csúcs felé. A meteorológiai állomás adatai szerint a környék hőmérséklete közben emelkedik. Mintha a jégóriás a hideget magával vinné, és a mögötte maradó völgyeket egy egészen más évszakra készítené fel.",
        "image_prompt": "A colossal ice giant walking along a snowy mountain ridge under aurora lights, crystalline armor and frozen beard, cinematic fantasy bestiary art, no text."
    },
    {
        "type": "árnylény",
        "title": "Villámfényű visszhang",
        "summary": "A viharban minden villanás más alakot rajzol a sziklafalra.",
        "story": "A tengerparti világítótorony személyzete azt jelenti, hogy a fénykürt minden villámlás után egy másodperccel később villan fel. A felvételeken a sziklafal árnyéka közben egyre távolabb kerül a saját testétől. A lény csak a villámok közötti sötétségben látható, és úgy mozog, mintha a fényképekből lépne át a valóságba. A toronyőrök végül rájönnek, hogy a jelenség nem a fényt követi, hanem a megfigyelők tekintetét. Amikor mindenki elfordul, a lény közelebb kerül. A parton reggelre egyetlen árnyék marad, amelynek nincs gazdája.",
        "image_prompt": "A mysterious shadow creature visible between lightning flashes on a rugged stormy coastline, distorted silhouette and subtle luminous edges, cinematic fantasy bestiary art, no text."
    },
    {
        "type": "élőhalott csontváz",
        "title": "Csontkorona lovagja",
        "summary": "A régi csatamezőn egy páncélos alak kelti életre a földbe süllyedt zászlókat.",
        "story": "A domboldalon minden tavasszal régi fémdarabokat mos ki az eső, de idén a zászlórudak is előbukkannak. Éjszakánként egy csontvázlovag járja végig a mezőt, páncélján nem címer, hanem idegen csillagkép látható. A lény nem keresi a sírokat, és nem gyűjt új csontokat: a földbe süllyedt zászlókat állítja sorba, mintha egy elfelejtett hadseregnek adna parancsot. Hajnalra minden zászló más irányba mutat. A térképészek szerint az így kirajzolódó vonal egy olyan város felé vezet, amelyet még senki sem talált meg.",
        "image_prompt": "A solitary skeletal knight in weathered star-map armor on an ancient battlefield, raising forgotten banners beneath a cold dawn, cinematic fantasy bestiary art, no text."
    },
    {
        "type": "óriás sárkány",
        "title": "Felhőhasító sárkány",
        "summary": "A magas hegyek fölött egy hatalmas szárny árnyéka kettévágja a felhőket.",
        "story": "A hegyi pásztorok először azt hiszik, hogy vihar közeleg, mert a felhők szabályos körökben kezdenek forogni. Aztán a napfény egy pillanatra eltűnik, és a gerinc fölött átrepül a sárkány. Pikkelyei világosak, mint a csiszolt kő, szárnyai alatt apró légörvények születnek. Nem ereszkedik le a falvakhoz; a magasban köröz, és minden körrel más irányba tereli a szelet. A repülőgépek útvonalát már módosították, a hegyek időjárása viszont kiszámíthatatlanná vált. A lény mintha nem zsákmányt keresne, hanem a levegő rendjét írná át.",
        "image_prompt": "A majestic enormous pale-scaled dragon soaring above alpine peaks, vast wings carving through storm clouds, cinematic fantasy bestiary art, no text."
    },
    {
        "type": "föld alatti gombalény",
        "title": "Spórakirály",
        "summary": "A bányajáratokban apró fények jelennek meg, majd eltűnnek, ha valaki közelebb lép.",
        "story": "A bezárt bánya mélyén a műszerek szokatlan oxigénszintet mérnek, a falakon pedig fénylő spórák jelennek meg. A mentőcsapat egy hatalmas gombaszerű lényt talál, amelynek kalapja alatt apró, mozgó fények sorakoznak. A spórák nem mérgezők, de mindenki ugyanazt az álmot látja tőlük: egy föld alatti várost, amelynek utcái lassan növekednek. A lény nem üldözi a látogatókat. A járatokat alakítja át, mintha a bánya csak egy mag lenne, amelyből új világot akar növeszteni.",
        "image_prompt": "A colossal bioluminescent subterranean fungal creature in an abandoned mine, luminous spores and organic tendrils, cinematic fantasy bestiary art, no text."
    },
)


def _offline_monster_story(edition_date):
    day_index = datetime.strptime(edition_date, "%Y-%m-%d").date().toordinal()
    archetype = MONSTER_ARCHETYPES[day_index % len(MONSTER_ARCHETYPES)]
    return {
        "title": archetype["title"],
        "summary": archetype["summary"],
        "story": archetype["story"],
        "image_prompt": archetype["image_prompt"],
        "monster_type": archetype["type"],
    }

def _validate_monster_story(result, required_monster_type, strict_length=True):
    if not isinstance(result, dict):
        raise RuntimeError("A szörnyadat nem JSON objektum.")
    for field in ("title", "summary", "story", "image_prompt"):
        if not isinstance(result.get(field), str) or not result[field].strip():
            raise RuntimeError(f"A szörnyadat hiányos: {field}")
    story = result["story"].strip()
    if len(story) < 80:
        raise RuntimeError("A szörny története nem tartalmaz elegendő érdemi szöveget.")
    words = story.split()
    if strict_length and not 90 <= len(words) <= 130:
        raise RuntimeError(f"Első generálásnál 90–130 szó szükséges; kapott: {len(words)}.")
    lowered = story.casefold()
    leaked = [attack["name"] for cls in CLASSES.values() for attack in cls["attacks"] if attack["name"].casefold() in lowered]
    if leaked:
        raise RuntimeError("A történet játékmechanikai támadásnevet fed fel: " + ", ".join(leaked))
    result["monster_type"] = required_monster_type
    return result


def _flexible_monster_prompt(prompt, error):
    return prompt + f"""

MÁSODIK, RUGALMAS HELYREÁLLÍTÓ GENERÁLÁS:
Az első változat ellenőrzési hibája: {error}
A 90–130 szavas terjedelem és a pontos tagolás most már nem kötelező.
A tartalmi minőség, az eredeti napi lénytípus, az önálló és koherens bestiárium-történet
továbbra is kötelező. Ne áruld el a Harcos, Mágus vagy Tolvaj támadásait, gyenge pontot,
ellenállást, taktikai tippet, dobásértéket vagy a győzelem módját. Ne használj ismert
franchise-lényt. Kizárólag JSON objektumot adj vissza.
"""


def generate_monster_story(edition_date):
    set_usage_context(section_code="monster_hunt", edition_date=edition_date, operation="monster_story_generation")
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    archetype_index = datetime.strptime(edition_date, "%Y-%m-%d").date().toordinal() % len(MONSTER_ARCHETYPES)
    required_monster_type = MONSTER_ARCHETYPES[archetype_index]["type"]
    prompt = f"""
Készíts egy teljesen új, magyar nyelvű napi szörnyet a WORLD SHARDS fantasy minijátékához.
Dátum: {edition_date}
Kötelező mai lénytípus: {required_monster_type}.
A napi lénytípust tartsd meg; ne válts temetői, csontvázas vagy zombis témára, kivéve ha a kötelező típus kifejezetten élőhalott.
A típusok naponta rotálódnak, ezért ne ismételd az előző napi hangulatot, élőhelyet vagy lénycsaládot.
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
    )) if api_key and not gemini_unavailable() else []
    for model in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        payload = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.9, "responseMimeType": "application/json", "responseSchema": schema},
        }
        started = time.monotonic()
        recorded = False
        try:
            response = requests.post(
                url, headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
                json=payload, timeout=90,
            )
            if response.status_code >= 400:
                detail = (response.text or "")[:1200]
                record_usage(
                    "gemini", model, status="provider_error", error=detail,
                    duration_ms=int((time.monotonic() - started) * 1000),
                    request_id=getattr(response, "headers", {}).get("x-request-id"),
                    metadata={
                        "http_status": response.status_code,
                        "retryable": response.status_code in (408, 500, 502, 503, 504),
                        "quota_or_rate_limit": response.status_code == 429,
                    },
                )
                recorded = True
                if response.status_code == 429:
                    mark_http_429("Gemini HTTP 429 (%s): %s" % (model, detail))
                    LOGGER.warning("Napi szörnyvadászat: Gemini HTTP 429; a második Gemini-modell kihagyva.")
                    break
                response.raise_for_status()
            response_data = response.json()
            raw = "".join(part.get("text", "") for part in response_data["candidates"][0]["content"]["parts"] if part.get("text")).strip()
            result = json.loads(raw)
            if not isinstance(result, dict):
                raise RuntimeError("A Gemini szörnyadata nem JSON objektum.")
            try:
                result = _validate_monster_story(result, required_monster_type, strict_length=True)
            except RuntimeError as first_error:
                # The first response was generated successfully but failed the
                # strict gate; retain its actual token usage before repairing.
                record_usage(
                    "gemini", model, usage=response_data.get("usageMetadata") or {},
                    prompt=prompt, output=raw,
                    duration_ms=int((time.monotonic() - started) * 1000),
                    request_id=getattr(response, "headers", {}).get("x-request-id"),
                    metadata={"attempt": 1, "rejected_by_quality_gate": True},
                )
                recorded = True
                repair_prompt = _flexible_monster_prompt(prompt, first_error)
                recorded = False
                response_data = {}
                raw = ""
                repair_response = requests.post(
                    url, headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
                    json={"contents": [{"role": "user", "parts": [{"text": repair_prompt}]}],
                          "generationConfig": {"temperature": 0.8, "responseMimeType": "application/json", "responseSchema": schema}},
                    timeout=90,
                )
                repair_response.raise_for_status()
                response_data = repair_response.json()
                raw = "".join(part.get("text", "") for part in response_data["candidates"][0]["content"]["parts"] if part.get("text")).strip()
                result = _validate_monster_story(json.loads(raw), required_monster_type, strict_length=False)
            record_usage(
                "gemini", model, usage=response_data.get("usageMetadata") or {},
                prompt=prompt, output=raw,
                duration_ms=int((time.monotonic() - started) * 1000),
                request_id=getattr(response, "headers", {}).get("x-request-id"),
            )
            recorded = True
            LOGGER.info("Napi szörnyvadászat: Gemini modell sikeres: %s", model)
            return result
        except Exception as error:
            detail = str(error)
            errors.append(f"Gemini {model}: {detail}")
            if not recorded:
                record_usage(
                    "gemini", model, status="provider_error", error=error,
                    duration_ms=int((time.monotonic() - started) * 1000),
                    metadata={"token_usage": "unknown"},
                )
            if gemini_unavailable():
                break
            LOGGER.warning("Napi szörnyvadászat: Gemini-hiba (%s): %s", model, error)

    if cloudflare_configured():
        try:
            result = cloudflare_generate_json(prompt, system_prompt="Készíts eredeti magyar fantasy bestiárium-szöveget. Csak JSON objektumot adj vissza.", max_tokens=1200, temperature=0.9, timeout=120)
            try:
                result = _validate_monster_story(result, required_monster_type, strict_length=True)
            except RuntimeError as first_error:
                result = cloudflare_generate_json(_flexible_monster_prompt(prompt, first_error), system_prompt="Javítsd a bestiárium-történetet; a tartalmi minőség elsődleges, a hossz rugalmas. Csak JSON objektumot adj vissza.", max_tokens=1200, temperature=0.8, timeout=120)
                result = _validate_monster_story(result, required_monster_type, strict_length=False)
            LOGGER.warning("Napi szörnyvadászat: Cloudflare fallback sikeres.")
            return result
        except Exception as error:
            errors.append(f"Cloudflare: {error}")
            LOGGER.warning("Napi szörnyvadászat: Cloudflare fallback sikertelen: %s", error)

    if groq_configured() and not groq_quota_exhausted():
        try:
            result = groq_generate_json(prompt, system_prompt="Készíts eredeti magyar fantasy bestiárium-szöveget. Csak JSON objektumot adj vissza.", max_tokens=1200, temperature=0.9, timeout=90)
            try:
                result = _validate_monster_story(result, required_monster_type, strict_length=True)
            except RuntimeError as first_error:
                result = groq_generate_json(_flexible_monster_prompt(prompt, first_error), system_prompt="Javítsd a bestiárium-történetet; a tartalmi minőség elsődleges, a hossz rugalmas. Csak JSON objektumot adj vissza.", max_tokens=1200, temperature=0.8, timeout=90)
                result = _validate_monster_story(result, required_monster_type, strict_length=False)
            LOGGER.warning("Napi szörnyvadászat: Groq fallback sikeres.")
            return result
        except Exception as error:
            errors.append(f"Groq: {error}")
            LOGGER.warning("Napi szörnyvadászat: Groq fallback sikertelen: %s", error)

    LOGGER.error("Napi szörnyvadászat: minden AI-szolgáltató sikertelen: %s", " | ".join(errors[-3:]))
    return _offline_monster_story(edition_date)

def generate_monster_image(prompt, edition_date=None):
    set_usage_context(
        section_code="monster_hunt", edition_date=edition_date,
        operation="monster_image_generation",
    )
    account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
    token = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    if not account_id or not token:
        raise RuntimeError("Hiányzik a CLOUDFLARE_ACCOUNT_ID vagy CLOUDFLARE_API_TOKEN GitHub Secret.")
    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{CLOUDFLARE_MODEL}"
    last_error = None
    for attempt in range(2):
        started = time.monotonic()
        response = None
        try:
            response = requests.post(
                url,
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                json={"prompt": prompt, "steps": 4},
                timeout=60,
            )
            if response.status_code >= 400:
                raise RuntimeError(f"Cloudflare FLUX HTTP {response.status_code}: {(response.text or '')[:1000]}")
            result = response.json()
            if result.get("success") is False:
                raise RuntimeError("Cloudflare FLUX hiba: " + json.dumps(result.get("errors") or result, ensure_ascii=False)[:1000])
            encoded = (result.get("result") or {}).get("image")
            if not encoded:
                raise RuntimeError("A Cloudflare FLUX nem adott vissza képadatot.")
            image_bytes = base64.b64decode(encoded, validate=True)
            if not image_bytes.startswith(b"\xff\xd8"):
                raise RuntimeError("A Cloudflare válasza nem érvényes JPEG-kép.")
            record_usage(
                "cloudflare", CLOUDFLARE_MODEL, status="response_received",
                duration_ms=int((time.monotonic() - started) * 1000),
                request_id=getattr(response, "headers", {}).get("cf-ray"),
                metadata={"modality": "image", "token_usage": "not_applicable", "attempt": attempt + 1},
            )
            return image_bytes
        except Exception as error:
            last_error = error
            record_usage(
                "cloudflare", CLOUDFLARE_MODEL, status="provider_error", error=error,
                duration_ms=int((time.monotonic() - started) * 1000),
                request_id=getattr(response, "headers", {}).get("cf-ray") if response is not None else None,
                metadata={
                    "modality": "image", "token_usage": "not_applicable",
                    "attempt": attempt + 1,
                    "http_status": getattr(response, "status_code", None) if response is not None else None,
                },
            )
            if attempt < 1:
                time.sleep(2)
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
    image_url = None
    try:
        image_bytes = generate_monster_image(story["image_prompt"], edition_date)
        image_url = upload_image_to_github(image_bytes, edition_date)
    except Exception as error:
        # The game and its daily story are publishable without artwork.
        # Image generation/storage must never hold the whole edition hostage.
        LOGGER.warning("A napi szörny története elkészült, de a kép most nem érhető el: %s", error)
    game = build_daily_game(edition_date)["monster_hunt"]
    game.update({"monster_name": story["title"], "story": story["story"], "image_url": image_url})
    metadata = {
        "content_type": "monster_hunt",
        "edition_date": edition_date,
        "monster_hunt": game,
        "image_provider": "Cloudflare Workers AI / FLUX.1 Schnell" if image_url else "Kép nélkül – a történet és a játék elérhető",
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
