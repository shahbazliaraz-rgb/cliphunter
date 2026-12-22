"""Chunked, resumable uploads (10+ hour streams).

1. ``POST /api/uploads``  → upload id, chunk size, chunks already received (resume by ``key``)
2. ``PUT /api/uploads/{id}/chunks/{n}`` raw bytes, any order, retried freely (idempotent)
3. ``POST /api/uploads/{id}/complete`` → creates the project (or asset) and starts processing

Chunks are written straight into a pre-allocated file at their offset, so completing an upload
needs no re-assembly pass.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..events import publish
from ..models import Asset, Project, Upload
from ..storage import project_dir
from ..worker.queue import enqueue
from .serializers import asset_out, project_out

router = APIRouter(prefix="/api/uploads", tags=["uploads"])

VIDEO_EXT = {".mp4", ".mkv", ".mov", ".webm", ".flv", ".ts", ".m4v", ".avi", ".m4a", ".mp3", ".wav"}
ASSET_KINDS = {"logo", "music", "intro", "outro"}


def _path(u: Upload) -> Path:
    d = get_settings().uploads_dir / u.id
    d.mkdir(parents=True, exist_ok=True)
    return d / "data.bin"


class UploadInit(BaseModel):
    filename: str
    size: int = Field(gt=0)
    kind: str = "video"  # video | logo | music | intro | outro
    key: str | None = None  # client-side resume key (name+size+mtime)
    title: str | None = None
    language: str | None = None
    rights_confirmed: bool = True


def _status(u: Upload) -> dict:
    return {"id": u.id, "filename": u.filename, "size": u.size, "chunk_size": u.chunk_size, "total_chunks": u.total_chunks,
            "received": sorted(u.received or []), "status": u.status, "project_id": u.project_id}


@router.post("")
def init_upload(body: UploadInit, s: Session = Depends(get_db)) -> dict:
    ext = Path(body.filename).suffix.lower()
    if body.kind == "video" and ext not in VIDEO_EXT:
        raise HTTPException(400, f"unsupported file type {ext}")
    if body.kind not in ASSET_KINDS | {"video"}:
        raise HTTPException(400, "bad kind")
    free = shutil.disk_usage(get_settings().data_dir).free
    if body.size > free - 512 * 1024 * 1024:
        raise HTTPException(507, f"not enough disk space ({free / 1e9:.1f} GB free)")
    if body.key:
        existing = s.scalars(select(Upload).where(Upload.status == "uploading", Upload.size == body.size,
                                                  Upload.meta["key"].astext == body.key)).first()
        if existing and _path(existing).exists():
            return _status(existing)
    cs = get_settings().upload_chunk_size
    u = Upload(filename=body.filename, size=body.size, chunk_size=cs, total_chunks=(body.size + cs - 1) // cs, kind=body.kind,
               received=[], meta={"key": body.key, "title": body.title, "language": body.language, "rights": body.rights_confirmed})
    s.add(u)
    s.commit()
    with open(_path(u), "wb") as f:
        f.truncate(body.size)
    return _status(u)


@router.get("/{uid}")
def upload_status(uid: str, s: Session = Depends(get_db)) -> dict:
    u = s.get(Upload, uid)
    if not u:
        raise HTTPException(404)
    return _status(u)


@router.put("/{uid}/chunks/{index}")
async def put_chunk(uid: str, index: int, request: Request, s: Session = Depends(get_db)) -> dict:
    u = s.get(Upload, uid)
    if not u or u.status != "uploading":
        raise HTTPException(404, "upload not found or already complete")
    if not 0 <= index < u.total_chunks:
        raise HTTPException(400, "bad chunk index")
    expected = min(u.chunk_size, u.size - index * u.chunk_size)
    offset = index * u.chunk_size
    written = 0
    fd = os.open(_path(u), os.O_WRONLY)
    try:
        async for part in request.stream():
            if written + len(part) > expected:
                raise HTTPException(400, "chunk too large")
            os.pwrite(fd, part, offset + written)
            written += len(part)
    finally:
        os.close(fd)
    if written != expected:
        raise HTTPException(400, f"incomplete chunk ({written}/{expected} bytes)")
    # atomic append in SQL so concurrent chunk PUTs don't lose updates
    s.execute(Upload.__table__.update().where(Upload.id == uid, ~Upload.received.any(index))
              .values(received=func.array_append(Upload.received, index)))
    s.commit()
    s.refresh(u)
    return {"index": index, "received": len(u.received), "total": u.total_chunks}


@router.post("/{uid}/complete")
def complete(uid: str, s: Session = Depends(get_db)) -> dict:
    u = s.get(Upload, uid)
    if not u:
        raise HTTPException(404)
    missing = sorted(set(range(u.total_chunks)) - set(u.received or []))
    if missing:
        raise HTTPException(409, {"missing": missing[:100], "count": len(missing)})
    src = _path(u)
    ext = Path(u.filename).suffix.lower()
    if u.kind == "video":
        meta = u.meta or {}
        p = Project(title=meta.get("title") or Path(u.filename).stem[:200], source_type="upload", status="processing",
                    language=meta.get("language") or None, rights_confirmed=bool(meta.get("rights", True)), weights={})
        s.add(p)
        s.flush()
        dst = project_dir(p.id) / f"source{ext}"
        shutil.move(str(src), dst)
        p.file_path, p.size_bytes = str(dst), u.size
        u.status, u.project_id = "complete", p.id
        s.commit()
        shutil.rmtree(src.parent, ignore_errors=True)
        job = enqueue("process", project_id=p.id)
        publish("project.created", project_id=p.id)
        s.refresh(p)
        return {"project": project_out(p), "job_id": job.id}
    dst_dir = get_settings().assets_dir / u.kind
    dst_dir.mkdir(parents=True, exist_ok=True)
    a = Asset(kind=u.kind, name=Path(u.filename).stem[:200], path="")
    s.add(a)
    s.flush()
    dst = dst_dir / f"{a.id}{ext}"
    shutil.move(str(src), dst)
    a.path = str(dst)
    u.status = "complete"
    s.commit()
    shutil.rmtree(src.parent, ignore_errors=True)
    return {"asset": asset_out(a)}


@router.delete("/{uid}")
def abort(uid: str, s: Session = Depends(get_db)) -> dict:
    u = s.get(Upload, uid)
    if u:
        shutil.rmtree(_path(u).parent, ignore_errors=True)
        s.delete(u)
        s.commit()
    return {"ok": True}
