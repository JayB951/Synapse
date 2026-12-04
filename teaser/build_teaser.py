#!/usr/bin/env python3
"""Build a vertical WORLD SHARDS teaser from a verified edition archive."""
import argparse, json, shutil, subprocess, tempfile
from pathlib import Path
from urllib.request import Request, urlopen
from PIL import Image, ImageDraw, ImageFont, ImageOps

EXPECTED = {"research_frontier":5,"art_of_the_day":1,"the_thinker":1,"battlefield":1,"fundamentals":1,"what_if":1,"world_explorer":3,"unsolved":1,"music_of_the_day":1,"monster_hunt":1,"vs":1,"captain_bridge":1,"closing":2}
W,H,FPS,DURATION = 720,1280,30,5

def font(size,bold=False):
    p="/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    return ImageFont.truetype(p,size) if Path(p).exists() else ImageFont.load_default()

def clean(v):
    if isinstance(v,list): v=" ".join(str(x) for x in v if x)
    return " ".join(v.replace("\n"," ").split()).strip() if isinstance(v,str) else ""

def field(item,*keys):
    for k in keys:
        v=clean(item.get(k))
        if v: return v
    meta=item.get("metadata") or {}
    for k in keys:
        v=clean(meta.get(k))
        if v: return v
    return ""

def validate(a,date):
    if a.get("archive_type")!="world_shards_edition": raise ValueError("Not a WORLD SHARDS archive")
    edition=a.get("edition") or {}
    if edition.get("edition_date")!=date: raise ValueError("Edition date mismatch")
    items=a.get("items") or []
    counts={}
    for x in items: counts[x.get("section_code")]=counts.get(x.get("section_code"),0)+1
    bad={k:(v,counts.get(k,0)) for k,v in EXPECTED.items() if counts.get(k,0)!=v}
    notes={x.get("editor_note") for x in items}
    if len(items)!=20 or bad or not {"MAGYAR AGORA","WORLD AGORA"}.issubset(notes):
        raise ValueError(f"Edition gate failed: {len(items)}/20; counts={bad}; Agora={notes}")
    return edition,items

def fetch_image(item,sources,tmp):
    source=sources.get(str(item.get("content_item_id")),{})
    meta=item.get("metadata") or {}
    for url in (item.get("image_url"),meta.get("image_url"),source.get("image_url")):
        if not isinstance(url,str) or not url.startswith("https://"): continue
        try:
            req=Request(url,headers={"User-Agent":"WorldShardsTeaser/1.0"})
            with urlopen(req,timeout=12) as r: data=r.read(8*1024*1024)
            p=Path(tmp)/"source-image"
            p.write_bytes(data)
            with Image.open(p) as im: return ImageOps.fit(im.convert("RGB"),(W,H))
        except Exception: pass
    return Image.new("RGB",(W,H),(13,23,42))

def lines(draw,text,fnt,width,limit):
    words=text.split(); result=[]; current=""
    for word in words:
        trial=(current+" "+word).strip()
        if draw.textbbox((0,0),trial,font=fnt)[2]<=width: current=trial
        else:
            if current: result.append(current)
            current=word
        if len(result)>=limit: break
    if current and len(result)<limit: result.append(current)
    if len(result)==limit and len(" ".join(result))<len(text): result[-1]=result[-1][:max(8,len(result[-1])-2)]+"…"
    return result

def render(item,kicker,date,n,tmp,sources):
    im=fetch_image(item,sources,tmp).convert("RGBA")
    im=Image.alpha_composite(im,Image.new("RGBA",(W,H),(3,9,20,155))).convert("RGB")
    d=ImageDraw.Draw(im)
    d.rectangle((0,0,W,16),fill=(214,164,75))
    d.text((52,70),"WORLD SHARDS",font=font(34,True),fill=(245,220,166))
    d.text((52,124),date,font=font(23),fill=(220,226,235))
    d.line((52,180,W-52,180),fill=(214,164,75),width=3)
    d.text((52,235),kicker,font=font(24,True),fill=(245,190,90))
    title=field(item,"display_title","title","headline","name") or kicker
    y=330
    for line in lines(d,title,font(42,True),W-104,4):
        d.text((52,y),line,font=font(42,True),fill="white",stroke_width=1,stroke_fill="black"); y+=58
    summary=field(item,"display_summary","summary","excerpt","description","body")[:330]
    if summary:
        y+=34
        for line in lines(d,summary,font(24),W-104,6):
            d.text((54,y),line,font=font(24),fill=(235,239,245)); y+=38
    d.text((52,H-115),"A teljes kiadás: WORLD SHARDS",font=font(22,True),fill=(245,220,166))
    p=Path(tmp)/f"scene-{n:02}.jpg"; im.save(p,quality=90); return p

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--archive",required=True); ap.add_argument("--date",required=True)
    ap.add_argument("--output",required=True); ap.add_argument("--thumbnail",required=True)
    a=ap.parse_args()
    archive=json.loads(Path(a.archive).read_text(encoding="utf-8"))
    edition,items=validate(archive,a.date)
    sections={}
    for x in items: sections.setdefault(x.get("section_code"),[]).append(x)
    hu=next(x for x in items if x.get("editor_note")=="MAGYAR AGORA")
    world=next(x for x in items if x.get("editor_note")=="WORLD AGORA")
    picks=[(hu,"AGORA · MAGYAR"),(world,"AGORA · VILÁG"),(sections["research_frontier"][0],"RESEARCH FRONTIER"),(sections["battlefield"][0],"BATTLEFIELD"),(sections["world_explorer"][0],"WORLD EXPLORER"),(sections["monster_hunt"][0],"MONSTER HUNT"),(sections["music_of_the_day"][0],"MUSIC OF THE DAY")]
    with tempfile.TemporaryDirectory(prefix="ws-teaser-") as tmp:
        scenes=[render(item,label,a.date,n,tmp,archive.get("source_by_id") or {}) for n,(item,label) in enumerate(picks,1)]
        out=Path(a.output); out.parent.mkdir(parents=True,exist_ok=True)
        thumb=Path(a.thumbnail); thumb.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(scenes[0],thumb)
        clips=[]
        for n,scene in enumerate(scenes,1):
            clip=Path(tmp)/f"clip-{n:02}.mp4"
            subprocess.run(["ffmpeg","-y","-loop","1","-framerate",str(FPS),"-i",str(scene),"-t",str(DURATION),"-vf",f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,format=yuv420p","-r",str(FPS),"-c:v","libx264","-preset","ultrafast","-crf","22",str(clip)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            clips.append(clip)
        concat=Path(tmp)/"concat.txt"
        concat.write_text("".join(f"file '{p}'\\n" for p in clips),encoding="utf-8")
        subprocess.run(["ffmpeg","-y","-f","concat","-safe","0","-i",str(concat),"-c","copy","-movflags","+faststart",str(out)],check=True)
    print(f"Teaser ready: {out} ({len(picks)*DURATION}s)")

if __name__=="__main__": main()
