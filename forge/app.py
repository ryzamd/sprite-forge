"""Web UI + JSON API. Run: uvicorn forge.app:app --host 0.0.0.0 --port 7860"""
from __future__ import annotations

import io
import os
import secrets
import zipfile
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel

from . import pipeline
from .comfy import make_client
from .config import MOCK_COMFY, load_config
from .jobs import Job, JobQueue
from .project import Project, list_projects

STATIC = Path(__file__).parent / "static"
PASSWORD = os.environ.get("APP_PASSWORD") or secrets.token_urlsafe(12)
if not os.environ.get("APP_PASSWORD"):
    print(f"APP_PASSWORD not set; generated password: {PASSWORD}", flush=True)

security = HTTPBasic()


def auth(credentials: HTTPBasicCredentials = Depends(security)) -> None:
    if not secrets.compare_digest(credentials.password.encode(), PASSWORD.encode()):
        raise HTTPException(401, "Wrong password", headers={"WWW-Authenticate": "Basic"})


app = FastAPI(title="VanDao Sprite Forge", dependencies=[Depends(auth)])
client = make_client()


def handle(job: Job, log) -> None:
    cfg = load_config()  # re-read so YAML edits apply without a restart
    p = Project(job.char)
    if job.kind != "pack":
        client.wait_ready(timeout=7200)  # first boot may still be downloading models
    if job.kind == "turnaround":
        pipeline.run_turnaround(p, cfg, client, log, job.params.get("directions"),
                                job.params.get("candidates"))
    elif job.kind == "actions":
        pipeline.run_actions(p, cfg, client, log, job.params.get("actions"), job.params.get("directions"))
    elif job.kind == "pack":
        pipeline.pack(p, cfg, log)
    else:
        raise ValueError(f"Unknown job {job.kind}")


jobs = JobQueue(handle)


def project(char: str) -> Project:
    try:
        p = Project(char)
    except ValueError as error:
        raise HTTPException(400, str(error))
    if not p.exists():
        raise HTTPException(404, "Unknown character")
    return p


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return (STATIC / "index.html").read_text(encoding="utf-8")


@app.get("/static/{name}")
def static(name: str) -> FileResponse:
    path = (STATIC / name).resolve()
    if path.parent != STATIC.resolve() or not path.exists():
        raise HTTPException(404)
    return FileResponse(path)


@app.get("/api/info")
def info() -> dict[str, Any]:
    cfg = load_config()
    return {"mock": MOCK_COMFY, "comfy_ready": client.ready(), "directions": cfg.directions,
            "actions": {k: {"file": a.file, "select": a.select} for k, a in cfg.actions.items()},
            "cell": cfg.cell, "columns": cfg.columns, "hit_column": cfg.hit_column,
            "characters": list_projects()}


@app.post("/api/chars")
async def create(char_id: str = Form(...), file: UploadFile = File(...)) -> dict[str, Any]:
    try:
        p = pipeline.create_project(char_id, await file.read(), load_config())
    except ValueError as error:
        raise HTTPException(400, str(error))
    return {"char": p.char}


@app.get("/api/chars/{char}")
def state(char: str) -> dict[str, Any]:
    p = project(char)
    return {"char": char, "state": p.read(), "busy": jobs.busy(char)}


@app.delete("/api/chars/{char}")
def delete(char: str) -> dict[str, str]:
    p = project(char)
    if jobs.busy(char):
        raise HTTPException(409, "Character has running jobs")
    p.delete()
    return {"deleted": char}


class TurnaroundReq(BaseModel):
    directions: list[str] | None = None
    candidates: int | None = None


@app.post("/api/chars/{char}/turnaround")
def turnaround(char: str, req: TurnaroundReq) -> dict[str, str]:
    project(char)
    return {"job": jobs.submit("turnaround", char, req.model_dump()).id}


class ApproveView(BaseModel):
    candidate: int
    mirror: bool = False


@app.post("/api/chars/{char}/views/{direction}/approve")
def approve_view(char: str, direction: str, req: ApproveView) -> dict[str, Any]:
    p = project(char)
    try:
        pipeline.approve_view(p, load_config(), direction, req.candidate, req.mirror)
    except ValueError as error:
        raise HTTPException(400, str(error))
    return p.read()["views"][direction]


class ActionsReq(BaseModel):
    actions: list[str] | None = None
    directions: list[str] | None = None


@app.post("/api/chars/{char}/actions")
def actions(char: str, req: ActionsReq) -> dict[str, str]:
    p = project(char)
    cfg = load_config()
    if not p.views_approved(cfg.directions):
        raise HTTPException(400, "Approve all five turnaround views first")
    unknown = [a for a in (req.actions or []) if a not in cfg.actions]
    if unknown:
        raise HTTPException(400, f"Unknown actions: {unknown}")
    return {"job": jobs.submit("actions", char, req.model_dump()).id}


class ApproveTake(BaseModel):
    take: int


@app.post("/api/chars/{char}/clips/{action}/{direction}/approve")
def approve_take(char: str, action: str, direction: str, req: ApproveTake) -> dict[str, str]:
    p = project(char)
    try:
        pipeline.approve_take(p, action, direction, req.take)
    except (KeyError, ValueError) as error:
        raise HTTPException(400, str(error))
    return {"ok": "approved"}


@app.post("/api/chars/{char}/pack")
def pack(char: str) -> dict[str, str]:
    project(char)
    return {"job": jobs.submit("pack", char, {}).id}


@app.get("/api/chars/{char}/download")
def download(char: str) -> StreamingResponse:
    p = project(char)
    if not (p.output / "metadata.json").exists():
        raise HTTPException(404, "Pack the character first")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(p.output.iterdir()):
            z.write(f, f"{char}/{f.name}")
    buffer.seek(0)
    return StreamingResponse(buffer, media_type="application/zip",
                             headers={"Content-Disposition": f'attachment; filename="{char}_sprites.zip"'})


@app.get("/files/{char}/{path:path}")
def files(char: str, path: str) -> FileResponse:
    p = project(char)
    target = (p.root / path).resolve()
    if p.root.resolve() not in target.parents or not target.is_file():
        raise HTTPException(404)
    return FileResponse(target, headers={"Cache-Control": "no-store"})


@app.get("/api/jobs")
def job_list() -> dict[str, Any]:
    return jobs.snapshot()
