"""Web UI and API for the contract agent.

Locally, from the code/ folder:
    .venv/bin/python -m web.server        then open http://localhost:3000

Settings (environment variables; all optional locally):
    ANTHROPIC_API_KEY   the key (locally it can live in env/.env instead)
    ACCESS_CODE         if set, every request must send it; keeps strangers off your credits
    ALLOWED_ORIGINS     comma-separated sites allowed to call this API from a browser,
                        e.g. https://abdullahr.com (only needed when the page is hosted elsewhere)
    HOST, PORT          where to listen (default 127.0.0.1:3000)
"""
from __future__ import annotations

import hmac
import json
import os
import shutil
import threading
import time
import uuid
from pathlib import Path, PurePosixPath

import anthropic
import uvicorn
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from agent import pipeline
from agent.config import ENV_FILE, OUT_DIR

STATIC = Path(__file__).parent / "static"
UPLOADS = OUT_DIR / "uploads"
CACHE = OUT_DIR / "cache"  # shared across jobs: a file already read is never paid for twice
DOC_EXTS = {".pdf", ".docx", ".xlsx"}

# Limits so a public deployment can't be used to run up a large bill.
MAX_FILES = 250
MAX_UPLOAD_MB = 100
MAX_RUNNING_JOBS = 2

load_dotenv(ENV_FILE)
ACCESS_CODE = os.environ.get("ACCESS_CODE", "").strip()
ALLOWED_ORIGINS = [o.strip() for o in os.environ.get("ALLOWED_ORIGINS", "").split(",") if o.strip()]

app = FastAPI()
if ALLOWED_ORIGINS:
    app.add_middleware(CORSMiddleware, allow_origins=ALLOWED_ORIGINS,
                       allow_methods=["GET", "POST"], allow_headers=["X-Access-Code"])
JOBS: dict[str, dict] = {}


def has_key() -> bool:
    load_dotenv(ENV_FILE, override=True)  # re-read so a key pasted after startup works
    return bool(os.environ.get("ANTHROPIC_API_KEY", "").strip())


def check_access(x_access_code: str = Header(default="")) -> None:
    if ACCESS_CODE and not hmac.compare_digest(x_access_code.encode(), ACCESS_CODE.encode()):
        raise HTTPException(401, "Wrong or missing access code.")


def flat_name(rel: str, strip_root: bool) -> str | None:
    """'uploads/Acme/OF.pdf' -> 'Acme__OF.pdf'. Rejects anything that isn't a plain document."""
    parts = [p for p in PurePosixPath(rel.replace("\\", "/")).parts if p not in ("", ".", "..", "/")]
    if strip_root and len(parts) > 1:
        parts = parts[1:]
    if not parts or any(p.startswith(".") or p == "__MACOSX" for p in parts):
        return None
    if PurePosixPath(parts[-1]).suffix.lower() not in DOC_EXTS:
        return None
    return "__".join(parts)[:240]


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/status")
def status():
    return {"api_key": has_key(), "access_code_required": bool(ACCESS_CODE)}


@app.post("/api/jobs", dependencies=[Depends(check_access)])
async def create_job(files: list[UploadFile] = File(...), paths: str = Form(...),
                     workers: int = Form(pipeline.DEFAULT_WORKERS)):
    if not has_key():
        raise HTTPException(400, f"No API key. Paste it into {ENV_FILE} and try again.")
    if sum(j["status"] == "running" for j in JOBS.values()) >= MAX_RUNNING_JOBS:
        raise HTTPException(429, "Busy with other uploads. Try again in a minute.")
    rel_paths = json.loads(paths)
    if len(rel_paths) != len(files):
        raise HTTPException(400, "paths and files don't match")
    if len(files) > MAX_FILES:
        raise HTTPException(413, f"Too many files ({len(files)}). The limit is {MAX_FILES}.")
    roots = {p.replace("\\", "/").split("/")[0] for p in rel_paths}
    strip_root = len(roots) == 1 and all("/" in p for p in rel_paths)  # a single chosen folder

    job_id = uuid.uuid4().hex[:16]
    job_dir = UPLOADS / job_id
    job_dir.mkdir(parents=True)
    saved, total_bytes = 0, 0
    for f, rel in zip(files, rel_paths):
        name = flat_name(rel, strip_root)
        if not name:
            continue
        data = await f.read()
        total_bytes += len(data)
        if total_bytes > MAX_UPLOAD_MB * 1024 * 1024:
            shutil.rmtree(job_dir, ignore_errors=True)
            raise HTTPException(413, f"Upload is over {MAX_UPLOAD_MB} MB.")
        (job_dir / name).write_bytes(data)
        saved += 1
    if not saved:
        shutil.rmtree(job_dir, ignore_errors=True)
        raise HTTPException(400, "No PDF, Word or Excel files found in that upload.")

    job = {"id": job_id, "status": "running", "phase": "parsing", "total": saved, "done": 0,
           "events": [], "result": None, "error": None, "started": time.time(), "finished": None}
    JOBS[job_id] = job
    threading.Thread(target=run_job, args=(job, job_dir, max(1, min(workers, 16))), daemon=True).start()
    return {"job_id": job_id, "files": saved}


def run_job(job: dict, job_dir: Path, workers: int) -> None:
    def on_event(kind: str, data: dict) -> None:
        if kind == "phase":
            job["phase"] = data["phase"]
            job["workers"] = data.get("workers", job.get("workers"))
        elif kind == "parsed":
            job["total"] = data["total"]
        elif kind == "file":
            job["done"] += 1
            job["events"].append(data)

    try:
        job["result"] = pipeline.run(job_dir, CACHE, workers=workers, on_event=on_event)
        job["status"] = "done"
    except anthropic.AuthenticationError:
        job.update(status="error", error="The API key was rejected by Anthropic.")
    except Exception as e:  # surface anything else on the page instead of hanging
        job.update(status="error", error=f"{type(e).__name__}: {e}")
    finally:
        job["finished"] = time.time()
        shutil.rmtree(job_dir, ignore_errors=True)  # uploaded files aren't kept after the run


@app.get("/api/jobs/{job_id}", dependencies=[Depends(check_access)])
def get_job(job_id: str, since: int = 0):
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "Unknown job")
    end = job["finished"] or time.time()
    return {**{k: job.get(k) for k in ("id", "status", "phase", "total", "done", "error", "workers")},
            "elapsed": round(end - job["started"], 1),
            "events": job["events"][since:],
            "result": job["result"] if job["status"] == "done" else None}


if __name__ == "__main__":
    uvicorn.run(app, host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", 3000)))
