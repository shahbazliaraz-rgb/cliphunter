"""RQ task entry points. Each wraps one unit of work with job bookkeeping + live events."""
from __future__ import annotations

import logging
import re
import subprocess
import traceback
import zipfile
from pathlib import Path

from sqlalchemy import select

from ..db import session_scope
from ..events import Throttle, publish
from ..media.ffmpeg import FFMPEG
from ..models import Asset, Clip, Export, ExportBatch, Job, Project, now
from ..pipeline import load_transcript, process_project
from ..storage import export_dir

log = logging.getLogger(__name__)


def _start(job_id: str) -> Job:
    with session_scope() as s:
        job = s.get(Job, job_id)
        if job is None:
            raise RuntimeError(f"job {job_id} missing")
        job.status, job.started_at, job.error = "running", now(), None
        job.attempts = (job.attempts or 0) + 1
        s.flush()
        s.expunge(job)
    publish("job.started", job_id=job_id, kind=job.kind, project_id=job.project_id)
    return job


def _finish(job_id: str, ok: bool, result: dict | None = None, error: str | None = None) -> None:
    with session_scope() as s:
        job = s.get(Job, job_id)
        if job:
            job.status = "done" if ok else "failed"
            job.finished_at = now()
            job.progress = 1.0 if ok else job.progress
            job.result = result or {}
            job.error = error
            kind, pid = job.kind, job.project_id
    publish("job.done" if ok else "job.failed", job_id=job_id, kind=kind, project_id=pid, error=error)


def _wrap(job_id: str, fn) -> dict:
    job = _start(job_id)
    try:
        res = fn(job) or {}
        _finish(job_id, True, res)
        return res
    except Exception as e:
        _finish(job_id, False, error=f"{e}"[:2000])
        log.error("job %s failed: %s", job_id, traceback.format_exc())
        raise


# ----------------------------------------------------------------------------------------------

def run_process(job_id: str) -> dict:
    return _wrap(job_id, lambda j: process_project(j.project_id, job_id, force=bool(j.payload.get("force"))))


def _slug(name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9а-яА-ЯəƏ_-]+", "-", name).strip("-")[:60] or "clip"


def export_clip(export_id: str, job_id: str | None = None) -> dict:
    from ..export.render import render_clip

    with session_scope() as s:
        ex = s.get(Export, export_id)
        clip = s.get(Clip, ex.clip_id)
        p = s.get(Project, ex.project_id)
        assets = {a.id: Path(a.path) for a in s.scalars(select(Asset))}
        ex.status, ex.stage, ex.progress, ex.error = "running", "starting", 0.0, None
        s.flush()
        for o in (ex, clip, p):
            s.expunge(o)
    publish("export.progress", export_id=export_id, clip_id=clip.id, project_id=p.id, status="running", progress=0.0, stage="starting")
    segments, _ = load_transcript(p.id)
    out = export_dir(p.id) / f"{_slug(clip.name)}_{ex.preset.get('aspect', '9:16').replace(':', 'x')}_{export_id}.mp4"
    thr = Throttle(0.5)

    def progress(stage: str, frac: float) -> None:
        if not thr.ready(frac >= 1.0):
            return
        with session_scope() as s:
            e = s.get(Export, export_id)
            e.stage, e.progress = stage, round(frac, 4)
            if job_id:
                j = s.get(Job, job_id)
                if j:
                    j.stage, j.progress = stage, round(frac, 4)
        publish("export.progress", export_id=export_id, clip_id=clip.id, project_id=p.id, status="running", progress=frac, stage=stage)

    try:
        res = render_clip(Path(p.file_path), clip.start, clip.end, ex.preset, segments, out, assets,
                          clip.caption_overrides, progress)
        thumb = out.with_suffix(".jpg")
        subprocess.run([FFMPEG, "-v", "error", "-y", "-ss", f"{res.duration / 3:.2f}", "-i", str(out), "-frames:v", "1",
                        "-vf", "scale=-2:480", str(thumb)], check=False)
    except Exception as e:
        with session_scope() as s:
            ex2 = s.get(Export, export_id)
            ex2.status, ex2.error = "failed", str(e)[:2000]
        publish("export.progress", export_id=export_id, clip_id=clip.id, project_id=p.id, status="failed", error=str(e)[:300])
        raise
    with session_scope() as s:
        e = s.get(Export, export_id)
        e.status, e.stage, e.progress = "done", "done", 1.0
        e.output_path, e.size_bytes, e.encoder, e.duration = str(out), res.size_bytes, res.encoder, res.duration
        e.thumb_path = str(thumb) if thumb.exists() else None
    publish("export.progress", export_id=export_id, clip_id=clip.id, project_id=p.id, status="done", progress=1.0, stage="done")
    return {"output": str(out), "size": res.size_bytes, "encoder": res.encoder, "loudness": res.loudness}


def run_export(job_id: str) -> dict:
    return _wrap(job_id, lambda j: export_clip(j.payload["export_id"], job_id))


def run_batch_zip(job_id: str) -> dict:
    def work(j: Job) -> dict:
        bid = j.payload["batch_id"]
        with session_scope() as s:
            batch = s.get(ExportBatch, bid)
            exports = list(s.scalars(select(Export).where(Export.batch_id == bid)))
            files = [(Path(e.output_path), e.status) for e in exports if e.output_path]
            pid, name = batch.project_id, batch.name
        zpath = export_dir(pid) / f"{_slug(name)}_{bid}.zip"
        with zipfile.ZipFile(zpath, "w", compression=zipfile.ZIP_STORED) as z:
            for f, status in files:
                if status == "done" and f.exists():
                    z.write(f, f.name)
        ok = sum(1 for _, st in files if st == "done")
        with session_scope() as s:
            b = s.get(ExportBatch, bid)
            b.zip_path = str(zpath)
            b.status = "done" if ok == len(exports) else ("partial" if ok else "failed")
        publish("batch.done", batch_id=bid, project_id=pid, ok=ok, total=len(exports))
        return {"zip": str(zpath), "ok": ok, "total": len(exports)}

    return _wrap(job_id, work)


def clip_text(clip: Clip) -> str:
    segments, _ = load_transcript(clip.project_id)
    return " ".join(s.text for s in segments if s.end > clip.start and s.start < clip.end)


def run_content(job_id: str) -> dict:
    from ..ai.content import generate_content

    def work(j: Job) -> dict:
        with session_scope() as s:
            clip = s.get(Clip, j.clip_id)
            p = s.get(Project, clip.project_id)
            s.expunge(clip)
            title, lang = p.title, (j.payload.get("language") or p.language or "en")
        quote = None
        if clip.highlight_id:
            from ..models import Highlight

            with session_scope() as s:
                h = s.get(Highlight, clip.highlight_id)
                quote = h.quote if h else None
        content = generate_content(clip_text(clip), clip.category or "Hype", clip.reason, quote, lang, title, clip.end - clip.start)
        content["language"] = lang
        with session_scope() as s:
            c = s.get(Clip, clip.id)
            c.ai_content = content
        publish("clip.content", clip_id=clip.id, project_id=clip.project_id, content=content)
        return content

    return _wrap(job_id, work)


def run_thumbnails(job_id: str) -> dict:
    from ..export.thumbnails import generate_thumbnails
    from ..storage import media_url

    def work(j: Job) -> dict:
        with session_scope() as s:
            clip = s.get(Clip, j.clip_id)
            p = s.get(Project, clip.project_id)
            src, start, end, pid = Path(p.file_path), clip.start, clip.end, p.id
            text = j.payload.get("text") or ((clip.ai_content or {}).get("titles") or [clip.name])[0]
        out = export_dir(pid) / "thumbs" / clip.id / j.id
        thumbs = generate_thumbnails(src, start, end, text, out, count=int(j.payload.get("count", 3)))
        for t in thumbs:
            t["horizontal_url"], t["vertical_url"] = media_url(t["horizontal"]), media_url(t["vertical"])
        with session_scope() as s:
            c = s.get(Clip, j.clip_id)
            c.thumbnails = thumbs
        publish("clip.thumbnails", clip_id=j.clip_id, project_id=pid, thumbnails=thumbs)
        return {"thumbnails": thumbs}

    return _wrap(job_id, work)
