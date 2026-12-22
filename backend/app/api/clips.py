from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..detection.boundaries import BoundarySnapper
from ..events import publish
from ..export.captions import clip_words
from ..models import Clip, Highlight, Project
from ..pipeline import load_transcript
from ..worker.queue import enqueue
from .serializers import clip_out, highlight_out

router = APIRouter(prefix="/api", tags=["clips"])


def _clip(s: Session, cid: str) -> Clip:
    c = s.get(Clip, cid)
    if not c:
        raise HTTPException(404, "clip not found")
    return c


def _next_pos(s: Session, pid: str) -> int:
    return (s.scalar(select(func.max(Clip.position)).where(Clip.project_id == pid)) or 0) + 1


def _event(c: Clip, kind: str = "clip.updated") -> None:
    publish(kind, clip_id=c.id, project_id=c.project_id)


def clip_name(h: Highlight) -> str:
    """Short human name: the quote, or the first spoken words of the moment."""
    text = (h.quote or "").strip()
    if not text:
        segs, _ = load_transcript(h.project_id)
        words = [w.word.strip() for sg in segs if sg.end > h.start and sg.start < h.end for w in sg.words if w.end > h.start]
        text = " ".join(words[:7])
    text = text.strip().strip('"').rstrip(",;:")
    if len(text) > 48:
        text = text[:46].rsplit(" ", 1)[0] + "…"
    return f"{h.category} — {text}" if text else f"{h.category} moment"


def clip_from_highlight(s: Session, h: Highlight) -> Clip:
    existing = s.scalars(select(Clip).where(Clip.highlight_id == h.id)).first()
    if existing:
        return existing
    c = Clip(project_id=h.project_id, highlight_id=h.id, name=clip_name(h), start=h.start, end=h.end,
             position=_next_pos(s, h.project_id), category=h.category, score=h.score, reason=h.reason)
    h.status = "accepted"
    s.add(c)
    s.flush()
    return c


# ---------------------------------------------------------------------------------- highlights

class HighlightPatch(BaseModel):
    status: str | None = Field(None, pattern="^(suggested|accepted|rejected)$")
    favorite: bool | None = None
    tags: list[str] | None = None


@router.patch("/highlights/{hid}")
def update_highlight(hid: str, body: HighlightPatch, s: Session = Depends(get_db)) -> dict:
    h = s.get(Highlight, hid)
    if not h:
        raise HTTPException(404)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(h, k, v)
    s.commit()
    return highlight_out(h)


@router.post("/highlights/{hid}/clip")
def highlight_to_clip(hid: str, s: Session = Depends(get_db)) -> dict:
    h = s.get(Highlight, hid)
    if not h:
        raise HTTPException(404)
    c = clip_from_highlight(s, h)
    s.commit()
    _event(c, "clip.created")
    return clip_out(c)


class TopN(BaseModel):
    n: int = Field(5, ge=1, le=100)
    min_score: float = 0


@router.post("/projects/{pid}/clips/from-top")
def clips_from_top(pid: str, body: TopN, s: Session = Depends(get_db)) -> list[dict]:
    hs = s.scalars(select(Highlight).where(Highlight.project_id == pid, Highlight.status != "rejected", Highlight.score >= body.min_score)
                   .order_by(Highlight.score.desc()).limit(body.n)).all()
    clips = [clip_from_highlight(s, h) for h in hs]
    s.commit()
    publish("clip.created", project_id=pid)
    return [clip_out(c) for c in clips]


# ---------------------------------------------------------------------------------------- clips

class ClipCreate(BaseModel):
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    name: str | None = None
    snap: bool = True


@router.post("/projects/{pid}/clips")
def create_clip(pid: str, body: ClipCreate, s: Session = Depends(get_db)) -> dict:
    p = s.get(Project, pid)
    if not p:
        raise HTTPException(404)
    start, end = body.start, min(body.end, p.duration or body.end)
    if end - start < 0.5:
        raise HTTPException(400, "clip too short")
    if body.snap:
        segs, _ = load_transcript(pid)
        start, end = BoundarySnapper(segs).snap(start, end, p.duration, tolerance=1.5, min_len=0.5, max_len=max(end - start + 5, 30))
    c = Clip(project_id=pid, name=body.name or f"Clip {_next_pos(s, pid)}", start=start, end=end, position=_next_pos(s, pid))
    s.add(c)
    s.commit()
    _event(c, "clip.created")
    return clip_out(c)


class ClipPatch(BaseModel):
    name: str | None = None
    start: float | None = Field(None, ge=0)
    end: float | None = Field(None, gt=0)
    favorite: bool | None = None
    tags: list[str] | None = None
    caption_overrides: dict[str, str] | None = None
    ai_content: dict | None = None
    studio: dict | None = None
    position: int | None = None


@router.patch("/clips/{cid}")
def update_clip(cid: str, body: ClipPatch, s: Session = Depends(get_db)) -> dict:
    c = _clip(s, cid)
    data = body.model_dump(exclude_unset=True)
    start, end = data.get("start", c.start), data.get("end", c.end)
    if end - start < 0.3:
        raise HTTPException(400, "clip must be at least 0.3 s")
    for k, v in data.items():
        setattr(c, k, v)
    s.commit()
    _event(c)
    return clip_out(c)


@router.delete("/clips/{cid}")
def delete_clip(cid: str, s: Session = Depends(get_db)) -> dict:
    c = _clip(s, cid)
    if c.highlight_id:
        h = s.get(Highlight, c.highlight_id)
        if h:
            h.status = "suggested"
    s.delete(c)
    s.commit()
    publish("clip.deleted", clip_id=cid, project_id=c.project_id)
    return {"ok": True}


@router.post("/clips/{cid}/duplicate")
def duplicate_clip(cid: str, s: Session = Depends(get_db)) -> dict:
    c = _clip(s, cid)
    d = Clip(project_id=c.project_id, name=f"{c.name} (copy)", start=c.start, end=c.end, position=_next_pos(s, c.project_id),
             category=c.category, score=c.score, reason=c.reason, tags=list(c.tags or []), caption_overrides=dict(c.caption_overrides or {}),
             ai_content=dict(c.ai_content or {}), studio=dict(c.studio or {}))
    s.add(d)
    s.commit()
    _event(d, "clip.created")
    return clip_out(d)


class SplitBody(BaseModel):
    at: float


@router.post("/clips/{cid}/split")
def split_clip(cid: str, body: SplitBody, s: Session = Depends(get_db)) -> list[dict]:
    c = _clip(s, cid)
    if not c.start + 0.3 < body.at < c.end - 0.3:
        raise HTTPException(400, "split point must be inside the clip")
    second = Clip(project_id=c.project_id, name=f"{c.name} (2)", start=body.at, end=c.end, position=c.position + 1,
                  category=c.category, score=c.score, reason=c.reason, tags=list(c.tags or []))
    for other in s.scalars(select(Clip).where(Clip.project_id == c.project_id, Clip.position > c.position)):
        other.position += 1
    c.end = body.at
    c.name = c.name if c.name.endswith("(1)") else f"{c.name} (1)"
    c.caption_overrides = {}
    s.add(second)
    s.commit()
    _event(c)
    return [clip_out(c), clip_out(second)]


class MergeBody(BaseModel):
    ids: list[str] = Field(min_length=2)


@router.post("/clips/merge")
def merge_clips(body: MergeBody, s: Session = Depends(get_db)) -> dict:
    clips = [_clip(s, i) for i in body.ids]
    if len({c.project_id for c in clips}) != 1:
        raise HTTPException(400, "clips belong to different projects")
    clips.sort(key=lambda c: c.start)
    keep = clips[0]
    keep.end = max(c.end for c in clips)
    keep.score = max((c.score or 0) for c in clips)
    keep.name = f"{keep.name} + {len(clips) - 1}"
    keep.caption_overrides = {}
    for c in clips[1:]:
        s.delete(c)
    s.commit()
    _event(keep)
    return clip_out(keep)


@router.post("/clips/{cid}/snap")
def snap_clip(cid: str, s: Session = Depends(get_db)) -> dict:
    c = _clip(s, cid)
    p = s.get(Project, c.project_id)
    segs, _ = load_transcript(c.project_id)
    c.start, c.end = BoundarySnapper(segs).snap(c.start, c.end, p.duration, tolerance=3, min_len=1, max_len=max(c.end - c.start + 8, 30))
    s.commit()
    _event(c)
    return clip_out(c)


@router.get("/clips/{cid}/words")
def clip_caption_words(cid: str, s: Session = Depends(get_db)) -> dict:
    """Caption words for the editor: index, relative timing, original text, override."""
    c = _clip(s, cid)
    segs, lang = load_transcript(c.project_id)
    raw = clip_words(segs, c.start, c.end, None)
    ov = c.caption_overrides or {}
    return {"language": lang, "words": [{"i": i, "start": w.start, "end": w.end, "text": w.text, "override": ov.get(str(i))}
                                        for i, w in enumerate(raw)]}


class ContentBody(BaseModel):
    language: str | None = None


@router.post("/clips/{cid}/content")
def generate_content(cid: str, body: ContentBody | None = None, s: Session = Depends(get_db)) -> dict:
    c = _clip(s, cid)
    job = enqueue("content", project_id=c.project_id, clip_id=cid, payload={"language": body.language if body else None})
    return {"job_id": job.id}


class ThumbBody(BaseModel):
    text: str | None = None
    count: int = Field(3, ge=1, le=6)


@router.post("/clips/{cid}/thumbnails")
def make_thumbnails(cid: str, body: ThumbBody | None = None, s: Session = Depends(get_db)) -> dict:
    c = _clip(s, cid)
    job = enqueue("thumbnails", project_id=c.project_id, clip_id=cid, payload=(body.model_dump() if body else {}))
    return {"job_id": job.id}


_FRAMING_CACHE: dict[tuple, dict] = {}


@router.get("/clips/{cid}/framing")
def clip_framing(cid: str, aspect: str = "9:16", s: Session = Depends(get_db)) -> dict:
    """Face analysis for the Studio preview: auto facecam box + face-tracked crop path (same
    algorithm the renderer uses, sampled at 2 fps for speed)."""
    from pathlib import Path

    from ..export import reframe

    c = _clip(s, cid)
    p = s.get(Project, c.project_id)
    key = (p.id, round(c.start, 2), round(c.end, 2), aspect)
    if key in _FRAMING_CACHE:
        return _FRAMING_CACHE[key]
    dur = c.end - c.start
    faces = reframe.track_faces(Path(p.file_path), c.start, dur, fps=2.0 if dur < 90 else 1.0)
    ar = {"9:16": 9 / 16, "1:1": 1.0, "16:9": 16 / 9}.get(aspect, 9 / 16)
    crop_frac = min(1.0, (p.height * ar) / max(1, p.width))
    path = reframe.camera_path(faces, dur, crop_frac, rate=4) if faces else []
    box = reframe.facecam_box(faces)
    out = {"facecam": list(box) if box else None, "path": [[round(t, 2), round(x, 4)] for t, x in path], "crop_frac": crop_frac,
           "faces": len(faces)}
    if len(_FRAMING_CACHE) > 200:
        _FRAMING_CACHE.clear()
    _FRAMING_CACHE[key] = out
    return out
