"""Project processing pipeline: import → probe → media prep → transcript → signals → highlights.

Every stage is cached under ``cache/<fingerprint>`` so re-running (retry, crash recovery, a
re-import of the same file) skips finished work.
"""
from __future__ import annotations

import json
import logging
import shutil
import time
from pathlib import Path
from typing import Callable

import numpy as np
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import session_scope
from .detection.base import HZ, AnalysisContext, Segment, SignalResult
from .detection.chatlog import load_normalized
from .detection.engine import load_cached_signals, run_signals
from .detection.registry import get_detectors
from .detection.scoring import ScoringParams, find_highlights
from .events import Throttle, publish
from .media import ffmpeg
from .models import Highlight, Job, Project, TranscriptSegment, now
from .storage import cache_dir, project_dir

log = logging.getLogger(__name__)

# overall progress bands per stage
BANDS = {"import": (0.0, 0.10), "prepare": (0.10, 0.25), "transcribe": (0.25, 0.55), "signals": (0.55, 0.96), "score": (0.96, 1.0)}


class Reporter:
    """Writes job/project progress to the DB (throttled) and publishes WebSocket events."""

    def __init__(self, job_id: str | None, project_id: str | None):
        self.job_id, self.project_id = job_id, project_id
        self.throttle = Throttle(0.6)

    def __call__(self, stage: str, frac: float, message: str = "", force: bool = False) -> None:
        lo, hi = BANDS.get(stage, (0.0, 1.0))
        overall = round(lo + (hi - lo) * max(0.0, min(1.0, frac)), 4)
        if not self.throttle.ready(force):
            return
        with session_scope() as s:
            if self.project_id:
                p = s.get(Project, self.project_id)
                if p:
                    p.stage, p.progress, p.message = stage, overall, message
            if self.job_id:
                j = s.get(Job, self.job_id)
                if j:
                    j.stage, j.progress = stage, overall
        publish("project.progress", project_id=self.project_id, job_id=self.job_id, stage=stage, progress=overall, message=message)


def set_project(pid: str, **fields) -> None:
    with session_scope() as s:
        p = s.get(Project, pid)
        if p:
            for k, v in fields.items():
                setattr(p, k, v)
    publish("project.updated", project_id=pid, **{k: v for k, v in fields.items() if k in ("status", "stage", "progress", "error", "message")})


# ----------------------------------------------------------------------------------------------
# Context helpers
# ----------------------------------------------------------------------------------------------

def load_transcript(pid: str) -> tuple[list[Segment], str | None]:
    path = project_dir(pid) / "transcript.json"
    if not path.exists():
        return [], None
    data = json.loads(path.read_text())
    return [Segment.from_dict(d) for d in data.get("segments", [])], data.get("language")


def build_context(p: Project) -> AnalysisContext:
    pdir = project_dir(p.id)
    cdir = cache_dir(p.fingerprint or "unknown")
    segments, lang = load_transcript(p.id)
    chat = pdir / "chat.jsonl"
    return AnalysisContext(
        project_id=p.id, duration=p.duration, work_dir=cdir,
        media_path=Path(p.file_path) if p.file_path else None,
        audio_path=cdir / "audio.wav", chat_path=chat if chat.exists() else None,
        transcript=segments, language=lang or p.language, fingerprint=p.fingerprint or "",
        settings={"chat_delay": (p.weights or {}).get("chat_delay", 5.0), "has_video": p.width > 0,
                  "visual_fps": 2.0},
    )


# ----------------------------------------------------------------------------------------------
# Stages
# ----------------------------------------------------------------------------------------------

def stage_import(p: Project, report: Callable) -> None:
    if p.file_path and Path(p.file_path).exists():
        return
    if p.source_type == "demo":
        from .demo.make_sample import make_sample
        from .detection.chatlog import parse_chat_bytes, save_normalized

        report("import", 0.1, "synthesizing demo stream", force=True)
        pdir = project_dir(p.id)
        out = make_sample(pdir / "demo")
        msgs = parse_chat_bytes(Path(out["chat"]).read_bytes())
        save_normalized(msgs, pdir / "chat.jsonl")
        tr = json.loads(Path(out["transcript"]).read_text())
        tr["meta"] = {"source": "demo script"}
        (pdir / "transcript.json").write_text(json.dumps(tr, ensure_ascii=False))
        set_project(p.id, file_path=out["video"], has_chat=True, chat_messages=len(msgs), language="en")
        p.file_path = out["video"]
        return
    if p.source_type != "url" or not p.source_url:
        raise RuntimeError("source media is missing")
    from .importer import default_title, download_url

    path, chat, title = download_url(p.source_url, project_dir(p.id), lambda f, m: report("import", f, m, force=not m.startswith("downloading ")))
    fields = {"file_path": str(path)}
    if title and p.title == default_title(p.source_url):  # the user didn't name it
        fields["title"] = p.title = title[:200]
    set_project(p.id, **fields)
    p.file_path = str(path)
    if chat:
        from .detection.chatlog import parse_chat_bytes, save_normalized

        msgs = parse_chat_bytes(chat.read_bytes(), chat.name)
        if msgs:
            save_normalized(msgs, project_dir(p.id) / "chat.jsonl")
            set_project(p.id, has_chat=True, chat_messages=len(msgs))


def stage_prepare(p: Project, report: Callable) -> None:
    src = Path(p.file_path)
    info = ffmpeg.probe(src)
    if info["duration"] <= 0:
        raise RuntimeError("could not read media duration")
    fp = ffmpeg.fingerprint(src)
    fields = dict(duration=info["duration"], width=info["width"], height=info["height"], fps=info["fps"],
                  size_bytes=info["size_bytes"], video_codec=info["video_codec"], fingerprint=fp)
    set_project(p.id, **fields)
    for k, v in fields.items():
        setattr(p, k, v)
    cdir, pdir = cache_dir(fp), project_dir(p.id)
    dur = info["duration"]

    if not info["has_audio"]:
        raise RuntimeError("the file has no audio track")
    wav = cdir / "audio.wav"
    if not wav.exists():
        ffmpeg.extract_audio(src, wav, dur, lambda f: report("prepare", 0.05 + 0.5 * f, "extracting audio"))
    if info["has_video"]:
        poster = pdir / "poster.jpg"
        if not poster.exists():
            ffmpeg.poster(src, poster, min(dur * 0.1, 60))
        sprite = cdir / "sprite.jpg"
        if not sprite.exists():
            report("prepare", 0.6, "building timeline thumbnails", force=True)
            meta = ffmpeg.sprite_sheet(src, sprite, dur, count=min(200, max(20, int(dur / 10))))
            (cdir / "sprite.json").write_text(json.dumps(meta))
        proxy_path = None
        if not ffmpeg.browser_playable(info):
            proxy = cdir / "proxy.mp4"
            if not proxy.exists():
                ffmpeg.make_proxy(src, proxy, dur, lambda f: report("prepare", 0.65 + 0.3 * f, "building browser preview"))
            proxy_path = str(proxy)
        set_project(p.id, thumbnail_path=str(poster), proxy_path=proxy_path)
    wf = cdir / "waveform.json"
    if not wf.exists():
        wf.write_text(json.dumps(ffmpeg.waveform_peaks(wav)))
    report("prepare", 1.0, "media ready", force=True)


def stage_transcribe(p: Project, report: Callable) -> None:
    pdir = project_dir(p.id)
    out = pdir / "transcript.json"
    meta: dict = {}
    if out.exists():
        data = json.loads(out.read_text())
        segments = [Segment.from_dict(d) for d in data["segments"]]
        lang = data.get("language")
        meta = data.get("meta", {})
    else:
        from .transcription.whisper import TranscriptionUnavailable, transcribe

        cdir = cache_dir(p.fingerprint)
        s = get_settings()
        try:
            segments, lang = transcribe(cdir / "audio.wav", p.duration, cdir / f"whisper-{s.whisper_model}-{p.language or 'auto'}",
                                        language=p.language, # the model download can take minutes: never let the throttle swallow that message
                                        progress=lambda f, m: report("transcribe", f, m, force=m.startswith("loading")))
            meta = {"source": "whisper", "model": s.whisper_model}
        except TranscriptionUnavailable as e:
            log.warning("transcription unavailable: %s", e)
            det = dict(p.detection or {})
            det["transcript_error"] = str(e)
            set_project(p.id, detection=det)
            report("transcribe", 1.0, "transcription unavailable — continuing without it", force=True)
            return
        out.write_text(json.dumps({"language": lang, "meta": meta, "segments": [sg.to_dict() for sg in segments]}, ensure_ascii=False))

    with session_scope() as s:
        s.execute(delete(TranscriptSegment).where(TranscriptSegment.project_id == p.id))
        s.add_all([TranscriptSegment(project_id=p.id, idx=i, start=sg.start, end=sg.end, text=sg.text,
                                     words=[w.__dict__ for w in sg.words]) for i, sg in enumerate(segments)])
        pr = s.get(Project, p.id)
        if pr and not pr.language and lang:
            pr.language = lang
        if pr:
            det = dict(pr.detection or {})
            det.pop("transcript_error", None)
            det["transcript"] = {"segments": len(segments), "language": lang, **meta}
            pr.detection = det
    report("transcribe", 1.0, f"transcript ready ({len(segments)} segments)", force=True)


def stage_signals(p: Project, report: Callable, force: bool = False) -> dict[str, SignalResult]:
    ctx = build_context(p)
    dets = [d for d in get_detectors() if d.available(ctx)]
    names = [d.name for d in dets]

    def cb(name: str, frac: float, msg: str) -> None:
        i = names.index(name) if name in names else 0
        report("signals", (i + frac) / max(len(names), 1), msg)

    results = run_signals(ctx, cb, force=force)
    with session_scope() as s:
        pr = s.get(Project, p.id)
        det = dict(pr.detection or {})
        det["signals"] = {k: {kk: vv for kk, vv in r.meta.items() if kk != "cut_times"} for k, r in results.items()}
        pr.detection = det
    return results


def score_project(s: Session, p: Project, results: dict[str, SignalResult] | None = None) -> list[Highlight]:
    """(Re)compute highlights from cached signals with the project's weights. Fast (no media work)."""
    ctx = build_context(p)
    if results is None:
        results = load_cached_signals(ctx)
    params = ScoringParams.from_dict(p.weights)
    found, hype = find_highlights(results, p.duration, params, ctx.transcript)

    # Keep the user's accepted/favorited highlights' state when the same moment is found again.
    old = {(round(h.start), round(h.end)): h for h in s.scalars(select(Highlight).where(Highlight.project_id == p.id))}
    s.execute(delete(Highlight).where(Highlight.project_id == p.id, Highlight.status == "suggested", Highlight.favorite.is_(False)))
    kept = {k: h for k, h in old.items() if h.status != "suggested" or h.favorite}
    new_rows = []
    for h in found:
        prev = next((v for k, v in kept.items() if abs(k[0] - h.start) < 3 and abs(k[1] - h.end) < 3), None)
        if prev:
            prev.rank, prev.score, prev.category, prev.reason, prev.signals = h.rank, h.score, h.category, h.reason, h.signals
            continue
        row = Highlight(project_id=p.id, rank=h.rank, start=h.start, end=h.end, peak=h.peak, score=h.score,
                        category=h.category, reason=h.reason, quote=h.quote, signals=h.signals)
        s.add(row)
        new_rows.append(row)
    write_timeline(p, results, hype)
    return new_rows


def write_timeline(p: Project, results: dict[str, SignalResult], hype: np.ndarray) -> None:
    """1 Hz arrays the editor draws (hype heatmap, per-signal tracks, chat activity)."""
    def per_second(x: np.ndarray) -> list[float]:
        n = int(np.ceil(len(x) / HZ))
        pad = np.pad(x, (0, n * HZ - len(x)))
        return [round(float(v), 3) for v in pad.reshape(n, HZ).max(axis=1)]

    data = {"duration": p.duration, "hype": per_second(hype), "signals": {k: per_second(r.track) for k, r in results.items()}}
    chat = results.get("chat")
    if chat is not None and "msgs_per_s" in chat.sub_tracks:
        data["chat_rate"] = per_second(chat.sub_tracks["msgs_per_s"])
    audio = results.get("audio")
    if audio is not None:
        data["laughter"] = per_second(audio.sub_tracks.get("laughter", np.zeros(1)))
    cuts = (results.get("visual").meta.get("cut_times") if results.get("visual") else None) or []
    data["scene_cuts"] = [round(c, 2) for c in cuts[:3000]]
    (project_dir(p.id) / "timeline.json").write_text(json.dumps(data))


# ----------------------------------------------------------------------------------------------
# Entry point
# ----------------------------------------------------------------------------------------------

def process_project(project_id: str, job_id: str | None = None, force: bool = False) -> dict:
    t0 = time.time()
    report = Reporter(job_id, project_id)
    with session_scope() as s:
        p = s.get(Project, project_id)
        if p is None:
            raise RuntimeError(f"project {project_id} not found")
        s.expunge(p)
    set_project(project_id, status="processing", error=None)
    try:
        report("import", 0.0, "starting", force=True)
        stage_import(p, report)
        report("prepare", 0.0, "probing media", force=True)
        stage_prepare(p, report)
        report("transcribe", 0.0, "transcribing", force=True)
        stage_transcribe(p, report)
        report("signals", 0.0, "analysing signals", force=True)
        results = stage_signals(p, report, force=force)
        report("score", 0.5, "ranking highlights", force=True)
        with session_scope() as s:
            pr = s.get(Project, project_id)
            score_project(s, pr, results)
            n = len(pr.highlights)
            pr.status, pr.stage, pr.progress, pr.message = "ready", "done", 1.0, f"{n} highlights found"
            pr.processing_seconds = round((pr.processing_seconds or 0) + time.time() - t0, 1)
        publish("project.ready", project_id=project_id, highlights=n)
        return {"highlights": n, "seconds": round(time.time() - t0, 1)}
    except Exception as e:
        log.exception("processing failed for %s", project_id)
        set_project(project_id, status="failed", error=str(e)[:2000])
        raise


def delete_project_files(p: Project) -> None:
    shutil.rmtree(project_dir(p.id), ignore_errors=True)
    from .storage import export_dir

    shutil.rmtree(export_dir(p.id), ignore_errors=True)
