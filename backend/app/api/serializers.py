from __future__ import annotations

import json
from pathlib import Path

from ..models import Asset, Clip, Export, ExportBatch, Highlight, Job, Project
from ..storage import cache_dir, media_url


def project_out(p: Project, *, full: bool = False) -> dict:
    hl = p.highlights if full else None
    d = {
        "id": p.id, "title": p.title, "source_type": p.source_type, "source_url": p.source_url,
        "status": p.status, "stage": p.stage, "progress": p.progress, "message": p.message, "error": p.error,
        "duration": p.duration, "width": p.width, "height": p.height, "fps": p.fps, "size_bytes": p.size_bytes,
        "video_codec": p.video_codec, "language": p.language, "has_chat": p.has_chat, "chat_messages": p.chat_messages,
        "favorite": p.favorite, "tags": p.tags or [], "weights": p.weights or {}, "detection": p.detection or {},
        "processing_seconds": p.processing_seconds, "created_at": p.created_at, "updated_at": p.updated_at,
        "thumbnail_url": media_url(p.thumbnail_path),
        "video_url": media_url(p.proxy_path or p.file_path),
        "highlight_count": len(p.highlights), "clip_count": len(p.clips),
        "top_score": max((h.score for h in p.highlights), default=0.0),
    }
    if p.fingerprint:
        sprite = cache_dir(p.fingerprint) / "sprite.jpg"
        meta = cache_dir(p.fingerprint) / "sprite.json"
        if sprite.exists() and meta.exists():
            d["sprite"] = {"url": media_url(sprite), **json.loads(meta.read_text())}
    if full:
        d["highlights"] = [highlight_out(h) for h in hl]
        d["clips"] = [clip_out(c) for c in p.clips]
    return d


def highlight_out(h: Highlight) -> dict:
    return {"id": h.id, "project_id": h.project_id, "rank": h.rank, "start": h.start, "end": h.end, "peak": h.peak,
            "score": h.score, "category": h.category, "reason": h.reason, "quote": h.quote, "signals": h.signals,
            "status": h.status, "favorite": h.favorite, "tags": h.tags or []}


def clip_out(c: Clip) -> dict:
    return {"id": c.id, "project_id": c.project_id, "highlight_id": c.highlight_id, "name": c.name, "start": c.start,
            "end": c.end, "position": c.position, "category": c.category, "score": c.score, "reason": c.reason,
            "favorite": c.favorite, "tags": c.tags or [], "caption_overrides": c.caption_overrides or {},
            "ai_content": c.ai_content or {}, "thumbnails": c.thumbnails or [], "studio": c.studio or {},
            "created_at": c.created_at, "updated_at": c.updated_at}


def export_out(e: Export, clip: Clip | None = None, project: Project | None = None) -> dict:
    return {"id": e.id, "project_id": e.project_id, "clip_id": e.clip_id, "batch_id": e.batch_id, "job_id": e.job_id,
            "preset": e.preset, "status": e.status, "progress": e.progress, "stage": e.stage, "error": e.error,
            "url": media_url(e.output_path), "thumb_url": media_url(e.thumb_path), "size_bytes": e.size_bytes,
            "encoder": e.encoder, "duration": e.duration, "created_at": e.created_at, "updated_at": e.updated_at,
            "filename": Path(e.output_path).name if e.output_path else None,
            "clip_name": clip.name if clip else None, "project_title": project.title if project else None}


def batch_out(b: ExportBatch) -> dict:
    return {"id": b.id, "project_id": b.project_id, "name": b.name, "status": b.status, "zip_url": media_url(b.zip_path),
            "created_at": b.created_at}


def job_out(j: Job) -> dict:
    return {"id": j.id, "kind": j.kind, "project_id": j.project_id, "clip_id": j.clip_id, "status": j.status, "stage": j.stage,
            "progress": j.progress, "attempts": j.attempts, "error": j.error, "payload": j.payload, "result": j.result,
            "created_at": j.created_at, "started_at": j.started_at, "finished_at": j.finished_at}


def asset_out(a: Asset) -> dict:
    return {"id": a.id, "kind": a.kind, "name": a.name, "url": media_url(a.path), "meta": a.meta, "created_at": a.created_at}
