from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..events import publish
from ..export.render import merge_preset
from ..models import Clip, Export, ExportBatch, Highlight, Project
from ..worker.queue import cancel, enqueue
from .clips import clip_from_highlight
from .serializers import batch_out, export_out

router = APIRouter(prefix="/api", tags=["exports"])


def _start_export(s: Session, clip: Clip, preset: dict, batch_id: str | None = None) -> Export:
    ex = Export(project_id=clip.project_id, clip_id=clip.id, batch_id=batch_id, preset=merge_preset(preset), status="queued")
    s.add(ex)
    s.flush()
    clip.studio = {k: v for k, v in ex.preset.items() if not k.startswith("_")}
    s.commit()
    job = enqueue("export", project_id=clip.project_id, clip_id=clip.id, payload={"export_id": ex.id})
    ex.job_id = job.id
    s.commit()
    publish("export.progress", export_id=ex.id, clip_id=clip.id, project_id=clip.project_id, status="queued", progress=0)
    return ex


class ExportBody(BaseModel):
    clip_id: str
    preset: dict = Field(default_factory=dict)


@router.post("/exports")
def create_export(body: ExportBody, s: Session = Depends(get_db)) -> dict:
    clip = s.get(Clip, body.clip_id)
    if not clip:
        raise HTTPException(404, "clip not found")
    return export_out(_start_export(s, clip, body.preset), clip)


class BatchBody(BaseModel):
    project_id: str
    top_n: int = Field(5, ge=1, le=100)
    source: str = Field("highlights", pattern="^(highlights|clips|favorites)$")
    preset: dict = Field(default_factory=dict)
    min_score: float = 0


@router.post("/exports/batch")
def create_batch(body: BatchBody, s: Session = Depends(get_db)) -> dict:
    p = s.get(Project, body.project_id)
    if not p:
        raise HTTPException(404)
    if body.source == "highlights":
        hs = s.scalars(select(Highlight).where(Highlight.project_id == p.id, Highlight.status != "rejected",
                                               Highlight.score >= body.min_score).order_by(Highlight.score.desc()).limit(body.top_n)).all()
        clips = [clip_from_highlight(s, h) for h in hs]
    else:
        stmt = select(Clip).where(Clip.project_id == p.id)
        if body.source == "favorites":
            stmt = stmt.where(Clip.favorite.is_(True))
        clips = list(s.scalars(stmt.order_by(Clip.score.desc().nulls_last(), Clip.position)).all())[: body.top_n]
    if not clips:
        raise HTTPException(400, "nothing to export")
    s.commit()
    batch = ExportBatch(project_id=p.id, name=f"{p.title[:60]} — top {len(clips)}")
    s.add(batch)
    s.commit()
    exports = [_start_export(s, c, body.preset, batch.id) for c in clips]
    zjob = enqueue("batch", project_id=p.id, payload={"batch_id": batch.id}, depends_on=[e.job_id for e in exports])
    publish("batch.created", batch_id=batch.id, project_id=p.id)
    return {"batch": batch_out(batch), "exports": [export_out(e) for e in exports], "zip_job_id": zjob.id}


@router.get("/exports")
def list_exports(project_id: str | None = None, status: str | None = None, limit: int = 200, s: Session = Depends(get_db)) -> list[dict]:
    stmt = select(Export, Clip, Project).join(Clip, Clip.id == Export.clip_id).join(Project, Project.id == Export.project_id)
    if project_id:
        stmt = stmt.where(Export.project_id == project_id)
    if status:
        stmt = stmt.where(Export.status == status)
    rows = s.execute(stmt.order_by(Export.created_at.desc()).limit(limit)).all()
    return [export_out(e, c, p) for e, c, p in rows]


@router.get("/batches")
def list_batches(project_id: str | None = None, s: Session = Depends(get_db)) -> list[dict]:
    stmt = select(ExportBatch)
    if project_id:
        stmt = stmt.where(ExportBatch.project_id == project_id)
    return [batch_out(b) for b in s.scalars(stmt.order_by(ExportBatch.created_at.desc()).limit(50))]


@router.post("/exports/{eid}/retry")
def retry_export(eid: str, s: Session = Depends(get_db)) -> dict:
    ex = s.get(Export, eid)
    if not ex:
        raise HTTPException(404)
    ex.status, ex.error, ex.progress = "queued", None, 0.0
    job = enqueue("export", project_id=ex.project_id, clip_id=ex.clip_id, payload={"export_id": ex.id})
    ex.job_id = job.id
    s.commit()
    return export_out(ex)


@router.delete("/exports/{eid}")
def delete_export(eid: str, s: Session = Depends(get_db)) -> dict:
    ex = s.get(Export, eid)
    if not ex:
        raise HTTPException(404)
    if ex.status in ("queued", "running") and ex.job_id:
        cancel(ex.job_id)
    for p in (ex.output_path, ex.thumb_path):
        if p:
            Path(p).unlink(missing_ok=True)
    s.delete(ex)
    s.commit()
    publish("export.deleted", export_id=eid)
    return {"ok": True}
