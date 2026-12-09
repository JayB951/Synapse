"""Daily VS. speculative crossover feature; the outcome always remains open."""
import json, logging, os, re, time
from datetime import datetime
from zoneinfo import ZoneInfo
import requests
from resilient_storage import create_resilient_client
from gemini_budget import mark_http_429, gemini_unavailable
from groq_text import configured as groq_configured, quota_exhausted as groq_quota_exhausted, generate_json as groq_generate_json
from ai_provider_fallback import configured as cloudflare_configured, generate_json as cloudflare_generate_json
from ai_usage_telemetry import record_usage, set_usage_context

LOGGER=logging.getLogger("world-shards-vs")
TZ=ZoneInfo("Europe/Budapest")
URL="https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
HEADERS={"User-Agent":"WORLD-SHARDS/1.0 (https://github.com/JayB951/Synapse)"}
DUELS=[
{"key":"batman-rebirth-black-panther-earth616","a":"Batman","av":"DC Újjászületés-korszak képregényei, fő folytonosság","b":"Black Panther","bv":"Marvel Earth-616 képregények","arena":"Több szintes, elhagyott csúcstechnológiás közlekedési csomópont karbantartó alagutakkal","prep":"Mindketten 20 percet kapnak a helyszín felmérésére; külső segítség nincs","limits":"Batman nem hozhat kifejezetten T’Challa ellen készített eszközt; T’Challa a szokásos vibrániumruháját és felszerelését használhatja"},
{"key":"wolverine-earth616-captain-america-earth616","a":"Wolverine","av":"Marvel Earth-616 képregények, adamantium skeleton","b":"Captain America","bv":"Marvel Earth-616 képregények, Steve Rogers","arena":"Elhagyott ipari kikötő konténerekkel és nyílt rakparttal","prep":"Nincs előzetes felkészülés; a találkozás váratlan","limits":"Wolverine regenerációja és érzékei működnek; Rogers a szokásos pajzsát használja; egyikük sem kap külső segítséget"},
{"key":"superman-rebirth-savage-hulk","a":"Superman","av":"DC Újjászületés-korszak képregényei, szokásos napenergiával működő változat","b":"Hulk","bv":"Marvel Earth-616 képregények, Savage Hulk","arena":"Lakottól mentes mesterséges holdbázis sérülékeny szerkezettel","prep":"Mindketten tíz percet kapnak a terep felmérésére","limits":"Nincs kriptonit, vörös napfény vagy erősítés; a bázis épségének megőrzése stratégiai korlát"},
{"key":"terminator-t800-predator-1987","a":"T-800","av":"The Terminator (1984), eredeti endoszkeleton","b":"Yautja hunter","bv":"Predator (1987), klasszikus dzsungelvadász","arena":"Éjszakai dzsungel egy elhagyott kutatóállomás körül","prep":"Nincs felkészülés; mindkét fél csak a filmjében látott felszereléssel érkezik","limits":"A T-800 nem kap hálózati támogatást; a vadász álcázása és eszközei a filmben látott korlátokkal működnek"},
{"key":"data-tng-vision-mcu","a":"Data","av":"Star Trek: The Next Generation, a sorozat késői szakaszának Soong-androidja","b":"Vision","bv":"Marvel Moziverzum, a Végtelen háború előtti szintetikus test","arena":"Sérült automatizált űrállomás részben működő rendszerekkel","prep":"Mindketten 15 percet kapnak az állomás feltérképezésére","limits":"Data nem kap Csillagflotta-flottatámogatást; Vision nem kap Bosszúálló-támogatást vagy Végtelen Követ"},
{"key":"ripley-aliens-sarah-connor-t2","a":"Ellen Ripley","av":"Aliens (1986), a Sulaco-expedíció felszerelése","b":"Sarah Connor","bv":"Terminátor 2 (1991), tapasztalt túlélő","arena":"Elhagyott föld alatti ipari komplexum szűk folyosókkal és karbantartó járatokkal","prep":"Mindketten tíz percet kapnak a terep felderítésére","limits":"Ripley kizárólag az Aliensben látott M41A pulse rifle-t, M240 lángszóró-egységet és power loadert használhatja; Connor a Terminátor 2-ben ténylegesen látott sörétes puskával és a helyszínen található improvizációval számolhat; nincs rakétavető, molotov vagy külső fegyver"},
{"key":"vader-original-trilogy-magneto-earth616","a":"Darth Vader","av":"Star Wars eredeti trilógia, A Birodalom visszavág korszakának változata","b":"Magneto","bv":"Marvel Earth-616 képregények, classic magnetic abilities","arena":"Elhagyott, fémszerkezetekkel teli ipari üzem","prep":"No preparation","limits":"Mindketten csak a saját történetükben bemutatott képességeket és korlátokat használhatják; egyiküknek sincs előre telepített csapdája"},
{"key":"spider-man-mcu-nightwing-rebirth","a":"Spider-Man","av":"Marvel Moziverzum, Peter Parker a Nincs hazaút utáni időszakban","b":"Nightwing","bv":"DC Újjászületés-korszak képregényei, Dick Grayson","arena":"Kiürített városnegyed háztetőkkel és szűk sikátorokkal","prep":"Mindketten öt percet kapnak a terep megfigyelésére","limits":"Peter hálóvetői és pókérzéke működik; Nightwing a szokásos felszerelését használja; civilek veszélyeztetése kizáró ok"},
{"key":"mandalorian-s2-boba-book","a":"Din Djarin","av":"The Mandalorian, a második évad vége, beskar páncéllal","b":"Boba Fett","bv":"The Book of Boba Fett, páncélos fejvadász","arena":"Sziklás sivatagi település fedett átjárókkal és romos utcákkal","prep":"Nincs felkészülés; csak a saját alapfelszerelésüket hozzák","limits":"Nincs külső szövetséges, űrhajó vagy kíséret; a jetpackek és távolsági eszközök a sorozatokban látott módon használhatók"},
{"key":"powerpuff-original-fantastic-four-earth616","a":"The Powerpuff Girls","av":"Az 1998-as animációs sorozat eredeti változata, a három lány csapatként","b":"Fantastic Four","bv":"Marvel Earth-616 képregények, classic Reed, Sue, Johnny and Ben lineup","arena":"Lakottól mentes automatizált tudományos város","prep":"Mindkét csapat tíz percet kap a helyszín felmérésére","limits":"Mindkét csapat együttműködik; nincs külső szövetséges vagy előre telepített csapda; a járulékos károk elkerülése is korlát"},
{"key":"iron-man-mcu-green-lantern-film","a":"Iron Man","av":"Marvel Moziverzum, Mark 85 páncél","b":"Green Lantern","bv":"A 2011-es film, Hal Jordan már tapasztalt gyűrűhasználóként","arena":"Elhagyott orbitális dokk nyitott és zárt szekciókkal","prep":"Mindketten tíz percet kapnak a dokk felmérésére","limits":"Tony csak a Mark 85-öt használhatja; Hal gyűrűje koncentrációt igényel és energiája véges; nincs külső segítség"}
]
def choose_duel(date,used_pair_keys=()):
 used={str(x).casefold() for x in used_pair_keys}; available=[x for x in DUELS if x["key"].casefold() not in used]
 if not available: raise RuntimeError("A VS. párosítási készlet elfogyott.")
 return available[datetime.strptime(date,"%Y-%m-%d").date().toordinal()%len(available)]
def _parse(raw):
 text=str(raw or "").strip(); fence=chr(96)*3
 if text.startswith(fence):
  text=text[len(fence):].strip()
  if text.lower().startswith("json"): text=text[4:].strip()
  if text.endswith(fence): text=text[:-len(fence)].strip()
 value=json.loads(text)
 if not isinstance(value,dict): raise RuntimeError("A VS. válasz nem JSON objektum.")
 return value
def validate_duel_result(result, relaxed=False, duel=None):
 if not isinstance(result,dict): raise RuntimeError("A VS. eredmény nem objektum.")
 if any(k in result for k in ("winner","winning_side","verdict","reasoning")): raise RuntimeError("A VS. kimenet nem tartalmazhat győztest vagy győztesindoklást.")
 if not all(str(result.get(k) or "").strip() for k in ("why_interesting","closing_question")): raise RuntimeError("Hiányzó VS. mező.")
 beats=result.get("encounter_beats")
 minimum=2 if relaxed else 4
 if not isinstance(beats,list) or len(beats)<minimum: raise RuntimeError(f"Legalább {minimum} jelenetütem szükséges.")
 if not relaxed and len(beats)>6: raise RuntimeError("Első generálásnál legfeljebb hat jelenetütem szükséges.")
 text=" ".join([str(result["why_interesting"]),*map(str,beats),str(result["closing_question"])]).casefold()
 if not relaxed and len(text.split())>220: raise RuntimeError("Első generálásnál legfeljebb 220 szó szükséges.")
 if re.search(r"\b(a győztes|a nyertes|egyértelműen nyer|legyőzi|legyőzte|győzelme)\b",text): raise RuntimeError("A VS. nem hirdethet győztest.")
 if "?" not in str(result["closing_question"]): raise RuntimeError("A VS. zárása kérdés legyen.")
 if duel:
  beats_text=" ".join(map(str,beats)).casefold()
  if str(duel["a"]).casefold() not in beats_text or str(duel["b"]).casefold() not in beats_text:
   raise RuntimeError("A VS. jelenetütemeknek mindkét résztvevőt konkrétan szerepeltetniük kell.")
 return result


def _flexible_vs_prompt(prompt, error):
 return prompt + f"""

MÁSODIK, RUGALMAS HELYREÁLLÍTÓ GENERÁLÁS:
Az első változat ellenőrzési hibája: {error}
A jelenetütemek száma és a pontos terjedelem már nem merev követelmény;
kevesebb, de tartalmilag erős jelenet is elfogadható. A minőségi alapok kötelezők:
mindkét résztvevő képességei és korlátai jelenjenek meg, legyen köztük konkrét
ellenlépés és taktikai alkalmazkodás, a helyszín számítson, a változatok ne keveredjenek,
és semmilyen formában ne hirdess győztest. A kimenetel maradjon nyitott.
Kizárólag JSON objektumot adj vissza.
"""


def offline_duel(d):
 return {"why_interesting":f"{d['a']} és {d['b']} eltérő képességekkel és taktikai ösztönökkel érkezik. A környezet és a korlátozott felkészülés legalább annyit számít, mint a nyers erő.",
 "encounter_beats":[f"{d['a']} a saját ismert erősségeire és a terep gyors felmérésére támaszkodik, miközben {d['b']} megpróbálja megtörni ezt a ritmust.","A fedezékek, a látótávolság és a mozgástér mindkét fél számára lehetőséget és kockázatot teremtenek.",f"{d['b']} olyan ellenlépést választ, amely kihasználja a saját eszköztárát, de közben egy új sebezhető pontot is feltár.",f"{d['a']} alkalmazkodik; a következő pillanatban már az információ és a kockázatvállalás kerül előtérbe.","A jelenet nyitva marad: mindkét félnek van még használható eszköze, és egyik következő döntés sem következmények nélküli."],
 "closing_question":"Te kire fogadnál? Ki nyerné ezt az összecsapást?"}
def generate_duel(d):
 set_usage_context(section_code="vs", edition_date=os.getenv("EDITION_DATE"), operation="vs_duel_generation")
 prompt=f"""A WORLD SHARDS VS. rovatának szerkesztője vagy. Írj magyarul legfeljebb 220 szavas, eredeti, kiegyensúlyozott összecsapást.
A fél: {d['a']} — {d['av']}; B fél: {d['b']} — {d['bv']}.
Helyszín: {d['arena']}; felkészülés: {d['prep']}; korlátok: {d['limits']}.
A verziókat ne keverd. Minden prózai szöveg magyarul készüljön. A korlátok mezőben felsorolt felszerelést kezeld szigorú engedélyezett listaként: ne találj ki más fegyvert, technológiát vagy képességet. Ha valamely eszköz nem szerepel biztosan az adott változatban, ne említsd. Mindkét félnek adj reális esélyt, legalább négy konkrét taktikai fordulattal. Ne hirdess győztest, ne adj valószínűségi ítéletet, ne zárd le a vitát. Ne másolj ismert jelenetet vagy párbeszédet. A zárókérdés hagyja az olvasóra, ki nyerne.
Csak JSON: {{"why_interesting":"2 mondat","encounter_beats":["4-6 konkrét jelenetütem"],"closing_question":"egy kérdés"}}"""
 models=list(dict.fromkeys([os.getenv("GEMINI_MODEL","gemini-3.8-flash").strip(),os.getenv("GEMINI_FALLBACK_MODEL","gemini-3.5-flash-lite").strip()])) if os.getenv("GEMINI_API_KEY","").strip() and not gemini_unavailable() else []
 errors=[]
 for model in models:
  if not model: continue
  for attempt in range(2):
   attempt_prompt=prompt if attempt==0 else _flexible_vs_prompt(prompt,errors[-1] if errors else "az első generálás formai vagy tartalmi ellenőrzése")
   started=time.monotonic(); recorded=False
   try:
    r=requests.post(URL.format(model=model),params={"key":os.environ["GEMINI_API_KEY"]},json={"contents":[{"parts":[{"text":attempt_prompt}]}],"generationConfig":{"responseMimeType":"application/json","temperature":0.85,"maxOutputTokens":1200}},headers=HEADERS,timeout=55)
    if r.status_code==429:
     detail=(r.text or "")[:1000]
     record_usage("gemini",model,status="provider_error",error=detail,duration_ms=int((time.monotonic()-started)*1000),metadata={"http_status":429,"quota_or_rate_limit":True,"attempt":attempt+1})
     recorded=True; mark_http_429("Gemini HTTP 429 (%s): %s"%(model,detail)); errors.append(model+":429"); break
    r.raise_for_status(); data=r.json(); raw="".join(p.get("text","") for p in data["candidates"][0]["content"]["parts"] if p.get("text"))
    u=data.get("usageMetadata") or {}
    record_usage("gemini",model,usage=u,prompt=attempt_prompt,output=raw,duration_ms=int((time.monotonic()-started)*1000),request_id=getattr(r,"headers",{}).get("x-request-id"),metadata={"attempt":attempt+1})
    recorded=True
    result=validate_duel_result(_parse(raw),relaxed=(attempt==1),duel=d)
    metrics={"provider":"gemini","model":model,"prompt_tokens":int(u.get("promptTokenCount") or 0),"output_tokens":int(u.get("candidatesTokenCount") or 0),"total_tokens":int(u.get("totalTokenCount") or 0),"duration_seconds":round(time.monotonic()-started,2)}
    LOGGER.info("VS Gemini metrics model=%s attempt=%s total_tokens=%s",model,attempt+1,metrics["total_tokens"])
    return result,metrics
   except Exception as exc:
    if not recorded: record_usage("gemini",model,status="provider_error",error=exc,duration_ms=int((time.monotonic()-started)*1000),metadata={"token_usage":"unknown","attempt":attempt+1})
    errors.append(f"{model}:{type(exc).__name__}:{exc}"); LOGGER.warning("VS. modellhiba (%s, %s. próba): %s",model,attempt+1,exc)
   if gemini_unavailable(): break
  if gemini_unavailable(): break
 if cloudflare_configured():
  try:
   generated=cloudflare_generate_json(prompt,system_prompt="A WORLD SHARDS VS. magyar szerkesztője vagy. Elsőre legalább négy konkrét taktikai jelenetütemet adj; második próbánál a tartalmi minőség fontosabb a darabszámnál. Győztest soha ne hirdess. Csak JSON objektumot adj vissza.",max_tokens=1200,temperature=0.85,timeout=90)
   try: generated=validate_duel_result(generated,duel=d)
   except RuntimeError as first_error:
    generated=cloudflare_generate_json(_flexible_vs_prompt(prompt,first_error),system_prompt="Javítsd a VS. összecsapást; a tartalmi minőség elsődleges, a forma rugalmas. Győztest ne hirdess.",max_tokens=1200,temperature=0.75,timeout=90)
    generated=validate_duel_result(generated,relaxed=True,duel=d)
   metrics={"provider":"cloudflare","model":os.getenv("CLOUDFLARE_TEXT_MODEL","@cf/meta/llama-3.3-70b-instruct-fp8-fast"),"prompt_tokens":0,"output_tokens":0,"total_tokens":0,"duration_seconds":0}
   LOGGER.warning("VS. Cloudflare fallback sikeres.")
   return generated,metrics
  except Exception as exc: errors.append("cloudflare:"+str(exc)); LOGGER.warning("VS. Cloudflare fallback sikertelen; Groq következik: %s",exc)
 if groq_configured() and not groq_quota_exhausted():
  try:
   generated=groq_generate_json(prompt,system_prompt="A WORLD SHARDS VS. magyar szerkesztője vagy. Elsőre legalább négy konkrét taktikai jelenetütemet adj; második próbánál a tartalmi minőség fontosabb a darabszámnál. Győztest soha ne hirdess. Csak JSON objektumot adj vissza.",max_tokens=1200,temperature=0.85,timeout=60)
   try: generated=validate_duel_result(generated,duel=d)
   except RuntimeError as first_error:
    generated=groq_generate_json(_flexible_vs_prompt(prompt,first_error),system_prompt="Javítsd a VS. összecsapást; a tartalmi minőség elsődleges, a forma rugalmas. Győztest ne hirdess.",max_tokens=1200,temperature=0.75,timeout=60)
    generated=validate_duel_result(generated,relaxed=True,duel=d)
   metrics={"provider":"groq","model":os.getenv("GROQ_MODEL","openai/gpt-oss-120b"),"prompt_tokens":0,"output_tokens":0,"total_tokens":0,"duration_seconds":0}
   LOGGER.warning("VS. Groq fallback sikeres.")
   return generated,metrics
  except Exception as exc: errors.append("groq:"+str(exc)); LOGGER.warning("VS. Groq fallback sikertelen: %s",exc)
 LOGGER.warning("VS. offline tartalék indul: %s"," | ".join(errors[-2:]))
 return offline_duel(d),{"provider":"offline","model":"deterministic-template","prompt_tokens":0,"output_tokens":0,"total_tokens":0,"duration_seconds":0}
def build_record(date,duel,generated=None,usage=None):
 if generated is None: generated,usage=generate_duel(duel)
 generated=validate_duel_result(generated,relaxed=True)
 body="MIÉRT ÉRDEKES A PÁROSÍTÁS?\n"+generated["why_interesting"].strip()+"\n\nFELTÉTELEK\n"+f"Helyszín: {duel['arena']}\nFelkészülés: {duel['prep']}\nKépességek és korlátok: {duel['limits']}"+"\n\nAZ ÖSSZECSAPÁS\n"+"\n\n".join(str(x).strip() for x in generated["encounter_beats"])+"\n\nNYITOTT KÉRDÉS\n"+generated["closing_question"].strip()
 return {"section_code":"vs","title":f"VS. — {duel['a']} vs. {duel['b']}","summary":f"{duel['av']} és {duel['bv']} összecsapása. A kimenetel nyitott.","body":body,"source_name":"WORLD SHARDS – VS.","source_url":None,"source_language":"hu","status":"candidate","relevance_score":100,
 "metadata":{"content_type":"vs","edition_date":date,"vs_pair_key":duel["key"],"fighter_a":duel["a"],"fighter_a_version":duel["av"],"fighter_b":duel["b"],"fighter_b_version":duel["bv"],"arena":duel["arena"],"preparation_time":duel["prep"],"win_condition":"Feladás vagy harcképtelenség; nincs előre kijelölt győztes.","ai_usage":usage or {"provider":"offline","model":"deterministic-template","prompt_tokens":0,"output_tokens":0,"total_tokens":0,"duration_seconds":0}}}
def main():
 logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s"); date=os.getenv("EDITION_DATE") or datetime.now(TZ).date().isoformat()
 client=create_resilient_client(os.getenv("SUPABASE_URL"),os.getenv("SUPABASE_SECRET_KEY"))
 existing=client.table("shard_content_items").select("id").eq("section_code","vs").contains("metadata",{"edition_date":date}).limit(1).execute()
 if existing.data: LOGGER.info("A mai VS. már elkészült."); return
 rows=client.table("shard_content_items").select("metadata").eq("section_code","vs").limit(3000).execute().data or []
 used={str((x.get("metadata") or {}).get("vs_pair_key","")).casefold() for x in rows}; duel=choose_duel(date,used); record=build_record(date,duel)
 saved=client.table("shard_content_items").insert(record).execute()
 if not saved.data: raise RuntimeError("A VS. tartalom mentése nem sikerült.")
 LOGGER.info("VS. kész: %s vs. %s; provider=%s",duel["a"],duel["b"],record["metadata"]["ai_usage"]["provider"])
if __name__=="__main__": main()
