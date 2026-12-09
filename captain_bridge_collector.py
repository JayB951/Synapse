"""Daily open-ended sci-fi command dilemma for WORLD SHARDS."""
import json, logging, os, re, time
from datetime import datetime
from zoneinfo import ZoneInfo
import requests
from resilient_storage import create_resilient_client
from gemini_budget import mark_quota_exhausted, quota_exhausted
from groq_text import configured as groq_configured, quota_exhausted as groq_quota_exhausted, generate_json as groq_generate_json
from ai_provider_fallback import configured as cloudflare_configured, generate_json as cloudflare_generate_json
from ai_usage_telemetry import record_usage, set_usage_context
LOGGER=logging.getLogger("world-shards-captain-bridge"); TZ=ZoneInfo("Europe/Budapest")
URL="https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
HEADERS={"User-Agent":"WORLD-SHARDS/1.0 (https://github.com/JayB951/Synapse)"}
SCENARIOS=[
{"key":"voyager-relay-quarantine","universe":"Star Trek: Voyager","vessel":"USS Voyager","role":"a csillaghajó kapitánya","seed":"Egy sérült jeladó egy hold mögül menekülő civilek életjeleit továbbítja. A jel titkosított, a szenzorok pedig ismeretlen fertőzés nyomait észlelik a térségben."},
{"key":"enterprise-d-silent-colony","universe":"Star Trek: The Next Generation","vessel":"USS Enterprise-D","role":"a csillaghajó kapitánya","seed":"Egy kolónia minden kommunikációja megszakad, de a felszíni életfenntartó rendszerek tovább működnek. A szenzorok nem mutatnak életjelet, miközben egy menekülő komp közeledik."},
{"key":"ds9-docking-crisis","universe":"Star Trek: Deep Space Nine","vessel":"Deep Space Nine","role":"az állomás parancsnoka","seed":"Egy túlzsúfolt menekülthajó dokkolást kér. A reaktora instabil, fedélzetén politikai foglyok és sérültek vannak, a dokkológyűrű egyik szektora karbantartás alatt áll."},
{"key":"babylon-five-treaty-ship","universe":"Babylon 5","vessel":"Babylon 5","role":"az állomás parancsnoka","seed":"Egy diplomáciai hajó sérülten sodródik az állomás felé. Két ellenséges delegáció tartózkodik rajta, és mindkettő azt állítja, hogy a másik szabotálta a hajót."},
{"key":"tycho-oxygen-leak","universe":"The Expanse","vessel":"Tycho Station","role":"az állomás parancsnoka","seed":"Az egyik lakógyűrűben oxigénszivárgást jeleznek, miközben egy azonosítatlan teherhajó sürgős dokkolást kér. A rakománya létfontosságú alkatrészeket tartalmazhat, a jeladója azonban hamisított."},
{"key":"nostromo-signal","universe":"Alien","vessel":"Nostromo","role":"a kereskedelmi űrhajó kapitánya","seed":"Egy távoli holdról érkező vészjelzés kivizsgálása szerződéses kötelezettség. A leszállócsapat nem válaszol, a fedélzeti rendszer pedig új biológiai mintát azonosít."},
{"key":"atlantis-shield","universe":"Stargate Atlantis","vessel":"Atlantis","role":"az expedíció parancsnoka","seed":"A város pajzsa fokozatosan lemerül, miközben egy expedíciós csapat idegen laboratóriumban rekedt. A kapu rövid időre aktiválható, de minden bekapcsolás gyorsítja a pajzs összeomlását."},
{"key":"citadel-relay-anomaly","universe":"Mass Effect","vessel":"Citadel","role":"az állomás biztonsági parancsnoka","seed":"Egy tömegrelé váratlanul energiát táplál vissza a Citadellára. A jelenség megszüntethető egy dokkszektor lezárásával, de ott több ezer civil rekedt."},
{"key":"omega-medbay","universe":"Mass Effect","vessel":"Omega","role":"az állomás ideiglenes parancsnoka","seed":"Egy klinika ismeretlen idegméreggel kezelt betegeket fogad. A gyógyszerkészlet csak az egyik csoport stabilizálására elég; egy rivális frakció politikai engedményért kínál utánpótlást."},
{"key":"solaris-echo","universe":"Eredeti sci-fi helyzet","vessel":"Solaris Station","role":"a kutatóállomás parancsnoka","seed":"Egy bolygó olyan üzenetet küld vissza, amely szó szerint egy órával később hangzik el az állomáson. A következő üzenet balesetre figyelmeztet, de nem derül ki, kit érint."},
{"key":"talos-reactor","universe":"Prey (2017)","vessel":"Talos I","role":"az állomás parancsnoka","seed":"A reaktor vészleállítása egy teljes szektort hermetikusan lezárna. Onnan egy sérült tudós olyan adatokat küld, amelyek nélkül a fenyegetés természetéről sem lehet biztosat tudni."},
{"key":"empok-nor-rescue","universe":"Star Trek: Deep Space Nine","vessel":"Empok Nor","role":"a mentőexpedíció parancsnoka","seed":"Egy elhagyott állomásról életjelet fog a csapat. A fedélzeti energia csak egy szektor átvizsgálására elég, a jel forrását pedig régi naplók veszélyesnek jelölik."},
{"key":"yamato-rescue-choice","universe":"Space Battleship Yamato","vessel":"Yamato","role":"a csatahajó kapitánya","seed":"Egy távoli mentőjelzés és a küldetés időkritikus célpontja egyszerre kerül az útvonalba. Csak az egyik út járható úgy, hogy maradjon elég üzemanyag a visszatérésre."},
{"key":"tardis-fractured-minute","universe":"Doctor Who","vessel":"TARDIS","role":"az időutazó expedíció vezetője","seed":"Egy város lakói ugyanazt a percet élik át újra, de minden körben eggyel kevesebben emlékeznek. A jelenség megszüntethetőnek tűnik, de egyetlen személy emlékének feláldozásával."}
]
def choose_scenario(date,used_keys=()):
 used={str(x).casefold() for x in used_keys}; available=[x for x in SCENARIOS if x["key"].casefold() not in used]
 if not available: raise RuntimeError("A Kapitány a hídon helyzetkészlete elfogyott.")
 return available[datetime.strptime(date,"%Y-%m-%d").date().toordinal()%len(available)]
def _parse(raw):
 text=str(raw or "").strip(); fence=chr(96)*3
 if text.startswith(fence):
  text=text[len(fence):].strip()
  if text.lower().startswith("json"): text=text[4:].strip()
  if text.endswith(fence): text=text[:-len(fence)].strip()
 value=json.loads(text)
 if not isinstance(value,dict): raise RuntimeError("A kapitányi válasz nem JSON objektum.")
 return value
def validate_story(result):
 if not isinstance(result,dict): raise RuntimeError("A kapitányi történet nem objektum.")
 keys=("title","situation","first_decision","twist","second_decision","closing_question")
 if not all(str(result.get(k) or "").strip() for k in keys): raise RuntimeError("Hiányzó kapitányi történetrész.")
 if "?" not in result["closing_question"]: raise RuntimeError("A történetnek nyitott kérdéssel kell végződnie.")
 first = str(result["first_decision"]).casefold()
 if not re.search(r"\b(vagy|illetve|alternatív[áa]t|két lehetőség|két út)\b", first):
  raise RuntimeError("Az első döntési pontnak legalább két nyitva hagyott lehetőséget kell bemutatnia.")
 if re.search(r"\b(a kapitány|parancsnok)\s+(?:úgy döntött|azt választotta|elrendelte|utasítást adott|a mellett döntött)\b", first):
  raise RuntimeError("Az első döntési pont nem dönthet a kapitány helyett.")
 twist = str(result["twist"]).casefold()
 if re.search(r"\b(miután a kapitány döntött|a választott megoldás után|a parancs végrehajtása után|az első döntés következtében)\b", twist):
  raise RuntimeError("A fordulat nem épülhet egy még meg nem hozott első döntésre.")
 text=" ".join(str(result[k]) for k in keys).casefold()
 if re.search(r"\b(a kapitány úgy döntött|a helyzet megoldódott|végül sikerült megmenteni|a parancs végrehajtása után)\b",text): raise RuntimeError("A kapitányi történet nem oldhatja meg a dilemmát.")
 words=len(re.findall(r"\S+",text))
 if words<100 or words>330: raise RuntimeError(f"A történet hossza nem megfelelő: {words} szó.")
 return result
def offline_story(s):
 return {"title":f"{s['vessel']}: A visszaszámlálás","situation":s["seed"],
 "first_decision":"Az első döntésnél két út marad: azonnal beavatkozni, vállalva a fedélzet vagy az állomás biztonságát, vagy előbb további adatokat gyűjteni, miközben a veszély tovább növekszik. A személyzet mindkét lehetőség mellett erős érveket sorakoztat fel.",
 "twist":"A következő szenzorfrissítés új ellentmondást tár fel: a vészjelzés egyik része hiteles, a másik viszont olyan adatot tartalmaz, amelyet csak a hajó vagy az állomás belső rendszereiből lehetett megszerezni. A veszély tehát nem feltétlenül kívülről érkezik.",
 "second_decision":"A parancsnoknak most már nemcsak a mentés és a küldetés között kell választania. A személyzet bizalmát is meg kell őriznie, miközben a rendelkezésre álló idő és erőforrás egyre fogy.",
 "closing_question":"Ön a kapitány. Mi a parancsa?"}
def generate_story(s):
 set_usage_context(section_code="captain_bridge", edition_date=os.getenv("EDITION_DATE"), operation="captain_bridge_generation")
 prompt=f"""A WORLD SHARDS „Kapitány a hídon” rovatának eredeti sci-fi írója vagy.
Világ: {s['universe']}; hajó/állomás: {s['vessel']}; olvasói szerep: {s['role']}.
Kiinduló helyzet: {s['seed']}
Írj magyarul 160–240 szavas, önálló, filmszerű történetet. Tartsd tiszteletben a világ alapvető szabályait, de ne másolj ismert epizódot. A helyzet legyen nehéz, de megoldható. Kötelező, szigorú sorrend:
1. ALAPHELYZET: ismertesd a veszélyt, a korlátokat és az ismert tényeket.
2. ELSŐ DÖNTÉSI PONT: legalább két, egymással versengő, hihető lehetőséget mutass be. A kapitány egyik mellett SEM dönthet; mindkettő maradjon nyitva. Ne írj megtörtént parancsról, végrehajtásról vagy már bekövetkezett következményről.
3. VÁRATLAN FEJLEMÉNY: csak ezután következhet. Új, addig nem ismert tény bonyolítsa a dilemmát; ne feltételezd, hogy az olvasó már meghozta az első döntést, és ne építs egyik lehetőség végrehajtására sem.
4. MÁSODIK DÖNTÉSI PONT: az új információ fényében mutass be újabb, nehezebb választást. Ez is maradjon teljesen nyitott.
Ne oldd meg a helyzetet, ne válassz a kapitány helyett, ne értékeld a parancsot. Ne legyen kvíz vagy rajongói tudáspróba. A zárókérdés pontosan: „Ön a kapitány. Mi a parancsa?”
Csak JSON: {{"title":"rövid cím","situation":"alaphelyzet","first_decision":"első döntési pont","twist":"váratlan fejlemény","second_decision":"második döntési pont","closing_question":"Ön a kapitány. Mi a parancsa?"}}"""
 models=list(dict.fromkeys([os.getenv("GEMINI_MODEL","gemini-3.8-flash").strip(),os.getenv("GEMINI_FALLBACK_MODEL","gemini-3.5-flash-lite").strip()])) if os.getenv("GEMINI_API_KEY","").strip() and not quota_exhausted() else []; errors=[]
 for model in models:
  if not model: continue
  started=time.monotonic(); recorded=False
  try:
   r=requests.post(URL.format(model=model),params={"key":os.environ["GEMINI_API_KEY"]},json={"contents":[{"parts":[{"text":prompt}]}],"generationConfig":{"responseMimeType":"application/json","temperature":0.95,"maxOutputTokens":1400}},headers=HEADERS,timeout=55)
   if r.status_code==429:
    detail=(r.text or "")[:1000]
    record_usage("gemini",model,status="provider_error",error=detail,duration_ms=int((time.monotonic()-started)*1000),metadata={"http_status":429,"quota_or_rate_limit":True})
    recorded=True; mark_quota_exhausted("Gemini HTTP 429 (%s): %s"%(model,detail)); errors.append(model+":429"); break
   r.raise_for_status(); data=r.json(); raw="".join(p.get("text","") for p in data["candidates"][0]["content"]["parts"] if p.get("text"))
   u=data.get("usageMetadata") or {}
   record_usage("gemini",model,usage=u,prompt=prompt,output=raw,duration_ms=int((time.monotonic()-started)*1000),request_id=getattr(r,"headers",{}).get("x-request-id"))
   recorded=True
   result=validate_story(_parse(raw))
   metrics={"provider":"gemini","model":model,"prompt_tokens":int(u.get("promptTokenCount") or 0),"output_tokens":int(u.get("candidatesTokenCount") or 0),"total_tokens":int(u.get("totalTokenCount") or 0),"duration_seconds":round(time.monotonic()-started,2)}
   LOGGER.info("Captain Bridge Gemini metrics model=%s prompt_tokens=%s output_tokens=%s total_tokens=%s duration_seconds=%s",model,metrics["prompt_tokens"],metrics["output_tokens"],metrics["total_tokens"],metrics["duration_seconds"])
   return result,metrics
  except Exception as exc:
   if not recorded: record_usage("gemini",model,status="provider_error",error=exc,duration_ms=int((time.monotonic()-started)*1000),metadata={"token_usage":"unknown"})
   errors.append(f"{model}:{type(exc).__name__}:{exc}"); LOGGER.warning("Kapitány a hídon modellhiba (%s): %s",model,exc)
 if cloudflare_configured():
  try:
   generated=cloudflare_generate_json(prompt,system_prompt="A WORLD SHARDS Kapitány a hídon magyar sci-fi szerzője vagy. Csak JSON objektumot adj vissza.",max_tokens=1400,temperature=0.95,timeout=90)
   generated=validate_story(generated)
   metrics={"provider":"cloudflare","model":os.getenv("CLOUDFLARE_TEXT_MODEL","@cf/meta/llama-3.3-70b-instruct-fp8-fast"),"prompt_tokens":0,"output_tokens":0,"total_tokens":0,"duration_seconds":0}
   LOGGER.warning("Kapitány a hídon Cloudflare fallback sikeres.")
   return generated,metrics
  except Exception as exc:
   errors.append("cloudflare:"+str(exc)); LOGGER.warning("Kapitány a hídon Cloudflare fallback sikertelen; Groq következik: %s",exc)
 if groq_configured() and not groq_quota_exhausted():
  try:
   generated=groq_generate_json(prompt,system_prompt="A WORLD SHARDS Kapitány a hídon magyar sci-fi szerzője vagy. Csak JSON objektumot adj vissza.",max_tokens=1400,temperature=0.95,timeout=60)
   generated=validate_story(generated)
   metrics={"provider":"groq","model":os.getenv("GROQ_MODEL","openai/gpt-oss-120b"),"prompt_tokens":0,"output_tokens":0,"total_tokens":0,"duration_seconds":0}
   LOGGER.warning("Kapitány a hídon Groq fallback sikeres.")
   return generated,metrics
  except Exception as exc: errors.append("groq:"+str(exc)); LOGGER.warning("Kapitány a hídon Groq fallback sikertelen: %s",exc)
 LOGGER.warning("Kapitány a hídon offline tartalék indul: %s"," | ".join(errors[-2:]))
 return offline_story(s),{"provider":"offline","model":"deterministic-template","prompt_tokens":0,"output_tokens":0,"total_tokens":0,"duration_seconds":0}
def build_record(date,scenario,generated=None,usage=None):
 if generated is None: generated,usage=generate_story(scenario)
 generated=validate_story(generated)
 body="ALAPHELYZET\n"+generated["situation"].strip()+"\n\nELSŐ DÖNTÉSI PONT\n"+generated["first_decision"].strip()+"\n\nVÁRATLAN FEJLEMÉNY\n"+generated["twist"].strip()+"\n\nMÁSODIK DÖNTÉSI PONT\n"+generated["second_decision"].strip()+"\n\nNYITOTT VÉG\n"+generated["closing_question"].strip()
 return {"section_code":"captain_bridge","title":generated["title"].strip(),"summary":f"{scenario['vessel']} parancsnokaként nehéz, de megoldható döntési helyzettel kell szembenézned.","body":body,"source_name":"WORLD SHARDS – Kapitány a hídon","source_url":None,"source_language":"hu","status":"candidate","relevance_score":100,
 "metadata":{"content_type":"captain_bridge","edition_date":date,"scenario_key":scenario["key"],"universe":scenario["universe"],"vessel_or_station":scenario["vessel"],"commander_role":scenario["role"],"first_decision":generated["first_decision"],"second_decision":generated["second_decision"],"ai_usage":usage or {"provider":"offline","model":"deterministic-template","prompt_tokens":0,"output_tokens":0,"total_tokens":0,"duration_seconds":0}}}
def main():
 logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s"); date=os.getenv("EDITION_DATE") or datetime.now(TZ).date().isoformat()
 client=create_resilient_client(os.getenv("SUPABASE_URL"),os.getenv("SUPABASE_SECRET_KEY"))
 existing=client.table("shard_content_items").select("id").eq("section_code","captain_bridge").contains("metadata",{"edition_date":date}).limit(1).execute()
 if existing.data: LOGGER.info("A mai Kapitány a hídon már elkészült."); return
 rows=client.table("shard_content_items").select("metadata").eq("section_code","captain_bridge").limit(3000).execute().data or []
 used={str((x.get("metadata") or {}).get("scenario_key","")).casefold() for x in rows}; scenario=choose_scenario(date,used); record=build_record(date,scenario)
 saved=client.table("shard_content_items").insert(record).execute()
 if not saved.data: raise RuntimeError("A Kapitány a hídon tartalma nem menthető.")
 LOGGER.info("Kapitány a hídon kész: %s; provider=%s",scenario["vessel"],record["metadata"]["ai_usage"]["provider"])
if __name__=="__main__": main()
