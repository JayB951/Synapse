"""Daily VS. speculative crossover feature; the outcome always remains open."""
import json, logging, os, re, time
from datetime import datetime
from zoneinfo import ZoneInfo
import requests
from resilient_storage import create_resilient_client
from gemini_budget import mark_quota_exhausted, quota_exhausted

LOGGER=logging.getLogger("world-shards-vs")
TZ=ZoneInfo("Europe/Budapest")
URL="https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
HEADERS={"User-Agent":"WORLD-SHARDS/1.0 (https://github.com/JayB951/Synapse)"}
DUELS=[
{"key":"batman-rebirth-black-panther-earth616","a":"Batman","av":"DC Rebirth comics, main continuity","b":"Black Panther","bv":"Marvel Earth-616 comics","arena":"Decommissioned high-tech transit hub with several levels and maintenance tunnels","prep":"Both receive 20 minutes to inspect the site; no outside help","limits":"Batman has no opponent-specific prep gear; T’Challa has his standard vibranium suit and equipment"},
{"key":"wolverine-earth616-captain-america-earth616","a":"Wolverine","av":"Marvel Earth-616 comics, adamantium skeleton","b":"Captain America","bv":"Marvel Earth-616 comics, Steve Rogers","arena":"Abandoned industrial port with containers and open quays","prep":"No preparation; unexpected encounter","limits":"Wolverine's healing and senses work; Rogers has his standard shield; neither receives support"},
{"key":"superman-rebirth-savage-hulk","a":"Superman","av":"DC Rebirth comics, standard solar-powered version","b":"Hulk","bv":"Marvel Earth-616 comics, Savage Hulk","arena":"Uninhabited artificial lunar base with a vulnerable structure","prep":"Both receive ten minutes to assess the terrain","limits":"No kryptonite, red sunlight or reinforcements; preserving the base is a strategic constraint"},
{"key":"terminator-t800-predator-1987","a":"T-800","av":"The Terminator (1984), original endoskeleton","b":"Yautja hunter","bv":"Predator (1987), classic jungle hunter","arena":"Night-time jungle around an abandoned research outpost","prep":"No preparation; both have only equipment shown in their films","limits":"No network support for T-800; hunter's camouflage and weapons retain on-screen limitations"},
{"key":"data-tng-vision-mcu","a":"Data","av":"Star Trek: The Next Generation, late-series Soong android","b":"Vision","bv":"Marvel Cinematic Universe, pre-Infinity War synthetic body","arena":"Damaged automated space station with partly functioning systems","prep":"Both get 15 minutes to map the station","limits":"Data has no Starfleet fleet support; Vision has no Avengers support or Infinity Stone"},
{"key":"ripley-aliens-sarah-connor-t2","a":"Ellen Ripley","av":"Aliens (1986), Sulaco expedition equipment","b":"Sarah Connor","bv":"Terminator 2 (1991), experienced survivor","arena":"Abandoned underground industrial complex","prep":"Both get ten minutes to scout","limits":"Ripley may use the film's military equipment and loader if found; Connor uses only plausible T2-era resources"},
{"key":"vader-original-trilogy-magneto-earth616","a":"Darth Vader","av":"Star Wars original trilogy, The Empire Strikes Back era","b":"Magneto","bv":"Marvel Earth-616 comics, classic magnetic abilities","arena":"Abandoned metal-rich industrial plant","prep":"No preparation","limits":"Both use established abilities and limits; neither has a prepared trap"},
{"key":"spider-man-mcu-nightwing-rebirth","a":"Spider-Man","av":"Marvel Cinematic Universe, Peter Parker after No Way Home","b":"Nightwing","bv":"DC Rebirth comics, Dick Grayson","arena":"Evacuated city district with rooftops and narrow alleys","prep":"Both get five minutes to observe the terrain","limits":"Peter has web-shooters and spider-sense; Nightwing has standard kit; civilian harm is disallowed"},
{"key":"mandalorian-s2-boba-book","a":"Din Djarin","av":"The Mandalorian, end of season two, beskar armor","b":"Boba Fett","bv":"The Book of Boba Fett, armored bounty hunter","arena":"Rocky desert settlement with covered passages and ruined streets","prep":"No preparation; standard personal equipment only","limits":"No outside allies, ships or escorts; jetpacks and ranged gear follow their series depiction"},
{"key":"powerpuff-original-fantastic-four-earth616","a":"The Powerpuff Girls","av":"1998 animated series, the three girls as a team","b":"Fantastic Four","bv":"Marvel Earth-616 comics, classic Reed, Sue, Johnny and Ben lineup","arena":"Uninhabited automated science city","prep":"Both teams get ten minutes to inspect the site","limits":"Both teams act together; no outside allies or pre-set traps; collateral damage remains a constraint"},
{"key":"iron-man-mcu-green-lantern-film","a":"Iron Man","av":"Marvel Cinematic Universe, Mark 85 armor","b":"Green Lantern","bv":"2011 film, Hal Jordan as an experienced ring-bearer","arena":"Abandoned orbital dock with open and enclosed sections","prep":"Both get ten minutes to inspect the dock","limits":"Tony has only Mark 85; Hal's ring requires concentration and has finite energy; no outside help"}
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
def validate_duel_result(result):
 if not isinstance(result,dict): raise RuntimeError("A VS. eredmény nem objektum.")
 if any(k in result for k in ("winner","winning_side","verdict","reasoning")): raise RuntimeError("A VS. kimenet nem tartalmazhat győztest vagy győztesindoklást.")
 if not all(str(result.get(k) or "").strip() for k in ("why_interesting","closing_question")): raise RuntimeError("Hiányzó VS. mező.")
 beats=result.get("encounter_beats")
 if not isinstance(beats,list) or len(beats)<4: raise RuntimeError("Legalább négy jelenetütem szükséges.")
 text=" ".join([str(result["why_interesting"]),*map(str,beats),str(result["closing_question"])]).casefold()
 if re.search(r"\b(a győztes|a nyertes|egyértelműen nyer|legyőzi|legyőzte|győzelme)\b",text): raise RuntimeError("A VS. nem hirdethet győztest.")
 if "?" not in str(result["closing_question"]): raise RuntimeError("A VS. zárása kérdés legyen.")
 return result
def offline_duel(d):
 return {"why_interesting":f"{d['a']} és {d['b']} eltérő képességekkel és taktikai ösztönökkel érkezik. A környezet és a korlátozott felkészülés legalább annyit számít, mint a nyers erő.",
 "encounter_beats":[f"{d['a']} a saját ismert erősségeire és a terep gyors felmérésére támaszkodik, miközben {d['b']} megpróbálja megtörni ezt a ritmust.","A fedezékek, a látótávolság és a mozgástér mindkét fél számára lehetőséget és kockázatot teremtenek.",f"{d['b']} olyan ellenlépést választ, amely kihasználja a saját eszköztárát, de közben egy új sebezhető pontot is feltár.",f"{d['a']} alkalmazkodik; a következő pillanatban már az információ és a kockázatvállalás kerül előtérbe.","A jelenet nyitva marad: mindkét félnek van még használható eszköze, és egyik következő döntés sem következmények nélküli."],
 "closing_question":"Te kire fogadnál? Ki nyerné ezt az összecsapást?"}
def generate_duel(d):
 if quota_exhausted() or not os.getenv("GEMINI_API_KEY","").strip(): return offline_duel(d),{"provider":"offline","model":"deterministic-template","prompt_tokens":0,"output_tokens":0,"total_tokens":0,"duration_seconds":0}
 prompt=f"""A WORLD SHARDS VS. rovatának szerkesztője vagy. Írj magyarul legfeljebb 220 szavas, eredeti, kiegyensúlyozott összecsapást.
A fél: {d['a']} — {d['av']}; B fél: {d['b']} — {d['bv']}.
Helyszín: {d['arena']}; felkészülés: {d['prep']}; korlátok: {d['limits']}.
A verziókat ne keverd, ne találj ki képességeket. Mindkét félnek adj reális esélyt, legalább négy konkrét taktikai fordulattal. Ne hirdess győztest, ne adj valószínűségi ítéletet, ne zárd le a vitát. Ne másolj ismert jelenetet vagy párbeszédet. A zárókérdés hagyja az olvasóra, ki nyerne.
Csak JSON: {{"why_interesting":"2 mondat","encounter_beats":["4-6 konkrét jelenetütem"],"closing_question":"egy kérdés"}}"""
 models=list(dict.fromkeys([os.getenv("GEMINI_MODEL","gemini-3.8-flash").strip(),os.getenv("GEMINI_FALLBACK_MODEL","gemini-3.5-flash-lite").strip()])); errors=[]
 for model in models:
  if not model: continue
  started=time.monotonic()
  try:
   r=requests.post(URL.format(model=model),params={"key":os.environ["GEMINI_API_KEY"]},json={"contents":[{"parts":[{"text":prompt}]}],"generationConfig":{"responseMimeType":"application/json","temperature":0.85,"maxOutputTokens":1200}},headers=HEADERS,timeout=55)
   if r.status_code==429: mark_quota_exhausted((r.text or "")[:1000]); errors.append(model+":429"); continue
   r.raise_for_status(); data=r.json(); raw="".join(p.get("text","") for p in data["candidates"][0]["content"]["parts"] if p.get("text"))
   result=validate_duel_result(_parse(raw)); u=data.get("usageMetadata") or {}
   metrics={"provider":"gemini","model":model,"prompt_tokens":int(u.get("promptTokenCount") or 0),"output_tokens":int(u.get("candidatesTokenCount") or 0),"total_tokens":int(u.get("totalTokenCount") or 0),"duration_seconds":round(time.monotonic()-started,2)}
   LOGGER.info("AI_USAGE section=vs provider=gemini model=%s prompt_tokens=%s output_tokens=%s total_tokens=%s duration_seconds=%s",model,metrics["prompt_tokens"],metrics["output_tokens"],metrics["total_tokens"],metrics["duration_seconds"])
   return result,metrics
  except Exception as exc: errors.append(f"{model}:{type(exc).__name__}:{exc}"); LOGGER.warning("VS. modellhiba (%s): %s",model,exc)
 LOGGER.warning("VS. offline tartalék indul: %s"," | ".join(errors[-2:]))
 return offline_duel(d),{"provider":"offline","model":"deterministic-template","prompt_tokens":0,"output_tokens":0,"total_tokens":0,"duration_seconds":0}
def build_record(date,duel,generated=None,usage=None):
 if generated is None: generated,usage=generate_duel(duel)
 generated=validate_duel_result(generated)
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
