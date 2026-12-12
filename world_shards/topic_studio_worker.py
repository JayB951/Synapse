"""Manual-only worker for World Shards Topic Studio."""
import json, os, re, sys, traceback
from datetime import datetime, timezone
from pathlib import Path
import requests

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from world_shards.restasaurus_collector import collect_dinosaur_topics
from world_shards.manual_topic_collectors import collect_section_topics
from world_shards.roster import get_section

BASE = os.getenv("SUPABASE_URL", "").rstrip("/")
KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip() or os.getenv("SUPABASE_SECRET_KEY", "").strip()
TIMEOUT = (10, 90)

GUIDANCE = {
 "agora_hungary":"Magyar közélet; kiegyensúlyozott elemzés két történelmi vitapartnerrel.",
 "agora_world":"Nemzetközi közélet; globális összefüggések és két történelmi vitapartner.",
 "research_frontier":"Tudományos kutatás: kérdés, módszer, eredmény, korlátok, jelentőség.",
 "art_of_the_day":"Művészeti bemutató: alkotó, korszak, technika, értelmezés, kulturális jelentőség.",
 "what_if":"Felismerhető filmre épülő következetes alternatív történet.",
 "vs":"Kiegyensúlyozott összevetés; ne hirdess előre győztest.",
 "music_of_the_day":"Tényszerű zenei portré: előadó, dal, dátum, műfaj, háttér.",
 "world_explorer_places":"Helyszín és kultúra: földrajz, történelem, helyi sajátosságok.",
 "world_explorer_life":"Élőlény: rendszertan, élőhely, életmód, ökológiai szerep.",
 "world_explorer_exoplanets":"Exobolygó: csillag, pálya, fizikai jellemzők, mérési bizonytalanság.",
 "world_explorer_dinosaurs":"Dinoszaurusz: földtörténeti kor, rendszertan, testfelépítés, táplálkozás.",
 "the_thinker":"Filozófiai gondolatkísérlet: kérdés, érvek, ellenérvek, mai relevancia.",
 "fundamentals":"Közérthető, pontos alapozó magyarázat lépésenként és példával.",
 "battlefield":"Valós történelmi ütközet: háttér, célok, döntések, fordulópontok, következmények.",
 "unsolved":"Megfejtetlen rejtély: dokumentált tények, hipotézisek, bizonytalanságok.",
 "language_of_the_day":"Nyelvi ismeretterjesztés: eredet, nyelvtan, hangtan, példák.",
 "cisa_daily_challenge":"CISA-szintű IT audit szituáció: kockázat, bizonyíték, döntési kérdés.",
 "monster_hunt":"Fantasy szörnyprofil: eredet, képességek, gyengeség, taktika.",
 "captain_bridge":"Interaktív sci-fi parancsnoki döntési helyzet több trade-off-fal.",
 "team_up":"Egyetlen fikciós univerzum csapatkihívása; ne keverd a folytonosságokat.",
 "closing_comic":"Rövid, eredeti képregényötlet vagy képkockánkénti forgatókönyv.",
 "closing_joke":"Rövid, érthető, eredeti magyar vicc."
}

def headers(prefer=None):
    if not BASE or not KEY:
        raise RuntimeError("Hiányzik a szerveroldali Supabase URL vagy secret key.")
    h={"apikey":KEY,"Authorization":"Bearer "+KEY,"Content-Type":"application/json"}
    if prefer: h["Prefer"]=prefer
    return h

def rest(method, table, params=None, payload=None, prefer=None):
    r=requests.request(method, BASE+"/rest/v1/"+table, headers=headers(prefer),
                       params=params, json=payload, timeout=TIMEOUT)
    if r.status_code >= 400:
        raise RuntimeError("Supabase "+method+" "+table+" HTTP "+str(r.status_code)+": "+r.text[:1000])
    return r.json() if r.content else None

def update_operation(operation_id, **fields):
    fields["updated_at"]=datetime.now(timezone.utc).isoformat()
    rest("PATCH","shard_content_operations",{"id":"eq."+operation_id},fields)

def parse_json(raw):
    value=str(raw or "").strip()
    value=re.sub(r"^\x60{3}(?:json)?\s*","",value,flags=re.I)
    value=re.sub(r"\s*\x60{3}$","",value)
    try: data=json.loads(value)
    except ValueError:
        start,end=value.find("{"),value.rfind("}")
        if start<0 or end<=start: raise ValueError("Az AI-válasz nem tartalmaz JSON objektumot.")
        data=json.loads(value[start:end+1])
    if not isinstance(data,dict): raise ValueError("Az AI-válasz nem objektum.")
    return data

SECTION_INSTRUCTIONS = {
 "research_frontier":"Mutasd be a kutatási kérdést, módszert, eredményt és korlátokat. Az absztrakt állításait ne terjeszd ki; jelezd, ha a forrás csak előzetes eredmény.",
 "art_of_the_day":"Azonosítsd a művet, alkotót, korszakot, technikát és kulturális hátteret. Ne találj ki művészettörténeti adatot. A kép szerzőjét és licencét a forrás szerint tüntesd fel.",
 "what_if":"Felismerhető, 1990–2026 közötti film kiindulópontjából indulj. Ne változtass meg több alapfeltételt egyszerre; mutass be hihető következményláncot, ne abszurd paródiát.",
 "vs":"A két szereplő megadott változatát és korlátait tartsd külön. Hasonlítsd össze az erősségeket, gyengeségeket és a helyzet szerepét. Ne hirdess győztest, a lezárás maradjon nyitott.",
 "music_of_the_day":"Tényközpontú zenei portrét írj: előadó, dal, megjelenés, műfaj és ellenőrizhető előadói háttér. Ne legyen szerkesztőségi önfényezés vagy üres ajánlófrázis.",
 "world_explorer_places":"Ne általános útleírást írj: azonosítsd a konkrét helyet, földrajzi környezetét, történetét és egyedi sajátosságait.",
 "world_explorer_life":"A tudományos nevet, rendszertani besorolást, élőhelyet és ökológiai szerepet forrás alapján mutasd be. Egy megfigyelési rekordból ne következtess teljes populációméretre.",
 "world_explorer_exoplanets":"A csillagot, felfedezési módszert és mért paramétereket különítsd el. A lakhatóságot vagy élet jelenlétét ne állítsd bizonyíték nélkül; a bizonytalanságokat nevezd meg.",
 "world_explorer_dinosaurs":"Mutasd be a földtörténeti korszakot, rendszertant, táplálkozást és mozgást. Különítsd el a bizonyított adatot a rekonstrukciótól.",
 "the_thinker":"Fogalmazz meg egy pontos filozófiai kérdést, majd adj erős érvet és valódi ellenérvet. Ne adj leegyszerűsítő, egyetlen helyes választ.",
 "fundamentals":"A fogalmat lépésenként, közérthetően magyarázd el. Adj konkrét példát és jelezd a gyakori félreértést.",
 "battlefield":"Valós ütközetet elemezz: történelmi háttér, célok, résztvevők, döntések, fordulópontok és következmények. Ne dramatizálj kitalált jelenetekkel.",
 "unsolved":"Különítsd el a dokumentált tényeket, a bizonyítékokat, a hipotéziseket és az ismeretlen pontokat. Ne állítsd be a spekulációt tényként.",
 "language_of_the_day":"Adj konkrét nyelvi példákat, kiejtést vagy átírást, eredetet és nyelvtani/nyelvtörténeti magyarázatot.",
 "cisa_daily_challenge":"A törzs tartalmazzon egy CISA-szintű audithelyzetet, A–D válaszokat, egy legjobb választ és részletes indoklást. Ne legyen két egyformán védhető helyes válasz; a kimenetet embernek ellenőriznie kell.",
 "monster_hunt":"Tartsd meg a Harcos, Mágus és Tolvaj osztályt, a dobásokat és támadási szabályokat. A játékmechanika ne mondjon ellent a mentett táblázatnak.",
 "captain_bridge":"A helyzet első döntési pontja két hihető lehetőséget hagyjon nyitva. Ne dönts a kapitány helyett; a fordulat ne feltételezze, hogy az olvasó már választott.",
 "team_up":"Pontosan 15, egyetlen univerzumból és folytonosságból származó karaktert mutass be. A feladat öt karakter kiválasztása legfeljebb 10 zsetonból; ne adj meg ajánlott csapatot vagy megoldást.",
 "closing_comic":"Rövid, eredeti, vizuálisan elképzelhető képregényforgatókönyvet írj világos képkockákkal és csattanóval.",
 "closing_joke":"Rövid, természetes magyar viccet írj; a poén legyen érthető, ne magyarázd túl."
}

def build_prompt(section_code, topic):
    agora=section_code in ("agora_hungary","agora_world")
    source_payload=json.dumps(topic.get("source_payload") or {},ensure_ascii=False,default=str)[:12000]
    metadata=json.dumps(topic.get("topic_metadata") or {},ensure_ascii=False,default=str)[:4000]
    special=SECTION_INSTRUCTIONS.get(section_code,"")
    if agora:
        special="""
AGORA: Pontosan KÉT történelmi személy legyen vitapartner. Mindkettőnél add meg a teljes nevet és a születési/halálozási évet, ha ismert. Legyen két elkülönülő álláspont, logikailag következetes vita és egy provokatív kérdés. A párbeszéd gondolatkísérlet, ne tulajdoníts dokumentálatlan szó szerinti idézetet. Pontosan EGY forrást használj és ugyanazt jelenítsd meg. Ne találj ki tényt.
"""
    if section_code=="world_explorer_dinosaurs":
        image=(topic.get("attribution") or {}).get("image") or {}
        special += "\nDÍNÓ KÉP: csak image_reusable=true esetén használd. Szerző: "+str(image.get("author",""))+"; licenc: "+str(image.get("license",""))+"; licenc URL: "+str(image.get("license_url",""))
    return f"""Te a World Shards magyar nyelvű szerkesztője vagy.
ROVAT: {get_section(section_code)['name']} ({section_code})
ROVATELVÁRÁS: {GUIDANCE[section_code]}
TÉMA: {topic.get('title','')}
ÖSSZEFOGLALÓ: {topic.get('summary','')}
FORRÁS: {topic.get('source_name') or 'Kézi rögzítés'} – {topic.get('source_url') or ''}
METAADATOK: {metadata}
NYERS FORRÁSADAT: {source_payload}
{special}
Készíts pontos, természetes magyar cikket. Kizárólag a mentett téma és forrás adataira támaszkodj; ne indíts új keresést, ne gyűjts új témát, ne hallucinálj konkrét adatot. A cím legyen konkrét, az összefoglaló 1–3 mondat, a törzs legalább öt érdemi bekezdés (rövid kreatív rovat kivétel). A forrás neve és URL-je maradjon meg. Ne jeleníts meg promptot vagy belső utasítást. Kizárólag egyetlen JSON objektumot adj vissza, Markdown keret nélkül:
{{"title":"...","summary":"...","body":"..."}}"""

def quality_check(section_code, article, topic):
    blocking=[]; review=[]
    title=str(article.get("title") or "").strip()
    summary=str(article.get("summary") or "").strip()
    body=str(article.get("body") or "").strip()
    combined=(title+" "+summary+" "+body).casefold()
    metadata=topic.get("topic_metadata") or {}
    topic_title=str(topic.get("title") or "").strip()
    attribution=topic.get("attribution") or {}
    if not title: blocking.append("Hiányzik a cím.")
    if not summary: blocking.append("Hiányzik az összefoglaló.")
    minimum={"closing_joke":40,"closing_comic":250,"music_of_the_day":180,"captain_bridge":500,"vs":500}.get(section_code,700)
    if len(body)<minimum: blocking.append("A cikk törzse túl rövid.")
    source_optional={"vs","monster_hunt","captain_bridge","team_up","closing_comic","closing_joke"}
    source_url=str(topic.get("source_url") or "").strip()
    if section_code not in source_optional and not source_url:
        blocking.append("Nincs rögzített forrás URL.")

    if section_code in ("agora_hungary","agora_world"):
        if "provokatív" not in combined: review.append("Ellenőrizd, hogy valóban szerepel-e egy egyértelmű provokatív kérdés.")
        if "szület" not in combined: review.append("Ellenőrizd a két történelmi személy életrajzi évszámait.")
        review.append("Kötelező emberi AGORA-ellenőrzés: pontosan két történelmi személy, külön álláspontok, egyedi kérdés, következetes vita és egyetlen azonosított forrás.")
    elif section_code=="research_frontier":
        if not metadata.get("doi") and not metadata.get("publication_year"): review.append("Ellenőrizd a publikáció bibliográfiai adatait.")
        if len(str((topic.get("source_payload") or {}).get("abstract") or ""))<100: review.append("A mentett absztrakt rövid vagy hiányzik; ellenőrizd az eredeti publikációt.")
        review.append("Ellenőrizd a módszert, eredményt, korlátokat és azt, hogy az összefoglaló nem állít-e többet a kutatásnál.")
    elif section_code=="art_of_the_day":
        image=(attribution.get("image") or {})
        if not image.get("author") or not image.get("license"): review.append("A kép szerzője vagy licence hiányos; képet csak ellenőrzött licenccel használj.")
        review.append("Ellenőrizd az alkotó, korszak, technika és műértelmezés tényszerűségét.")
    elif section_code=="what_if":
        film=str(metadata.get("film_title") or "").casefold()
        if film and film not in combined: blocking.append("Az eredeti film nem azonosítható a cikkben.")
        if len(body.split())<250: review.append("Ellenőrizd, hogy a WHAT IF történet elég részletes és következetes-e.")
    elif section_code=="vs":
        competitors=metadata.get("competitors") or []
        missing=[name for name in competitors if str(name).casefold() not in combined]
        if missing: blocking.append("Hiányzik az összevetés egyik szereplője: "+", ".join(missing))
        review.append("Ellenőrizd, hogy mindkét fél azonos mélységben szerepel-e, és nincs-e előre kihirdetett győztes.")
    elif section_code=="music_of_the_day":
        artist=str(metadata.get("artist_name") or "").casefold()
        track=str(metadata.get("track_name") or "").casefold()
        if artist and artist not in combined: blocking.append("A kiválasztott előadó nem szerepel a cikkben.")
        if track and track not in combined: blocking.append("A kiválasztott zeneszám nem szerepel a cikkben.")
        review.append("Ellenőrizd a dátumot, műfajt és az előadói háttér tényeit.")
    elif section_code=="world_explorer_places":
        tokens=[x.casefold() for x in topic_title.split() if len(x)>3]
        if tokens and not any(token in combined for token in tokens): blocking.append("A konkrét helyszín nem azonosítható a cikkben.")
        review.append("Ellenőrizd a földrajzi adatokat és a helyszínhez kötött állításokat.")
    elif section_code=="world_explorer_life":
        name=str(metadata.get("scientific_name") or "").casefold()
        if name and name not in combined: blocking.append("A tudományos fajnév hiányzik a cikkből.")
        review.append("Ellenőrizd a rendszertani besorolást, élőhelyet és ökológiai állításokat.")
    elif section_code=="world_explorer_exoplanets":
        if topic_title and topic_title.casefold() not in combined: blocking.append("Az exobolygó neve hiányzik a cikkből.")
        review.append("Ellenőrizd a NASA-adatokkal a csillagot, pályát és a mérési bizonytalanságokat.")
    elif section_code=="world_explorer_dinosaurs":
        if topic_title and topic_title.casefold() not in combined: blocking.append("A dinoszaurusz neve hiányzik a cikkből.")
        if not metadata.get("temporal_range"): review.append("Ellenőrizd a földtörténeti korszakot.")
        if not metadata.get("diet"): review.append("Ellenőrizd a táplálkozásra vonatkozó forrásadatot.")
        review.append("Ellenőrizd a rendszertani besorolást és a RESTasaurus/Wikipedia forrásadatokat.")
    elif section_code=="battlefield":
        review.append("Ellenőrizd az ütközet dátumát, helyszínét, résztvevőit, döntéseit és következményeit történeti források alapján.")
    elif section_code=="unsolved":
        if not any(term in combined for term in ("nem ismert","nem bizonyított","hipotézis","bizonytalan","megoldatlan")):
            review.append("Ellenőrizd, hogy világosan elválasztja-e a dokumentált tényeket a hipotézisektől.")
    elif section_code=="language_of_the_day":
        if not any(mark in body for mark in ("„","«","példa","például")): review.append("Ellenőrizd, hogy szerepelnek-e konkrét nyelvi példák.")
    elif section_code=="cisa_daily_challenge":
        review.append("Kötelező szakmai ellenőrzés: kérdés, négy válaszlehetőség, egyértelmű legjobb válasz, indoklás és ISACA/CISA megfelelőség.")
    elif section_code=="fundamentals":
        review.append("Ellenőrizd a fogalmi pontosságot, a lépésenkénti magyarázatot és a példát.")
    elif section_code=="the_thinker":
        review.append("Ellenőrizd, hogy az érvek és ellenérvek valóban ütköznek-e, és a filozófiai fogalmak pontosak-e.")
    elif section_code=="monster_hunt":
        review.append("Ellenőrizd, hogy a szörny képességei, gyengeségei és játékszabályai belsőleg következetesek-e.")
    elif section_code=="captain_bridge":
        review.append("Ellenőrizd, hogy a parancsnoki döntésnek több valós trade-offja és nem előre eldöntött megoldása van-e.")
    elif section_code=="team_up":
        review.append("Ellenőrizd az univerzum egységét, a karakterek költségét és a csapatépítési szabályokat.")
    elif section_code in ("closing_comic","closing_joke"):
        review.append("Szerkesztői ellenőrzés: eredetiség, érthetőség és megfelelő hossz.")
    status="failed" if blocking else ("needs_review" if review else "passed")
    return {"status":status,"issues":blocking+review,"blocking_issues":blocking,
            "review_issues":review,"body_length":len(body),"source_present":bool(source_url),
            "section_checks":len(review)+len(blocking)}


def collect(operation):
    section=operation["section_code"]
    count=int((operation.get("request_payload") or {}).get("count") or os.getenv("COLLECTION_COUNT","5"))
    if section=="world_explorer_dinosaurs":
        topics=collect_dinosaur_topics(count)
    else:
        topics=collect_section_topics(section,count)
    if not topics:
        raise RuntimeError("A kiválasztott rovat gyűjtője nem talált menthető témát. Ellenőrizd a forrásokat vagy próbáld újra később.")
    saved=rest("POST","shard_topics",{"on_conflict":"deduplication_key"},topics,
               "resolution=ignore-duplicates,return=representation") or []
    return {"collected_count":len(topics),"saved_count":len(saved),
            "duplicate_count":max(0,len(topics)-len(saved)),"section":get_section(section)["name"]}


def select_topic_image_url(section_code, topic):
    """Return only a source-attributed HTTPS image URL for supported image sections."""
    attribution=topic.get("attribution") or {}
    image=attribution.get("image") or {}
    if section_code=="world_explorer_dinosaurs" and attribution.get("image_reusable") is True:
        candidate=image.get("display_url")
    elif section_code=="art_of_the_day" and image.get("image_reusable") is True:
        payload=topic.get("source_payload") or {}
        candidate=payload.get("image_url") or (topic.get("topic_metadata") or {}).get("image_url")
    else:
        return None
    candidate=str(candidate or "").strip()
    return candidate if candidate.startswith("https://") else None


def generate_article(operation):
    from world_shards.ai_gateway import DEFAULT_GEMINI_SCHEMA,get_active_context,generate_active_text,provider_available,set_active_provider
    from world_shards.model_policy import provider_order_for_section
    from world_shards.quota_policy import configured_budget, reserve_provider_budget, release_provider_budget
    from ai_usage_telemetry import set_usage_context, mark_last_usage_outcome
    section=operation["section_code"]; topic_id=operation["topic_id"]
    rows=rest("GET","shard_topics",{"id":"eq."+topic_id,"section_code":"eq."+section,"select":"*","limit":"1"}) or []
    if not rows: raise RuntimeError("A kiválasztott témarekord nem található.")
    topic=rows[0]; prompt=build_prompt(section,topic)
    set_usage_context(section_code=section, operation="manual_article_generation:" + str(operation["id"]), section_detail=section)
    models={
      "gemini_primary":os.getenv("GEMINI_MODEL","gemini-3.8-flash"),
      "gemini_secondary":os.getenv("GEMINI_FALLBACK_MODEL","gemini-3.5-flash-lite"),
      "cloudflare":os.getenv("CLOUDFLARE_TEXT_MODEL","@cf/meta/llama-3.3-70b-instruct-fp8-fast"),
      "groq":os.getenv("GROQ_MODEL","openai/gpt-oss-120b"),
    }
    providers=[(provider,models[provider]) for provider in provider_order_for_section(section)]
    failures=[]; generated=None
    for provider,model in providers:
        completion_reserve=4096  # Reserve the full max_output_tokens for every provider.
        estimated_request_tokens=(len(prompt)+3)//4+completion_reserve
        available,reason=provider_available(provider,model,section=section,estimated_tokens=estimated_request_tokens)
        if not available:
            failures.append(provider+": "+reason); continue
        reservation=None
        try:
            budget_provider="gemini" if provider in ("gemini_primary","gemini_secondary") else provider
            if configured_budget(budget_provider) is not None:
                reservation=reserve_provider_budget(budget_provider,section,operation["id"],estimated_request_tokens)
                if not reservation.get("allowed"):
                    failures.append(provider+": "+str(reservation.get("reason") or "A közös napi AI-keretből nem foglalható elegendő kapacitás."))
                    continue
            set_active_provider(provider,model,section=section)
            raw=generate_active_text(prompt,response_schema=DEFAULT_GEMINI_SCHEMA,
                                     max_output_tokens=4096,model_override=model)
            generated=parse_json(raw)
            break
        except Exception as error:
            failures.append(provider+"/"+model+": "+str(error))
        finally:
            if reservation and reservation.get("allowed"):
                release_provider_budget(budget_provider,operation["id"])
    if generated is None:
        raise RuntimeError("Egyik engedélyezett ingyenes AI-szolgáltató sem adott használható választ. "+" | ".join(failures))
    article={"title":str(generated.get("title") or "").strip(),
             "summary":str(generated.get("summary") or "").strip(),
             "body":str(generated.get("body") or "").strip()}
    context=get_active_context()
    versions=rest("GET","shard_articles",{"topic_id":"eq."+topic_id,"select":"version","order":"version.desc","limit":"1"}) or []
    version=int(versions[0]["version"])+1 if versions else 1
    image_url=select_topic_image_url(section,topic)
    source={"source_name":topic.get("source_name"),"source_url":topic.get("source_url"),
            "source_id":topic.get("source_id"),"attribution":attribution,
            "license_notice":attribution.get("text_license_notice")}
    inserted=rest("POST","shard_articles",None,{
        "topic_id":topic_id,"section_code":section,"version":version,**article,
        "image_url":image_url,"source_attribution":source,
        "provider":context.get("provider"),"model":context.get("model"),
        "generation_operation_id":operation["id"],"quality_status":"pending",
        "quality_report":{"status":"pending","message":"A minőségellenőrzés külön, kézi műveletként indítható."},
        "status":"draft"
    },"return=representation") or []
    if not inserted: raise RuntimeError("A generált cikk mentése sikertelen.")
    rest("PATCH","shard_topics",{"id":"eq."+topic_id},{"status":"used","updated_at":datetime.now(timezone.utc).isoformat()})
    mark_last_usage_outcome("article_generated_pending_quality")
    return {"article_id":inserted[0]["id"],"version":version,
            "quality_status":"pending","provider":context.get("provider"),
            "model":context.get("model"),"fallbacks":failures}


def run_quality_check(operation):
    article_id=operation.get("article_id")
    rows=rest("GET","shard_articles",{"id":"eq."+str(article_id),"section_code":"eq."+operation["section_code"],"select":"*","limit":"1"}) or []
    if not rows: raise RuntimeError("A minőségellenőrzéshez kiválasztott cikk nem található.")
    article=rows[0]
    topics=rest("GET","shard_topics",{"id":"eq."+article["topic_id"],"select":"*","limit":"1"}) or []
    if not topics: raise RuntimeError("A cikkhez tartozó témarekord nem található.")
    report=quality_check(operation["section_code"],article,topics[0])
    status="quality_failed" if report["status"]=="failed" else "ready_for_review"
    rest("PATCH","shard_articles",{"id":"eq."+article_id},{
        "quality_status":report["status"],"quality_report":report,"status":status,
        "updated_at":datetime.now(timezone.utc).isoformat()
    })
    return {"article_id":article_id,"quality":report,"article_status":status}

def run():
    operation_id=os.getenv("OPERATION_ID","").strip()
    if not operation_id: raise RuntimeError("Hiányzik az OPERATION_ID.")
    rows=rest("GET","shard_content_operations",{"id":"eq."+operation_id,"select":"*","limit":"1"}) or []
    if not rows: raise RuntimeError("A műveleti rekord nem található.")
    op=rows[0]
    if op["status"] in ("succeeded","cancelled"): return
    if op["section_code"]!=os.getenv("SECTION_CODE","") or op["operation_type"]!=os.getenv("OPERATION_ACTION",""):
        raise RuntimeError("A workflow bemenete nem egyezik a mentett műveleti rekorddal.")
    if os.getenv("TOPIC_ID"): op["topic_id"]=os.getenv("TOPIC_ID")
    if os.getenv("ARTICLE_ID"): op["article_id"]=os.getenv("ARTICLE_ID")
    update_operation(operation_id,status="running",started_at=datetime.now(timezone.utc).isoformat())
    try:
        if op["operation_type"]=="collect_topics": result=collect(op)
        elif op["operation_type"]=="generate_article": result=generate_article(op)
        elif op["operation_type"]=="quality_check": result=run_quality_check(op)
        else: raise RuntimeError("Nem támogatott művelettípus.")
        update_operation(operation_id,status="succeeded",result_payload=result,
                         completed_at=datetime.now(timezone.utc).isoformat(),error_message=None)
        print(json.dumps(result,ensure_ascii=False))
    except Exception as error:
        update_operation(operation_id,status="failed",error_message=str(error)[:4000],
                         result_payload={"traceback":traceback.format_exc()[-8000:]},
                         completed_at=datetime.now(timezone.utc).isoformat())
        raise

if __name__=="__main__": run()
