"""Dashboard stats, transcript search, assets, jobs and system info."""
from __future__ import annotations

import shutil
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from ..ai import claude
from ..config import get_settings
from ..db import get_db
from ..detection.registry import detector_info
from ..detection.scoring import DEFAULT_WEIGHTS
from ..export.captions import style_catalog
from ..export.render import DEFAULT_PRESET, LAYOUTS
from ..importer import cookies_path
from ..media.ffmpeg import detect_encoder
from ..models import Asset, Clip, Export, Highlight, Job, Project
from .serializers import asset_out, job_out

router = APIRouter(prefix="/api", tags=["misc"])

MANUAL_REVIEW_FACTOR = 1.0  # minutes of manual scrubbing per minute of stream
EDIT_MINUTES_PER_CLIP = 12.0  # manual trimming + captions + reframing per exported clip


@router.get("/stats")
def stats(s: Session = Depends(get_db)) -> dict:
    ready = s.scalars(select(Project).where(Project.status == "ready")).all()
    total_hours = sum(p.duration for p in ready) / 3600
    highlights = s.scalar(select(func.count(Highlight.id))) or 0
    exported = s.scalar(select(func.count(Export.id)).where(Export.status == "done")) or 0
    clips = s.scalar(select(func.count(Clip.id))) or 0
    cats = dict(s.execute(select(Highlight.category, func.count(Highlight.id)).group_by(Highlight.category)).all())
    density = []
    for p in sorted(ready, key=lambda p: p.created_at)[-24:]:
        n = s.scalar(select(func.count(Highlight.id)).where(Highlight.project_id == p.id)) or 0
        strong = s.scalar(select(func.count(Highlight.id)).where(Highlight.project_id == p.id, Highlight.score >= 70)) or 0
        density.append({"id": p.id, "title": p.title, "hours": round(p.duration / 3600, 3), "highlights": n, "strong": strong,
                        "per_hour": round(n / max(p.duration / 3600, 1e-6), 2), "created_at": p.created_at})
    saved_min = total_hours * 60 * MANUAL_REVIEW_FACTOR + exported * EDIT_MINUTES_PER_CLIP
    processing_hours = sum(p.processing_seconds or 0 for p in ready) / 3600
    return {
        "streams_processed": len(ready),
        "streams_total": s.scalar(select(func.count(Project.id))) or 0,
        "hours_processed": round(total_hours, 2),
        "clips_found": highlights,
        "clips_created": clips,
        "clips_exported": exported,
        "hours_saved": round(max(0.0, saved_min / 60 - processing_hours * 0), 1),
        "categories": cats,
        "density": density,
        "active_jobs": s.scalar(select(func.count(Job.id)).where(Job.status.in_(["queued", "running"]))) or 0,
        "assumptions": {"manual_review_factor": MANUAL_REVIEW_FACTOR, "edit_minutes_per_clip": EDIT_MINUTES_PER_CLIP},
    }


@router.get("/search")
def search(q: str, project_id: str | None = None, category: str | None = None, favorites: bool = False, limit: int = 60,
           s: Session = Depends(get_db)) -> dict:
    q = q.strip()
    if len(q) < 2:
        return {"transcript": [], "highlights": []}
    params = {"q": q, "limit": limit, "pid": project_id}
    sql = """
        SELECT ts.project_id, p.title, ts.start, ts."end", ts.text,
               ts_headline('simple', ts.text, websearch_to_tsquery('simple', :q),
                           'StartSel=<mark>,StopSel=</mark>,MaxFragments=1,MaxWords=30,MinWords=8') AS snippet,
               ts_rank(ts.tsv, websearch_to_tsquery('simple', :q)) AS rank
        FROM transcript_segments ts JOIN projects p ON p.id = ts.project_id
        WHERE (ts.tsv @@ websearch_to_tsquery('simple', :q) OR ts.text ILIKE '%' || :q || '%')
          AND (CAST(:pid AS TEXT) IS NULL OR ts.project_id = :pid)
        ORDER BY rank DESC, p.created_at DESC, ts.start
        LIMIT :limit
    """
    rows = s.execute(text(sql), params).mappings().all()
    hstmt = select(Highlight, Project.title).join(Project, Project.id == Highlight.project_id).where(
        or_(Highlight.reason.ilike(f"%{q}%"), Highlight.quote.ilike(f"%{q}%"), Highlight.category.ilike(q), Highlight.tags.any(q)))
    if project_id:
        hstmt = hstmt.where(Highlight.project_id == project_id)
    if category:
        hstmt = hstmt.where(Highlight.category == category)
    if favorites:
        hstmt = hstmt.where(Highlight.favorite.is_(True))
    hl = s.execute(hstmt.order_by(Highlight.score.desc()).limit(40)).all()
    return {
        "transcript": [dict(r) for r in rows],
        "highlights": [{"id": h.id, "project_id": h.project_id, "project_title": t, "start": h.start, "end": h.end, "score": h.score,
                        "category": h.category, "reason": h.reason, "quote": h.quote, "favorite": h.favorite} for h, t in hl],
    }


@router.get("/favorites")
def favorites(s: Session = Depends(get_db)) -> dict:
    hs = s.execute(select(Highlight, Project.title).join(Project).where(Highlight.favorite.is_(True)).order_by(Highlight.score.desc())).all()
    cs = s.execute(select(Clip, Project.title).join(Project).where(Clip.favorite.is_(True)).order_by(Clip.updated_at.desc())).all()
    tags = s.execute(text("SELECT tag, count(*) FROM (SELECT unnest(tags) AS tag FROM clips UNION ALL "
                          "SELECT unnest(tags) FROM highlights UNION ALL SELECT unnest(tags) FROM projects) t GROUP BY tag ORDER BY 2 DESC")).all()
    return {
        "highlights": [{"id": h.id, "project_id": h.project_id, "project_title": t, "start": h.start, "end": h.end, "score": h.score,
                        "category": h.category, "reason": h.reason} for h, t in hs],
        "clips": [{"id": c.id, "project_id": c.project_id, "project_title": t, "name": c.name, "start": c.start, "end": c.end,
                   "category": c.category, "tags": c.tags} for c, t in cs],
        "tags": [{"tag": a, "count": b} for a, b in tags],
    }


# ------------------------------------------------------------------------------------------- assets

@router.get("/assets")
def list_assets(kind: str | None = None, s: Session = Depends(get_db)) -> list[dict]:
    stmt = select(Asset)
    if kind:
        stmt = stmt.where(Asset.kind == kind)
    return [asset_out(a) for a in s.scalars(stmt.order_by(Asset.created_at.desc()))]


@router.post("/assets")
async def upload_asset(kind: str = Form(...), file: UploadFile = File(...), s: Session = Depends(get_db)) -> dict:
    if kind not in ("logo", "music", "intro", "outro"):
        raise HTTPException(400, "kind must be logo, music, intro or outro")
    ext = Path(file.filename or "asset").suffix.lower()
    allowed = {"logo": {".png", ".jpg", ".jpeg", ".webp"}, "music": {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"},
               "intro": {".mp4", ".mov", ".webm", ".mkv", ".png", ".jpg"}, "outro": {".mp4", ".mov", ".webm", ".mkv", ".png", ".jpg"}}[kind]
    if ext not in allowed:
        raise HTTPException(400, f"{ext} is not allowed for {kind}")
    a = Asset(kind=kind, name=Path(file.filename or kind).stem[:200], path="")
    s.add(a)
    s.flush()
    d = get_settings().assets_dir / kind
    d.mkdir(parents=True, exist_ok=True)
    dst = d / f"{a.id}{ext}"
    with dst.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    a.path = str(dst)
    s.commit()
    return asset_out(a)


@router.delete("/assets/{aid}")
def delete_asset(aid: str, s: Session = Depends(get_db)) -> dict:
    a = s.get(Asset, aid)
    if a:
        Path(a.path).unlink(missing_ok=True)
        s.delete(a)
        s.commit()
    return {"ok": True}


# ------------------------------------------------------------------------------------------- jobs/system

@router.get("/jobs")
def jobs(active: bool = False, project_id: str | None = None, limit: int = 50, s: Session = Depends(get_db)) -> list[dict]:
    stmt = select(Job)
    if active:
        stmt = stmt.where(Job.status.in_(["queued", "running"]))
    if project_id:
        stmt = stmt.where(Job.project_id == project_id)
    return [job_out(j) for j in s.scalars(stmt.order_by(Job.created_at.desc()).limit(limit))]


@router.get("/system")
def system() -> dict:
    st = get_settings()
    try:
        import ctranslate2

        gpus = ctranslate2.get_cuda_device_count()
    except Exception:
        gpus = 0
    du = shutil.disk_usage(st.data_dir)
    return {
        "claude": {"enabled": claude.enabled(), "model": st.claude_model, "effort": st.claude_effort},
        "whisper": {"model": st.whisper_model, "device": st.whisper_device, "cuda_devices": gpus},
        "encoder": detect_encoder(),
        "detectors": detector_info(),
        "default_weights": DEFAULT_WEIGHTS,
        "caption_styles": style_catalog(),
        "layouts": LAYOUTS,
        "default_preset": DEFAULT_PRESET,
        "languages": [{"code": "en", "name": "English"}, {"code": "ru", "name": "Русский"}, {"code": "az", "name": "Azərbaycanca"}],
        "disk": {"free_gb": round(du.free / 1e9, 1), "total_gb": round(du.total / 1e9, 1)},
        "upload_chunk_size": st.upload_chunk_size,
        "import_cookies": cookies_path().exists(),
    }


@router.put("/import-cookies")
def save_cookies(file: UploadFile = File(...)) -> dict:
    """The user's own browser cookies, for videos that only open when signed in. Never sent back."""
    text_ = file.file.read(2_000_001)
    if len(text_) > 2_000_000:
        raise HTTPException(413, "This file is too large for a cookies.txt.")
    rows = [r for r in text_.decode("utf-8", "replace").splitlines() if r.count("\t") >= 6]
    if not rows:
        raise HTTPException(400, "This is not a cookies.txt file. Export it with a browser extension in Netscape format.")
    path = cookies_path()
    path.unlink(missing_ok=True)
    path.touch(mode=0o600)
    path.write_text("# Netscape HTTP Cookie File\n" + "\n".join(rows) + "\n")
    return {"import_cookies": True}


@router.delete("/import-cookies")
def delete_cookies() -> dict:
    cookies_path().unlink(missing_ok=True)
    return {"import_cookies": False}
