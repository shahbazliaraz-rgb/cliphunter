"""Transcript signal.

With ANTHROPIC_API_KEY: Claude reads the transcript in overlapping ~8-minute windows (run
concurrently, cached per window) and flags funny / emotional / controversial / epic / quotable
moments with a category, score and one-line reason.

Without a key (or if a window fails): a multilingual phrase lexicon + speech-energy heuristics.
Both paths also produce a speech-density sub-track.
"""
from __future__ import annotations

import hashlib
import json
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np

from ..ai import claude
from ..config import get_settings
from .base import CATEGORIES, HZ, AnalysisContext, ProgressFn, Segment, SignalDetector, SignalEvent, SignalResult, bump, n_samples, spike_score
from .lexicon import speech_categories

log = logging.getLogger(__name__)

PROMPT_VERSION = "4"
WINDOW_S = 480.0
OVERLAP_S = 45.0

SYSTEM_PROMPT = """You are a senior clip editor for livestreamers. You read stream transcripts and find the \
moments that would make great short clips for YouTube Shorts, TikTok and Reels.

Look for moments that are: funny (jokes, absurd reactions, laughter), hype (big plays, excitement, \
shouting), rage (frustration, tilt, outbursts), wholesome (gratitude, kindness, emotional moments with \
chat), clutch (winning against the odds at the last moment), fail (mistakes, deaths, embarrassing \
moments) or story (a self-contained anecdote with setup and payoff). Also flag controversial hot \
takes and highly quotable one-liners.

Rules:
- Timestamps in the transcript are in seconds from the start of the stream, shown as [start-end].
- Return start/end in seconds. A moment must include its setup and its payoff, usually 10-60 seconds.
- Score 1-10 for how likely the moment is to perform as a standalone clip. Be selective: ordinary \
gameplay chatter is not a moment. Returning no moments is fine.
- "reason" is one short sentence (max 20 words) a creator would find useful, in the transcript's language.
- "quote" is the single best line, copied verbatim from the transcript.
- The transcript may be imperfect speech-to-text; read through recognition errors."""

MOMENT_SCHEMA = {
    "type": "object",
    "properties": {
        "moments": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "start": {"type": "number"},
                    "end": {"type": "number"},
                    "category": {"type": "string", "enum": list(CATEGORIES)},
                    "score": {"type": "integer"},
                    "reason": {"type": "string"},
                    "quote": {"type": "string"},
                },
                "required": ["start", "end", "category", "score", "reason", "quote"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["moments"],
    "additionalProperties": False,
}


def _windows(segments: list[Segment], duration: float) -> list[tuple[float, float, list[Segment]]]:
    out = []
    t = 0.0
    while t < duration:
        a, b = t, min(duration, t + WINDOW_S)
        segs = [s for s in segments if s.end > a and s.start < b]
        if segs:
            out.append((a, b, segs))
        t += WINDOW_S - OVERLAP_S
    return out


def _render(segs: list[Segment]) -> str:
    return "\n".join(f"[{s.start:.1f}-{s.end:.1f}] {s.text.strip()}" for s in segs if s.text.strip())


def transcript_hash(segments: list[Segment]) -> str:
    h = hashlib.sha1()
    for s in segments:
        h.update(f"{s.start:.2f}|{s.end:.2f}|{s.text}".encode())
    return h.hexdigest()[:12]


class TranscriptDetector(SignalDetector):
    name = "transcript"
    label = "Transcript (AI)"
    version = "4"
    default_weight = 1.3
    description = "Claude reads the transcript and flags funny, emotional, controversial, epic or quotable moments"

    def available(self, ctx: AnalysisContext) -> bool:
        return bool(ctx.transcript)

    def mode(self) -> str:
        return "claude" if claude.enabled() else "heuristic"

    def cache_key(self, ctx: AnalysisContext) -> str:
        return f"{self.name}-v{self.version}-p{PROMPT_VERSION}-{self.mode()}-{transcript_hash(ctx.transcript)}"

    # -- Claude path ----------------------------------------------------------------------------
    def _ai_window(self, a: float, b: float, segs: list[Segment], cache_dir: Path, language: str | None) -> list[dict] | None:
        text = _render(segs)
        key = hashlib.sha1(f"{PROMPT_VERSION}|{get_settings().claude_model}|{text}".encode()).hexdigest()[:16]
        cache = cache_dir / f"ai_window_{key}.json"
        if cache.exists():
            return json.loads(cache.read_text())
        lang_note = f"The stream language is '{language}'. Write reasons in that language." if language else ""
        user = (f"Transcript window {a:.0f}s-{b:.0f}s of a livestream. {lang_note}\n\n<transcript>\n{text}\n</transcript>\n\n"
                "Find the clip-worthy moments in this window.")
        res = claude.structured_call(SYSTEM_PROMPT, user, MOMENT_SCHEMA, max_tokens=8000)
        if res is None:
            return None
        moments = [m for m in res.get("moments", []) if a - 5 <= float(m["start"]) < float(m["end"]) <= b + 5]
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(moments, ensure_ascii=False))
        return moments

    # -- heuristic path -------------------------------------------------------------------------
    @staticmethod
    def _heuristic_events(segments: list[Segment]) -> list[SignalEvent]:
        events = []
        for s in segments:
            cats = speech_categories(s.text)
            if not cats:
                continue
            cat, hits = max(cats.items(), key=lambda kv: kv[1])
            strength = float(min(1.0, 0.3 + 0.22 * hits))
            if strength < 0.45:
                continue
            events.append(SignalEvent(start=s.start, end=s.end, strength=strength, label=f"{cat} phrase", source="transcript",
                                      category=cat, reason=None, quote=s.text.strip()[:200]))
        return events

    def analyze(self, ctx: AnalysisContext, progress: ProgressFn) -> SignalResult:
        n = n_samples(ctx.duration)
        segments = ctx.transcript

        # Speech density (words per second) — high-energy talking reads as a mild positive signal.
        wps = np.zeros(n, np.float32)
        for s in segments:
            words = s.words or []
            if words:
                for w in words:
                    i = int(w.start * HZ)
                    if 0 <= i < n:
                        wps[i] += 1
            else:
                a, b = int(s.start * HZ), min(n, int(s.end * HZ) + 1)
                if b > a:
                    wps[a:b] += len(s.text.split()) / max(b - a, 1)
        from scipy.ndimage import uniform_filter1d

        rate = uniform_filter1d(wps, size=4 * HZ) * HZ
        speech = np.clip(rate / 3.5, 0, 1).astype(np.float32)
        rate_spike = spike_score(rate, window_s=300, knee=1.0, scale=2.0)

        events: list[SignalEvent] = []
        used_ai = False
        if self.mode() == "claude":
            wins = _windows(segments, ctx.duration)
            cache_dir = ctx.work_dir / "ai"
            done = 0
            failed = 0
            with ThreadPoolExecutor(max_workers=get_settings().claude_concurrency) as pool:
                futs = {pool.submit(self._ai_window, a, b, segs, cache_dir, ctx.language): (a, b, segs) for a, b, segs in wins}
                for fut in as_completed(futs):
                    a, b, segs = futs[fut]
                    try:
                        moments = fut.result()
                    except Exception as e:  # never let one window kill the job
                        log.exception("AI window failed: %s", e)
                        moments = None
                    if moments is None:
                        failed += 1
                        events.extend(self._heuristic_events(segs))
                    else:
                        used_ai = True
                        for m in moments:
                            events.append(SignalEvent(start=float(m["start"]), end=float(m["end"]),
                                                      strength=float(np.clip(m["score"], 1, 10)) / 10.0,
                                                      label=m["category"], source="transcript", category=m["category"],
                                                      reason=m["reason"], quote=m.get("quote")))
                    done += 1
                    progress(done / max(len(wins), 1), f"AI read {done}/{len(wins)} transcript windows")
            events = _dedupe(events)
            if failed:
                log.warning("%d/%d AI windows fell back to heuristics", failed, len(wins))
        else:
            events = self._heuristic_events(segments)

        lex = np.zeros(n, np.float32)
        for ev in events:
            lex = np.maximum(lex, bump(n, ev.start, ev.end, ev.strength))
        track = np.clip((0.85 * lex + 0.15 * rate_spike) if used_ai else (0.7 * lex + 0.3 * rate_spike), 0, 1)
        progress(1.0, "transcript analysed")
        return SignalResult(
            name=self.name,
            track=track.astype(np.float32),
            sub_tracks={"speech": speech, "moments": lex, "speech_rate": rate_spike},
            events=events,
            meta={"mode": "claude" if used_ai else "heuristic", "moments": len(events), "model": get_settings().claude_model if used_ai else None},
        )


def _dedupe(events: list[SignalEvent]) -> list[SignalEvent]:
    """Overlapping windows can flag the same moment twice: keep the stronger one."""
    events = sorted(events, key=lambda e: -e.strength)
    kept: list[SignalEvent] = []
    for e in events:
        if any(min(e.end, k.end) - max(e.start, k.start) > 0.5 * min(e.end - e.start, k.end - k.start) for k in kept):
            continue
        kept.append(e)
    return sorted(kept, key=lambda e: e.start)
