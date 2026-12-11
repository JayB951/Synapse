"""Date-stable Language of the Day and independently reviewed CISA challenge."""
import hashlib
import json
import logging
import os
import time
from datetime import datetime
from urllib.parse import quote
from zoneinfo import ZoneInfo

import requests
from resilient_storage import create_resilient_client
from edition_schedule import edition_manifest, CISA_DOMAIN_WEIGHTS, CISA_DOMAIN_NAMES
from groq_text import configured as groq_configured, quota_exhausted as groq_quota_exhausted, generate_json as groq_generate_json
from world_shards.ai_gateway import generate_cloudflare_text, cloudflare_quota_exhausted, mark_cloudflare_quota_exhausted
from ai_usage_telemetry import set_usage_context, record_usage
from gemini_budget import gemini_unavailable, mark_http_429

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
        "source_name": "Wikimedia Commons – Ankh (SVG) 01.svg (Alexi Helligar, CC BY-SA 3.0)",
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
        "source_name": "Wikimedia Commons – KLI pIqaD.svg (Lieven, public domain)",
    },
}



LANGUAGE_VARIANTS = {
    "egyptian": [
        LANGUAGE_ENTRIES["egyptian"],
        {
            "title": "𓉐 – pr: a ház az óegyiptomi írásban",
            "summary": "A Gardiner O1 jel házat ábrázol; a pr hangsort és a „ház” fogalmát is jelölheti.",
            "body": (
                "A JEL ÉS A SZÓ\n"
                "A 𓉐 a Gardiner-féle jeljegyzék O1 jele: felülnézetből ábrázolt ház vagy épület. "
                "Az óegyiptomi pr szó jelentése „ház”, de a jel nem csupán egy rajz: a pr hangsort "
                "jelölő fonogramként is működhet. A jel tehát egyszerre kapcsolódhat hangalakhoz "
                "és jelentéshez.\n\n"
                "ÍRÁSTANI SZEREP\n"
                "Az egyiptomi hieroglifák között különbséget kell tenni fonogram, logogram és "
                "determinativum között. Az O1 jel használható a pr szó logogramjaként, illetve "
                "a pr mássalhangzó-sorozat fonetikus írására. Determinativumként épületet, "
                "helyet vagy kapcsolódó fogalmat osztályozhat, ilyenkor nem ejtjük ki külön.\n\n"
                "NYELVTANI MEGJEGYZÉS\n"
                "A pr átírás a mássalhangzókat rögzíti; a pontos óegyiptomi magánhangzózás "
                "nem olvasható ki közvetlenül a hieroglifákból. A szó különböző korokban és "
                "összetételekben is előfordul. Az egyiptomi írásban a szóalakot gyakran több "
                "jel együttese adja, a determinativum pedig segít a jelentésmező azonosításában.\n\n"
                "KULTURÁLIS KÖRNYEZET\n"
                "A ház és az épület jelei a lakóhely, birtok, intézmény és szentély fogalmaival "
                "is összekapcsolódhattak. Egy felirat értelmezésekor ezért a jel alakja mellett "
                "a teljes szókapcsolatot, a szöveg műfaját és a tárgyi környezetet is figyelembe "
                "kell venni. Az O1 önmagában nem árulja el, hogy egy adott szövegben szójelként "
                "vagy hangértékű jelként szerepel-e."
            ),
            "image_url": "https://commons.wikimedia.org/wiki/Special:FilePath/Abydos-Bold-hieroglyph-O1.png",
            "source_url": "https://commons.wikimedia.org/wiki/File:Abydos-Bold-hieroglyph-O1.png",
            "source_name": "Wikimedia Commons – Abydos-Bold-hieroglyph-O1.png (George Douros, public domain)",
            "image_alt": "Gardiner O1: ház hieroglifa",
            "image_attribution": "George Douros (Abydos Bold font), public domain raster rendering",
            "image_license": "Public domain",
        },
        {
            "title": "𓂋 – r: a száj és az r hang jele",
            "summary": "A Gardiner D21 jel szájat ábrázol; fonogramként az r hangot jelöli, szójelként a „száj” fogalmát.",
            "body": (
                "A JEL ÉS A HANGÉRTÉK\n"
                "A 𓂋 a Gardiner-féle D21 jel: egy szájat ábrázol. Egyiptológiai átírásban "
                "az r hangértékhez kapcsolódik, és a „száj” jelentésű r szó logogramjaként is "
                "megjelenhet. Ez jó példa arra, hogy egy hieroglifa nem kizárólag képi jel vagy "
                "kizárólag hangjel: a használati környezet dönti el a szerepét.\n\n"
                "FONOGRAM ÉS LOGOGRAM\n"
                "Fonogramként a jel az r mássalhangzót adja egy szóban. Logogramként a teljes "
                "„száj” fogalmat jelöli. Determinativumként a szájhoz, beszédhez vagy kapcsolódó "
                "testrészekhez kötődő szavak osztályozásában segíthet. A determinativum nem "
                "önálló hang, ezért a felolvasásban nem adunk hozzá külön hangértéket.\n\n"
                "NYELVI ÉS NYELVTÖRTÉNETI HÁTTÉR\n"
                "Az r hang az egyiptomi szavak átírásában fontos mássalhangzó. A szóvégi "
                "magánhangzókat a hieroglif írás rendszerint nem jelöli következetesen, ezért "
                "a modern átírás nem azonos az ókori beszéd pontos kiejtésével. A D21 jel "
                "egyben arra is emlékeztet, hogy ugyanaz a forma többféle írástani funkciót "
                "vehet fel.\n\n"
                "MIÉRT FONTOS A KONTEXTUS?\n"
                "A jel jelentését a szomszédos hieroglifák, a determinativumok és a szöveg "
                "nyelvtani szerkezete alapján lehet megállapítani. A D21 nem minden előfordulásban "
                "jelenti a „száj” szót: sok esetben egyszerűen az r hangot írja le. Az egyiptomi "
                "írás olvasásakor ezért nem szabad minden képszerű jelet önálló szónak tekinteni."
            ),
            "image_url": "https://commons.wikimedia.org/wiki/Special:FilePath/Egyptian_Hieroglyph_D021_in_Noto_Sans_Egyptian_Hieroglyphs_font.svg",
            "source_url": "https://commons.wikimedia.org/wiki/File:Egyptian_Hieroglyph_D021_in_Noto_Sans_Egyptian_Hieroglyphs_font.svg",
            "source_name": "Wikimedia Commons – Egyptian Hieroglyph D021 (Noto Sans, SIL OFL 1.1)",
            "image_alt": "Gardiner D21: száj hieroglifa",
            "image_attribution": "Tausheef Hassan; Noto Sans Egyptian Hieroglyphs – SIL OFL 1.1",
            "image_license": "https://openfontlicense.org/open-font-license-official-text/",
        },
    ],
    "quenya": [
        LANGUAGE_ENTRIES["quenya"],
        {
            "title": "Lassë – „levél” Quenyául",
            "summary": "A lassë jelentése „levél”; többes száma lassi, ami jól mutatja a Quenya főnévi többes szám egyik mintáját.",
            "body": (
                "A SZÓ ÉS A JELENTÉS\n"
                "A Quenya lassë jelentése „levél”. Tolkien nyelvtervezésében a növényvilág "
                "szókincse is a nyelv belső történetéhez illeszkedik: a szó nem véletlenszerű "
                "fantáziaalak, hanem a tünde nyelvek rokon szókincsének része.\n\n"
                "NYELVTANI FELÉPÍTÉS\n"
                "A lassë főnév, többes száma lassi. A szó végi -ë a Quenya egyik jellegzetes "
                "főnévi végződésének része; többes számban a végződés -i alakra vált. "
                "A lassi ezért nem egyszerűen egy külön szó, hanem a főnév nyelvtani "
                "számváltozata. A Quenya többes szám rendszere azonban több mint egyetlen "
                "mechanikus szabály: más szóalakok más többes számjeleket kaphatnak.\n\n"
                "KIEJTÉS ÉS ÍRÁS\n"
                "A lassë két szótagú: las-së. A Quenya s és ss hangjai különbséget hordoznak, "
                "a szó végi ë pedig tiszta e hangként ejtendő. Tolkien a Quenyát több írásrendszerrel "
                "is lejegyezte; a Tengwar betűformái a hangok szerkezetéhez igazodnak, és a "
                "magánhangzókat külön jelekkel vagy a mássalhangzóhoz kapcsolt jelölésekkel írhatják.\n\n"
                "NYELVTÖRTÉNETI KAPCSOLAT\n"
                "A Quenya a tünde nyelvek egyik ága, nem azonos a Sindarinnal. A két nyelv "
                "közös ősi rétegekből fejlődött, de hangváltozásaik és nyelvtani megoldásaik "
                "eltérnek. Egy Quenya alakot ezért nem szabad automatikusan Sindarin szabályok "
                "szerint elemezni."
            ),
            "image_alt": "Tengwar írásrendszer – Quenya írásminta",
        },
        {
            "title": "Elda – „tünde” Quenyául",
            "summary": "Az Elda a Quenya „tünde” szava; többes száma Eldar, amely a -r többes számjel használatát szemlélteti.",
            "body": (
                "A SZÓ\n"
                "Az Elda Quenyául „tündét”, Tolkien mitológiájának egyik tünde népéhez tartozó "
                "személyt jelöl. A szó a nyelv világépítő szerepét is megmutatja: a nyelvtani "
                "alakok a történeti és kulturális fogalmakhoz kapcsolódnak.\n\n"
                "NYELVTANI FELÉPÍTÉS\n"
                "Az Elda főnév többes száma Eldar. Itt nem az -i, hanem az -r jelöli a többes "
                "számot. Ez fontos különbség a Quenya rendszeren belül: a főnevek többes száma "
                "nem minden esetben ugyanazzal a toldalékkal képződik. Az alakot a szó "
                "hangtani felépítése és a nyelvtörténeti mintázat együtt határozza meg.\n\n"
                "KIEJTÉS ÉS ÍRÁS\n"
                "Az Elda három hangzóegysége e-ld-a; a magánhangzókat tisztán kell ejteni, "
                "nem angol diftongusként. A Tengwar írásban a mássalhangzóváz és a magánhangzók "
                "jelölése külön szerkezeti szabályokat követ. Tolkien különböző használati "
                "módokat dolgozott ki, ezért a Tengwar nem egyetlen merev betűtábla.\n\n"
                "ETIMOLÓGIA ÉS NYELVI KAPCSOLAT\n"
                "Az Elda Tolkien eldarin nyelvi rétegéhez tartozik, és a tündék önelnevezésének "
                "és történeti megnevezéseinek világához kapcsolódik. A Quenya és a Sindarin "
                "rokon, de önállóan fejlődő nyelvek. Az Elda alakot ezért a Quenya saját "
                "ragozási szabályai szerint kell értelmezni."
            ),
            "image_alt": "Tengwar írásrendszer – Quenya írásminta",
        },
    ],
    "klingon": [
        LANGUAGE_ENTRIES["klingon"],
        {
            "title": "batlh – „becsület” klingonul",
            "summary": "A batlh a becsület fogalmát jelöli; a klingon kultúrában nyelvi és kulturális jelentősége is van.",
            "body": (
                "A SZÓ ÉS A JELENTÉS\n"
                "A batlh jelentése „becsület”, „tisztesség” vagy „honor”. A klingon nyelvben "
                "a szó kulturális töltete erős: a becsület nem pusztán személyes tulajdonság, "
                "hanem a közösségi és harcos identitás egyik fontos fogalma.\n\n"
                "MORFOLÓGIA\n"
                "A batlh önálló főnévként használható. Nem bontom fel szótőre és toldalékokra, "
                "mert a szó belső tagolására nincs megbízhatóan dokumentált elemzés. "
                "A klingon nyelvben a főnevek toldalékai meghatározott sorrendben kapcsolódnak "
                "a szótőhöz, de a hangzásbeli hasonlóság önmagában nem bizonyít morfémahatárt.\n\n"
                "KIEJTÉS ÉS ÍRÁS\n"
                "A klingon latin átírásában a tlh, ch, gh és a nagybetűs Q, H külön hangértékű "
                "betűkapcsolatok, illetve betűk. A batlh szó végén az lh sajátos klingon "
                "hangot jelöl; nem szabad egyszerű magyar l+h betűkapcsolatként kezelni. "
                "A pIqaD a klingonhoz társított íráskép, a KLI-tábla ennek egyik elterjedt "
                "betűkészlet-változatát mutatja.\n\n"
                "ETIMOLÓGIA ÉS HASZNÁLAT\n"
                "A batlh a klingon szókincs dokumentált eleme. A nyelv alkotója, Marc Okrand "
                "a szavakhoz és toldalékokhoz szabályozott nyelvtant dolgozott ki; ettől még "
                "nem minden lexikai elemhez tartozik külön, publikált történeti etimológia. "
                "A szó jelentését ezért a dokumentált szótári használat alapján adom meg, "
                "nem találok ki hozzá eredettörténetet."
            ),
            "image_alt": "A Klingon Language Institute pIqaD betűkészlete",
        },
        {
            "title": "jup – „barát” klingonul",
            "summary": "A jup jelentése „barát”; a juppu’ többes szám a személyeket jelölő -pu’ főnévi toldalékot szemlélteti.",
            "body": (
                "A SZÓ\n"
                "A jup klingon főnév jelentése „barát”. A szó jól használható a klingon "
                "főnévi toldalékrendszer bemutatására, mert a többes szám személyeket jelölő "
                "alakja is ismert.\n\n"
                "NYELVTANI FELÉPÍTÉS\n"
                "A juppu’ alak a jup szótőből és a -pu’ többes számú főnévi toldalékból áll. "
                "A -pu’ érző lényekre, személyekre használatos; nem általános többes számjel. "
                "Más főnévi csoportokhoz más többes számú toldalék tartozhat, ezért a "
                "klingonban a főnév jelentésosztálya is számít. Az aposztróf a glottális "
                "zárhangot jelöli, nem írásjelként díszítő elem.\n\n"
                "KIEJTÉS ÉS ÍRÁS\n"
                "A j hang a magyar j-hez közel áll, az u tiszta magánhangzó. A szó rövid, "
                "egyszótagú alak. A klingon latin átírásban a betűk kis- és nagybetűs alakja "
                "különbséget tehet két hang között. A pIqaD betűkészlet a latin átírástól "
                "eltérő vizuális rendszert kínál; a mellékelt KLI-tábla a jelek megfeleltetését "
                "segíti.\n\n"
                "ETIMOLÓGIA\n"
                "A jup a dokumentált klingon szókincs része. A szó történeti eredetére nem "
                "áll rendelkezésre olyan biztos magyarázat, amelyből további szótöveket vagy "
                "toldalékokat lehetne levezetni. A nyelvészeti elemzés ezért a biztosan "
                "adatolható jup + -pu’ nyelvtani kapcsolatra szorítkozik."
            ),
            "image_alt": "A Klingon Language Institute pIqaD betűkészlete",
        },
    ],
}


# The manifest exposes the user-facing "Elf" rotation. The current curated
# linguistic examples use Quenya, one of Tolkien's Elvish languages.
LANGUAGE_ENTRIES["elf"] = LANGUAGE_ENTRIES["quenya"]
LANGUAGE_MEDIA["elf"] = LANGUAGE_MEDIA["quenya"]
LANGUAGE_IMAGE_ATTRIBUTION["elf"] = LANGUAGE_IMAGE_ATTRIBUTION["quenya"]
LANGUAGE_SOURCE["elf"] = LANGUAGE_SOURCE["quenya"]
LANGUAGE_VARIANTS["elf"] = LANGUAGE_VARIANTS["quenya"]

def get_client():
    return create_resilient_client(os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_SECRET_KEY"))


def gemini_json(prompt, temperature=0.2):
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY nincs beállítva.")
    if gemini_unavailable():
        raise RuntimeError("A Gemini HTTP 429 után letiltva a mai budapesti kiadásban; Cloudflare/Groq fallback következik.")
    last = None
    for model in (GEMINI_MODEL, GEMINI_FALLBACK):
        if not model:
            continue
        if gemini_unavailable():
            break
        started = time.monotonic()
        recorded = False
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
                    raise RuntimeError("Gemini HTTP 429; a második Gemini-modell kihagyva, Cloudflare következik.")
                response.raise_for_status()
            data = response.json()
            raw = "".join(
                part.get("text", "")
                for part in data["candidates"][0]["content"]["parts"]
            )
            parsed = json.loads(raw)
            record_usage(
                "gemini", model, usage=data.get("usageMetadata") or {},
                prompt=prompt, output=raw,
                duration_ms=int((time.monotonic() - started) * 1000),
                request_id=getattr(response, "headers", {}).get("x-request-id"),
            )
            recorded = True
            return parsed
        except Exception as exc:
            last = exc
            if not recorded:
                record_usage(
                    "gemini", model, status="provider_error", error=exc,
                    duration_ms=int((time.monotonic() - started) * 1000),
                    metadata={"token_usage": "unknown"},
                )
            if gemini_unavailable():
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
        providers = ("cloudflare", "groq")
    elif exclude_provider == "groq":
        providers = ("gemini", "cloudflare")
    elif exclude_provider == "cloudflare":
        providers = ("gemini", "groq")
    else:
        providers = ("gemini", "cloudflare", "groq")
    errors = []
    for provider in providers:
        try:
            if provider == "gemini":
                if not os.getenv("GEMINI_API_KEY") or gemini_unavailable(): continue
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
        "A scenario legyen 60-120 szó. A rationale 80-140 szó legyen, " 
        "és 160 szónál ne legyen hosszabb. A magyarázat térjen ki a három hibás opcióra is. Variációs kulcs: %s."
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
    if not 60 <= scenario_words <= 120:
        raise RuntimeError("A CISA audithelyzet terjedelme nem megfelelő: %s szó." % scenario_words)
    if not 80 <= rationale_words <= 140:
        raise RuntimeError("A CISA indoklás terjedelme nem megfelelő: %s szó." % rationale_words)
    if not 7 <= question_words <= 50:
        raise RuntimeError("A CISA kérdés megfogalmazása túl rövid vagy túl hosszú.")
    return result


def independently_review_question(question, domain):
    prompt = (
        "Független CISA-szakmai minőségellenőr vagy. Ne generálj új kérdést. "
        "Ellenőrizd a következő eredeti kérdést: szakmailag helyes-e, a megadott domainhez "
        "tartozik-e, pontosan egy válasz a legjobb-e, a válaszkulcs és az indoklás összhangban van-e, "
        "és a többi három válasz egyértelműen gyengébb-e. Az auditor függetlenségét pontosan értelmezd: "
        "az auditor jogosult kontrollokat tesztelni, bizonyítékot kérni és értékelni, folyamatokat megvizsgálni, "
        "megállapításokat dokumentálni, kockázatot jelenteni és ajánlást tenni. Ezek NEM vezetői döntéshozatalok "
        "és NEM sértik az auditor függetlenségét. Csak akkor jelezz függetlenségi problémát, ha a kérdés az auditort "
        "a kontroll operatív végrehajtására, vezetői jóváhagyásra, munkatársak utasítására vagy a vizsgált megoldás "
        "bevezetésére kötelezi. Ne utasíts el egy kérdést pusztán azért, mert az auditor ellenőrzi, hogy egy kontroll "
        "vagy kritikus funkció megfelel-e az előírásoknak. Ha bármelyik másik válasz is védhető, vagy hiányzik "
        "a szükséges feltétel, reject. Csak JSON: approved (boolean), "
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
def _cisa_record_is_valid(record):
    """Check that an existing daily CISA row still satisfies its hard source contract."""
    metadata = record.get("metadata") or {}
    options = metadata.get("cisa_options") or {}
    answer = str(metadata.get("cisa_answer") or "").strip().upper()
    review = metadata.get("cisa_independent_review") or {}
    body = str(record.get("body") or "")
    return bool(
        metadata.get("preedited_record") is True
        and metadata.get("cisa_domain")
        and metadata.get("cisa_topic")
        and answer in {"A", "B", "C", "D"}
        and set(options) == {"A", "B", "C", "D"}
        and len({str(value).strip().casefold() for value in options.values()}) == 4
        and review.get("approved") is True
        and str(review.get("best_answer") or "").strip().upper() == answer
        and options.get(answer)
        and str(options[answer]) in body
        and "HELYES VÁLASZ" in body
        and all(str(record.get(field) or "").strip() for field in ("title", "summary", "body"))
    )


def save_record(client, record):
    meta = record["metadata"]
    code = record["section_code"]
    existing = (
        client.table("shard_content_items")
        .select("id,status,title,summary,body,metadata")
        .eq("section_code", code)
        .contains("metadata", {"edition_date": meta["edition_date"]})
        .limit(1).execute()
    )
    if existing.data:
        row = existing.data[0]
        if code == "cisa_daily_challenge" and not _cisa_record_is_valid(row):
            old_status = row.get("status") or "candidate"
            if old_status in {"candidate", "selected"}:
                replacement = {
                    key: value for key, value in record.items()
                    if key not in {"id", "status"}
                }
                replacement["status"] = old_status
                client.table("shard_content_items").update(replacement).eq(
                    "id", row["id"]
                ).execute()
                LOG.warning(
                    "A meglévő napi CISA rekord hibás/hiányos volt; új, függetlenül ellenőrzött tartalommal javítva (status=%s).",
                    old_status,
                )
                return
            LOG.error(
                "A napi CISA rekord hibás, de status=%s; publikált vagy ismeretlen állapotú rekordot nem írok felül.",
                old_status,
            )
            raise RuntimeError("A napi CISA rekord hibás, biztonságosan nem frissíthető.")
        LOG.info("A napi %s rekord már létezik; változatlanul megőrzöm.", code)
        return
    client.table("shard_content_items").insert(record).execute()
    LOG.info("Napi rekord elmentve: %s – %s", code, record["title"])


def make_language_record(manifest):
    language = manifest["language"]
    day = datetime.strptime(manifest["edition_date"], "%Y-%m-%d").date()
    variant_index = (day.toordinal() // 3) % len(LANGUAGE_VARIANTS[language])
    entry = LANGUAGE_VARIANTS[language][variant_index]
    image_url = entry.get("image_url") or LANGUAGE_MEDIA[language]
    source_url = entry.get("source_url") or LANGUAGE_SOURCE[language]
    source_name = entry.get("source_name") or entry.get("source_name") or ("Wikimedia Commons – " + language)
    image_attribution = entry.get("image_attribution") or LANGUAGE_IMAGE_ATTRIBUTION[language]
    return {
        "section_code": "language_of_the_day",
        "title": entry["title"],
        "summary": entry["summary"],
        "body": entry["body"],
        "source_name": source_name,
        "source_url": source_url,
        "source_language": "hu",
        "image_url": image_url,
        "status": "candidate",
        "relevance_score": 100,
        "metadata": {
            "edition_date": manifest["edition_date"],
            "language_of_day": language,
            "language_word": entry["title"],
            "language_variant_index": variant_index,
            "preedited_record": True,
            "image_alt": entry["image_alt"],
            "image_attribution": image_attribution,
            "image_license": entry.get("image_license") or ("https://creativecommons.org/licenses/by-sa/3.0/" if language == "egyptian" else "https://creativecommons.org/licenses/by-sa/4.0/" if language in {"quenya", "elf"} else "Public domain"),
        },
    }


def make_cisa_record(manifest, recent_fingerprints=None):
    """Generate and independently review up to three complete CISA question candidates."""
    domain = choose_domain(manifest["edition_date"])
    recent_fingerprints = set(recent_fingerprints or ())
    attempted_fingerprints = set()
    attempt_errors = []

    for attempt in range(1, 4):
        try:
            set_usage_context(
                section_code="cisa_daily_challenge",
                edition_date=manifest["edition_date"],
                operation="cisa_question_generation_attempt_%s" % attempt,
            )
            question = generate_cisa_question(domain, manifest["edition_date"], attempt - 1)
            fingerprint = question_fingerprint(question["scenario"] + question["question"])
            if fingerprint in recent_fingerprints or fingerprint in attempted_fingerprints:
                message = "Ismétlődő CISA-kérdés (fingerprint: %s)." % fingerprint[:12]
                attempt_errors.append("próba %s: %s" % (attempt, message))
                LOG.warning("CISA challenge attempt %s rejected: %s", attempt, message)
                continue
            attempted_fingerprints.add(fingerprint)

            set_usage_context(
                section_code="cisa_daily_challenge",
                edition_date=manifest["edition_date"],
                operation="cisa_independent_review_attempt_%s" % attempt,
            )
            review = independently_review_question(question, domain)
            options = question["options"]
            body = (
                "AUDITHELYZET\n%s\n\nKÉRDÉS\n%s\n\n"
                "VÁLASZLEHETŐSÉGEK\nA) %s\nB) %s\nC) %s\nD) %s\n\n"
                "HELYES VÁLASZ ÉS INDOKLÁS\n%s) %s\n\n%s\n\nFÜGGETLEN SZAKMAI ELLENŐRZÉS\n%s"
            ) % (
                question["scenario"], question["question"],
                options["A"], options["B"], options["C"], options["D"],
                question["answer"], options[question["answer"]],
                question["rationale"], review["reason"],
            )
            return {
                "section_code": "cisa_daily_challenge",
                "title": question["title"],
                "summary": "Témakör: " + question["topic"] + ". A feladat egy eredeti, gyakorlati audithelyzet megoldása.",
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
        except Exception as exc:
            attempt_errors.append("próba %s: %s" % (attempt, exc))
            LOG.warning(
                "CISA teljes generálási/ellenőrzési kör %s/3 sikertelen: %s",
                attempt, exc, exc_info=True,
            )

    raise RuntimeError(
        "Három teljes CISA generálási és független QA-próbálkozás után sem született "
        "elfogadható kérdés: %s" % " | ".join(attempt_errors or ["ismeretlen hiba"])
    )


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
