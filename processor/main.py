"""Local video processing service. Only import videos you have rights to reuse."""
import json, os, secrets, subprocess, threading, uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse
from fastapi import FastAPI, HTTPException, Request as FastAPIRequest
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

BASE=Path(os.environ.get("CLIP_DATA_DIR", "./clip_data")).resolve()
BASE.mkdir(parents=True,exist_ok=True)
JOBS={}
LOCK=threading.Lock()
# Run only one expensive transcription/render pipeline at a time.
EXECUTOR=ThreadPoolExecutor(max_workers=1,thread_name_prefix="clip-processor")
MAX_QUEUED_JOBS=3
app=FastAPI(title="AI Viral Clip Studio processing API")
# Set ALLOWED_ORIGIN to your deployed Worker URL in production.
origins=[s.strip() for s in os.getenv("ALLOWED_ORIGIN","http://localhost:8787,http://localhost:5173").split(",") if s.strip()]
app.add_middleware(CORSMiddleware,allow_origins=origins,allow_credentials=False,allow_methods=["GET","POST"],allow_headers=["Content-Type","X-API-Key"])

API_KEY=os.getenv("PROCESSOR_API_KEY","").strip()

@app.middleware("http")
async def protect_api(request:FastAPIRequest,call_next):
    if request.method == "OPTIONS":
        return await call_next(request)
    if request.url.path.startswith("/api/") and request.url.path != "/api/health":
        if API_KEY and not secrets.compare_digest(request.headers.get("X-API-Key",""),API_KEY):
            return JSONResponse(status_code=401,content={"detail":"Invalid processor API key"})
        if not API_KEY and request.client and request.client.host not in ("127.0.0.1","::1"):
            return JSONResponse(status_code=403,content={"detail":"Set PROCESSOR_API_KEY before remote access"})
    return await call_next(request)

class Request(BaseModel):
    url:str=Field(min_length=10,max_length=2048)
    duration:int=Field(default=30)
    count:int=Field(default=5,ge=1,le=12)
    captions:bool=True
    rights_confirmed:bool=False

def run(*args):
    proc=subprocess.run(args,capture_output=True,text=True,timeout=3600)
    if proc.returncode:
        raise RuntimeError((proc.stderr or proc.stdout)[-900:])
    return proc.stdout

def authorized(url):
    p=urlparse(url)
    return p.scheme=="https" and p.hostname in {"youtube.com","www.youtube.com","m.youtube.com","youtu.be"}

def progress(jid,**changes):
    with LOCK:
        JOBS[jid].update(changes)

def seconds_to_srt(t):
    millis=round(max(0,t)*1000)
    h,millis=divmod(millis,3600000)
    m,millis=divmod(millis,60000)
    s,ms=divmod(millis,1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"

def write_srt(segments,path,offset,length):
    lines=[]
    for seg in segments:
        start=max(0,float(seg["start"])-offset)
        end=min(length,float(seg["end"])-offset)
        if end<=0 or start>=length or end<=start:continue
        txt=str(seg["text"]).replace("\n"," ").strip()
        if txt:lines.append(f"{len(lines)+1}\n{seconds_to_srt(start)} --> {seconds_to_srt(end)}\n{txt}\n")
    path.write_text("\n".join(lines),encoding="utf-8")

def pick_clips(segments,total,length,count):
    """Transcript-guided heuristic ranking, not a guarantee of virality."""
    length=min(length,total)
    candidates=[]
    keywords={"wow","crazy","unbelievable","secret","never","first","amazing","insane","shocking","reveal","breaking","incredible","hidden","gta","look","wait","no way","क्या","देखो","कमाल","पहली","खुलासा"}
    step=max(8,length//3)
    t=0
    last_start=max(0,total-length)
    while t<=last_start:
        local=[x for x in segments if x["end"]>t and x["start"]<t+length]
        words=" ".join(x["text"] for x in local).lower()
        tokens=words.split()
        intensity=sum(1 for k in keywords if k in words)
        density=min(len(tokens)/max(length,1)/2.5,1)
        punctuation=sum(words.count(x) for x in ("!","?"))
        score=round(28+min(intensity*9,34)+density*24+min(punctuation*3,12))
        candidates.append((min(99,score),round(t,2)))
        t+=step
    if not candidates or candidates[-1][1] != round(last_start,2):
        t=last_start
        local=[x for x in segments if x["end"]>t and x["start"]<t+length]
        words=" ".join(x["text"] for x in local).lower()
        density=min(len(words.split())/max(length,1)/2.5,1)
        intensity=sum(1 for k in keywords if k in words)
        punctuation=sum(words.count(x) for x in ("!","?"))
        candidates.append((min(99,round(28+min(intensity*9,34)+density*24+min(punctuation*3,12))),round(t,2)))
    if not candidates:candidates=[(40,0.0)]
    chosen=[]
    for score,start in sorted(candidates,key=lambda x:x[0],reverse=True):
        if all(abs(start-other["start"])>=length*.8 for other in chosen):
            chosen.append({"start":start,"duration":round(length,2),"score":score})
        if len(chosen)>=count:break
    return chosen

def process(jid,req):
    jobdir=BASE/jid
    try:
        progress(jid,status="downloading",message="Downloading authorized source")
        # yt-dlp may need user-provided cookies for videos which prohibit automatic downloading.
        run("yt-dlp","--no-playlist","--max-filesize","1500M","-f","bv*[height<=1080]+ba/b[height<=1080]/b","--merge-output-format","mp4","-o",str(jobdir/"source.%(ext)s"),req.url)
        sources=[p for p in jobdir.glob("source.*") if p.suffix.lower() in {".mp4",".mkv",".webm",".mov"}]
        if not sources:raise RuntimeError("No source video returned")
        source=sources[0]
        probe=json.loads(run("ffprobe","-v","error","-show_entries","format=duration","-of","json",str(source)))
        total=float(probe["format"]["duration"])
        if total<3:raise RuntimeError("Video too short")
        if total>7200:raise RuntimeError("Maximum video length: 2 hours")
        progress(jid,status="transcribing",message="Transcribing video (first run downloads model)",source_duration=round(total))
        from faster_whisper import WhisperModel
        model=WhisperModel(os.getenv("WHISPER_MODEL","base"),device=os.getenv("WHISPER_DEVICE","cpu"),compute_type="int8")
        stream,info=model.transcribe(str(source),vad_filter=True,beam_size=3)
        segs=[{"start":s.start,"end":s.end,"text":s.text.strip()} for s in stream]
        (jobdir/"transcript.json").write_text(json.dumps(segs,ensure_ascii=False),encoding="utf-8")
        progress(jid,status="ranking",message="Ranking potential highlights",language=info.language)
        picks=pick_clips(segs,total,req.duration,req.count)
        results=[]
        for i,pick in enumerate(picks,1):
            progress(jid,status="rendering",message=f"Rendering clip {i}/{len(picks)}")
            clip=jobdir/f"clip-{i}.mp4"
            duration=min(pick["duration"],total-pick["start"])
            # Center crop keeps consistent 9:16 frame. Tracking subject is future work.
            vf="scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1"
            if req.captions and segs:
                srt=jobdir/f"clip-{i}.srt"
                write_srt(segs,srt,pick["start"],duration)
                # srt filepath relative to cwd avoids FFmpeg escaping of platform-specific absolute paths.
                vf+=f",subtitles=clip-{i}.srt:force_style='FontSize=18,Outline=2,Alignment=2,MarginV=140'"
            command=["ffmpeg","-y","-ss",str(pick["start"]),"-i",source.name,"-t",str(duration),"-vf",vf,"-c:v","libx264","-preset","veryfast","-crf","24","-pix_fmt","yuv420p","-c:a","aac","-b:a","128k","-movflags","+faststart",clip.name]
            rendered=subprocess.run(command,cwd=jobdir,capture_output=True,text=True,timeout=3600)
            if rendered.returncode:
                raise RuntimeError("FFmpeg rendering failed: "+(rendered.stderr or rendered.stdout)[-1000:])
            results.append({"id":i,"start":pick["start"],"duration":round(duration),"score":pick["score"],"url":f"/api/jobs/{jid}/clips/{i}"})
            progress(jid,clips=list(results))
        progress(jid,status="done",message="Clips ready for download",clips=results)
    except Exception as e:
        progress(jid,status="error",message=str(e)[:500])
    finally:
        # Remove original source after processing to conserve disk.
        for item in jobdir.glob("source.*"):
            try:item.unlink()
            except OSError:pass

@app.get("/api/health")
def health():
    return {"ok":True,"service":"local-processor","protected":bool(API_KEY)}

@app.post("/api/jobs")
def start(req:Request):
    if not req.rights_confirmed:
        raise HTTPException(400,"Confirm you own or have permission to reuse the source")
    if not authorized(req.url):
        raise HTTPException(400,"Provide a valid HTTPS YouTube URL")
    if req.duration not in (30,60):
        raise HTTPException(400,"Choose 30 or 60 seconds")
    with LOCK:
        active=sum(job["status"] not in ("done","error") for job in JOBS.values())
        if active>=MAX_QUEUED_JOBS:
            raise HTTPException(429,"Processor busy: maximum 3 queued/running jobs. Retry after one finishes.")
        jid=str(uuid.uuid4())
        (BASE/jid).mkdir()
        JOBS[jid]={"id":jid,"status":"queued","message":"Queued for processing","clips":[]}
    EXECUTOR.submit(process,jid,req)
    return {"id":jid}

@app.get("/api/jobs/{jid}")
def status(jid:str):
    with LOCK:
        job=JOBS.get(jid)
        if job is None:raise HTTPException(404,"Job not found or server restarted")
        return dict(job)

@app.get("/api/jobs/{jid}/clips/{clip_id}")
def download(jid:str,clip_id:int):
    with LOCK:
        if jid not in JOBS:raise HTTPException(404,"Job not found")
    file=BASE/jid/f"clip-{clip_id}.mp4"
    if not file.is_file():raise HTTPException(404,"Clip not ready")
    return FileResponse(file,media_type="video/mp4",filename=f"viral-clip-{clip_id}.mp4")
