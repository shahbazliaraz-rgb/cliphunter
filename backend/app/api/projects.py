from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from ..db import get_db
from ..detection.chatlog import parse_chat_bytes, save_normalized
from ..detection.scoring import DEFAULT_WEIGHTS, ScoringParams
from ..events import publish
from ..importer import check_public, clean_url, default_title
from ..models import Job, Project
from ..pipeline import delete_project_files, load_transcript, score_project
from ..storage import cache_dir, project_dir
from ..worker.queue import cancel, enqueue
from .serializers import highlight_out, job_out, project_out

router = APIRouter(prefix="/api/projects", tags=["projects"])


def get_project(s: Session, pid: str) -> Project:
    p = s.scalars(select(Project).where(Project.id == pid).options(selectinload(Project.highlights), selectinload(Project.clips))).first()
    if not p:
        raise HTTPException(404, "project not found")
    return p


@router.get("")
def list_projects(q: str | None = None, status: str | None = None, favorite: bool | None = None, tag: str | None = None,
                  sort: str = "recent", s: Session = Depends(get_db)) -> list[dict]:
    stmt = select(Project).options(selectinload(Project.highlights), selectinload(Project.clips))
    if q:
        stmt = stmt.where(or_(Project.title.ilike(f"%{q}%"), Project.source_url.ilike(f"%{q}%")))
    if status:
        stmt = stmt.where(Project.status == status)
    if favorite is not None:
        stmt = stmt.where(Project.favorite.is_(favorite))
    if tag:
        stmt = stmt.where(Project.tags.any(tag))
    order = {"recent": Project.created_at.desc(), "title": Project.title.asc(), "duration": Project.duration.desc()}.get(sort, Project.created_at.desc())
    return [project_out(p) for p in s.scalars(stmt.order_by(order))]


class UrlImport(BaseModel):
    url: str
    title: str | None = None
    language: str | None = None
    rights_confirmed: bool = False


@router.post("/url")
def import_url(body: UrlImport, s: Session = Depends(get_db)) -> dict:
    if not body.rights_confirmed:
        raise HTTPException(400, "Confirm that you own this content or have permission to use it.")
    try:
        url = clean_url(body.url)
        check_public(url)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    p = Project(title=body.title or default_title(url), source_type="url", source_url=url,
                status="importing", language=body.language or None, rights_confirmed=True, weights={})
    s.add(p)
    s.commit()
    job = enqueue("process", project_id=p.id)
    publish("project.created", project_id=p.id)
    return {"project": project_out(get_project(s, p.id)), "job_id": job.id}


class DemoImport(BaseModel):
    title: str | None = None


@router.post("/demo")
def create_demo(body: DemoImport | None = None, s: Session = Depends(get_db)) -> dict:
    p = Project(title=(body.title if body and body.title else "Demo stream — boss fight & chat chaos"), source_type="demo",
                status="importing", language="en", rights_confirmed=True, weights={}, tags=["demo"])
    s.add(p)
    s.commit()
    job = enqueue("process", project_id=p.id)
    publish("project.created", project_id=p.id)
    return {"project": project_out(get_project(s, p.id)), "job_id": job.id}


@router.get("/{pid}")
def read_project(pid: str, s: Session = Depends(get_db)) -> dict:
    p = get_project(s, pid)
    out = project_out(p, full=True)
    out["jobs"] = [job_out(j) for j in s.scalars(select(Job).where(Job.project_id == pid).order_by(Job.created_at.desc()).limit(20))]
    return out


class ProjectPatch(BaseModel):
    title: str | None = None
    favorite: bool | None = None
    tags: list[str] | None = None
    language: str | None = None


@router.patch("/{pid}")
def update_project(pid: str, body: ProjectPatch, s: Session = Depends(get_db)) -> dict:
    p = get_project(s, pid)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(p, k, v)
    s.commit()
    publish("project.updated", project_id=pid)
    return project_out(p)


@router.delete("/{pid}")
def delete_project(pid: str, s: Session = Depends(get_db)) -> dict:
    p = get_project(s, pid)
    for j in s.scalars(select(Job).where(Job.project_id == pid, Job.status.in_(["queued", "running"]))):
        cancel(j.id)
        j.status = "canceled"
    delete_project_files(p)
    s.delete(p)
    s.commit()
    publish("project.deleted", project_id=pid)
    return {"ok": True}


class ProcessBody(BaseModel):
    force: bool = False
    language: str | None = None


@router.post("/{pid}/process")
def reprocess(pid: str, body: ProcessBody | None = None, s: Session = Depends(get_db)) -> dict:
    p = get_project(s, pid)
    active = s.scalars(select(Job).where(Job.project_id == pid, Job.kind == "process", Job.status.in_(["queued", "running"]))).first()
    if active:
        raise HTTPException(409, "already processing")
    if body and body.language is not None and body.language != p.language:
        p.language = body.language or None
        (project_dir(pid) / "transcript.json").unlink(missing_ok=True)  # language changed → re-transcribe
    p.status, p.error, p.progress = "processing", None, 0.0
    s.commit()
    job = enqueue("process", project_id=pid, payload={"force": bool(body and body.force)})
    return {"job_id": job.id}


@router.post("/{pid}/cancel")
def cancel_processing(pid: str, s: Session = Depends(get_db)) -> dict:
    p = get_project(s, pid)
    for j in s.scalars(select(Job).where(Job.project_id == pid, Job.kind == "process", Job.status.in_(["queued", "running"]))):
        cancel(j.id)
        j.status = "canceled"
    p.status, p.error = "failed", "canceled by user"
    s.commit()
    publish("project.updated", project_id=pid, status="failed")
    return {"ok": True}


@router.post("/{pid}/chat")
async def upload_chat(pid: str, file: UploadFile = File(...), s: Session = Depends(get_db)) -> dict:
    p = get_project(s, pid)
    data = await file.read()
    msgs = parse_chat_bytes(data, file.filename or "")
    if not msgs:
        raise HTTPException(400, "Could not parse any chat messages. Supported: TwitchDownloader JSON, chat-downloader JSON, "
                                 "yt-dlp live_chat.json, CSV or timestamped text logs.")
    save_normalized(msgs, project_dir(pid) / "chat.jsonl")
    p.has_chat, p.chat_messages = True, len(msgs)
    s.commit()
    rerun = p.status == "ready"
    job_id = None
    if rerun:
        p.status = "processing"
        s.commit()
        job_id = enqueue("process", project_id=pid).id
    return {"messages": len(msgs), "first": msgs[0]["t"], "last": msgs[-1]["t"], "job_id": job_id}


@router.get("/{pid}/timeline")
def timeline(pid: str, s: Session = Depends(get_db)) -> dict:
    p = get_project(s, pid)
    path = project_dir(pid) / "timeline.json"
    data: dict[str, Any] = json.loads(path.read_text()) if path.exists() else {"duration": p.duration, "hype": [], "signals": {}}
    if p.fingerprint:
        wf = cache_dir(p.fingerprint) / "waveform.json"
        data["waveform"] = json.loads(wf.read_text()) if wf.exists() else []
        data["waveform_rate"] = 10
    return data


@router.get("/{pid}/transcript")
def transcript(pid: str, s: Session = Depends(get_db)) -> dict:
    p = get_project(s, pid)
    segments, lang = load_transcript(pid)
    return {"language": lang or p.language, "segments": [sg.to_dict() for sg in segments],
            "meta": (p.detection or {}).get("transcript", {}), "error": (p.detection or {}).get("transcript_error")}


class Rescore(BaseModel):
    weights: dict[str, float] | None = None
    min_len: float | None = Field(None, ge=3, le=600)
    max_len: float | None = Field(None, ge=5, le=900)
    max_highlights: int | None = Field(None, ge=1, le=200)
    min_score: float | None = Field(None, ge=0, le=1)
    pre_roll: float | None = Field(None, ge=0, le=30)
    chat_delay: float | None = Field(None, ge=0, le=30)


@router.post("/{pid}/rescore")
def rescore(pid: str, body: Rescore, s: Session = Depends(get_db)) -> dict:
    p = get_project(s, pid)
    if p.status not in ("ready",):
        raise HTTPException(409, "project is not ready yet")
    w = dict(p.weights or {})
    upd = body.model_dump(exclude_none=True)
    chat_delay_changed = "chat_delay" in upd and upd["chat_delay"] != w.get("chat_delay")
    if "weights" in upd:
        w["weights"] = {**w.get("weights", {}), **upd.pop("weights")}
    w.update(upd)
    p.weights = w
    s.commit()
    if chat_delay_changed:  # chat signal must be recomputed — quick, but it needs the worker
        p.status = "processing"
        s.commit()
        return {"job_id": enqueue("process", project_id=pid).id, "highlights": None}
    score_project(s, p)
    s.commit()
    s.refresh(p)
    publish("project.rescored", project_id=pid)
    return {"highlights": [highlight_out(h) for h in sorted(p.highlights, key=lambda h: h.rank)],
            "params": ScoringParams.from_dict(p.weights).to_dict()}


@router.get("/{pid}/params")
def params(pid: str, s: Session = Depends(get_db)) -> dict:
    p = get_project(s, pid)
    return {"params": ScoringParams.from_dict(p.weights).to_dict(), "chat_delay": (p.weights or {}).get("chat_delay", 5.0),
            "defaults": {"weights": DEFAULT_WEIGHTS, **{k: v for k, v in ScoringParams().to_dict().items() if k != "weights"}}}


@router.get("/{pid}/stats")
def project_stats(pid: str, s: Session = Depends(get_db)) -> dict:
    p = get_project(s, pid)
    cats: dict[str, int] = {}
    for h in p.highlights:
        cats[h.category] = cats.get(h.category, 0) + 1
    hours = max(p.duration / 3600, 1e-6)
    return {"categories": cats, "density_per_hour": len(p.highlights) / hours,
            "avg_score": (sum(h.score for h in p.highlights) / len(p.highlights)) if p.highlights else 0}


_ = func  # keep import for typed queries
