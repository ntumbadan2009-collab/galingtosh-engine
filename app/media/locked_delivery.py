"""Targeted technical checks on the final MP4; not a semantic speech review."""
from __future__ import annotations

import asyncio
import math
import re
import statistics
from array import array
from pathlib import Path
from app.media.ffmpeg import require_binary, FFmpegError

RATE=4000
SLICE=200
STEP=SLICE/RATE

async def pcm(path: Path, duration: float) -> array:
    p=await asyncio.create_subprocess_exec(require_binary("ffmpeg"),"-hide_banner","-loglevel","error",
        "-threads","1","-i",str(path),"-map","0:a:0","-ac","1","-ar",str(RATE),
        "-t",str(duration+.2),"-c:a","pcm_s16le","-f","s16le","-",
        stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE)
    try:
        data,_=await asyncio.wait_for(p.communicate(), timeout=45)
    except (asyncio.TimeoutError,asyncio.CancelledError):
        if p.returncode is None:p.kill()
        await p.communicate()
        raise
    if p.returncode or not data:raise FFmpegError("Final PCM unavailable.")
    result=array("h")
    result.frombytes(data)
    return result

def envelope(samples: array) -> list[float]:
    return [math.sqrt(sum(v*v for v in samples[i:i+SLICE])/SLICE) for i in range(0,len(samples)-SLICE+1,SLICE)]

def _corr(a: list[float], b:list[float]) -> float:
    x,y=statistics.mean(a),statistics.mean(b)
    dc=sum((i-x)*(j-y) for i,j in zip(a,b))
    norm=math.sqrt(sum((i-x)**2 for i in a)*sum((j-y)**2 for j in b))
    return dc/norm if norm else 0.0

def offset_hint(ref:list[float], mix:list[float], start:int) -> tuple[float,float] | None:
    ref=ref[:120]
    if len(ref)<16 or max(ref,default=0)<60:return None
    values=[]
    for delta in range(-10,11):
        at=start+delta
        if at<0 or at+len(ref)>len(mix):continue
        values.append((_corr(ref,mix[at:at+len(ref)]),delta))
    if not values:return None
    peak,delta=max(values)
    zero=next((c for c,d in values if d==0),0.0)
    if peak<.55:return None
    if zero>=peak-.07:delta=0
    return round(delta*STEP,3),round(peak,3)

def parse_cues(text: str) -> list[tuple[float,float]]:
    def seconds(code:str)->float:
        h,m,s,ms=map(int,re.split("[:,]",code))
        return 3600*h+60*m+s+ms/1000
    pattern=r"(\d{2}:\d{2}:\d{2},\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2},\d{3})"
    return [(seconds(a),seconds(b)) for a,b in re.findall(pattern,text)]

def cut_issues(scenes:list, actual_lengths:list[float], fps:float) -> list[str]:
    expected=[float(s["outSec"])-float(s["inSec"]) for scene in scenes for s in sorted(scene.get("shots") or [],key=lambda s:s.get("order",0))]
    if len(expected)!=len(actual_lengths):return ["final_cut_count"]
    issues=[];a=b=0.0
    tolerance=max(.10,2.5/max(1,fps))
    for e,x in zip(expected,actual_lengths):
        a+=e;b+=x
        if not math.isfinite(x) or abs(a-b)>tolerance:
            issues.append("final_cut_placement");break
    return issues

async def check_locked_delivery(output:Path,scenes:list,media:dict,actual_lengths:list[float],fps:float,subtitles:Path|None,audio_review:dict) -> dict:
    total=sum(float(s["durationSec"]) for s in scenes)
    issues=cut_issues(scenes,actual_lengths,fps)
    cues=parse_cues(subtitles.read_text(encoding="utf-8")) if subtitles and subtitles.exists() else []
    if subtitles and not cues:issues.append("captions_absent")
    if any(a<0 or b<=a or b>total+.10 for a,b in cues):issues.append("captions_outside_film")
    if audio_review.get("status")!="measured":issues.append("mix_measurement_missing")
    audio_flags=set(audio_review.get("review_flags") or [])
    if "high_true_peak" in audio_flags:issues.append("mix_high_peak")
    mixed=envelope(await pcm(output,total))
    start=0.0;checks=[];warnings=[]
    for scene in scenes:
        length=float(scene["durationSec"])
        ref=media.get("__scene_narration_"+str(scene["id"]))
        if not ref:issues.append("voice_reference_missing");start+=length;continue
        reference=envelope(await pcm(Path(ref),length))
        first=round(start/STEP);last=round((start+length)/STEP)
        relevant=mixed[first:last]
        if not relevant or max(relevant,default=0)<50:issues.append("voice_window_silent")
        if max(reference,default=0)<60:issues.append("voice_reference_silent")
        offset=offset_hint(reference,mixed,first)
        if offset is None:warnings.append("voice_alignment_uncertain")
        elif abs(offset[0])>.30:issues.append("voice_shift_detected")
        if cues:
            local=[(a,b) for a,b in cues if start-.07<=a<start+length-.05]
            if local and offset is not None:
                first_voiced=next((j*STEP for j,x in enumerate(reference) if x>max(reference)*.13),0)
                if local[0][0]<start+offset[0]+first_voiced-.55:issues.append("captions_lead_voice")
        checks.append({"scene_id":scene["id"],"seconds":length,"voice_offset_seconds":offset[0] if offset else None})
        start+=length
    return {"version":1,"passed":not issues,"issues":sorted(set(issues)),"warnings":sorted(set(warnings)),
        "scenes":checks,"caption_cues":len(cues),"continuous_motion_review":False,"word_alignment":False}
