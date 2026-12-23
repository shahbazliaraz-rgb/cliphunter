"""Signal fusion → hype curve → ranked highlights.

Pure numpy; re-scoring with new weights takes milliseconds because signal tracks are cached.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.signal import find_peaks

from .base import CATEGORIES, HZ, Segment, SignalResult, n_samples, resample_to, t2i
from .boundaries import BoundarySnapper

DEFAULT_WEIGHTS: dict[str, float] = {"audio": 1.0, "chat": 1.2, "transcript": 1.3, "visual": 0.5}

SUBTRACK_CATEGORY: dict[str, str] = {
    "audio.laughter": "Funny",
    "audio.scream": "Hype",
    "audio.music_drop": "Hype",
    "chat.emote_funny": "Funny",
    "chat.emote_hype": "Hype",
    "chat.emote_clutch": "Clutch",
    "chat.emote_fail": "Fail",
    "chat.emote_rage": "Rage",
    "chat.emote_wholesome": "Wholesome",
    "visual.motion": "Hype",
}

SIGNAL_PHRASES = {
    "audio": "audio spiked",
    "audio.laughter": "laughter",
    "audio.scream": "shouting",
    "audio.music_drop": "a music drop",
    "audio.loudness": "a volume spike",
    "chat": "chat exploded",
    "chat.clip_requests": "viewers asked to clip it",
    "visual": "the scene changed fast",
    "visual.motion": "on-screen action",
    "visual.cuts": "rapid scene cuts",
    "transcript": "the dialogue stood out",
}


@dataclass
class ScoringParams:
    weights: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_WEIGHTS))
    min_len: float = 12.0
    max_len: float = 60.0
    pre_roll: float = 3.0
    post_roll: float = 2.0
    max_highlights: int = 40
    min_score: float = 0.2  # minimum peak height on the 0..1 hype curve
    min_gap: float = 8.0
    smoothing: float = 2.0  # seconds (gaussian sigma)
    drop: float = 0.4  # window grows while hype > peak * (1 - drop)
    snap_tolerance: float = 4.0
    agreement_bonus: float = 0.5

    @staticmethod
    def from_dict(d: dict[str, Any] | None) -> "ScoringParams":
        p = ScoringParams()
        if not d:
            return p
        for k, v in d.items():
            if k == "weights" and isinstance(v, dict):
                p.weights = {**p.weights, **{kk: float(vv) for kk, vv in v.items()}}
            elif hasattr(p, k) and v is not None:
                setattr(p, k, type(getattr(p, k))(v))
        return p

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Highlight:
    start: float
    end: float
    peak: float
    score: float  # 0..100
    category: str
    reason: str
    quote: str | None
    signals: dict[str, float]  # per-signal mean contribution in the window (0..1)
    rank: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def fuse(results: dict[str, SignalResult], weights: dict[str, float], duration: float, *, smoothing: float = 2.0,
         agreement_bonus: float = 0.5) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """Weighted mean over available signals (weights renormalized), smoothed, with a bonus where
    several independent signals agree."""
    n = n_samples(duration)
    tracks: dict[str, np.ndarray] = {}
    for name, res in results.items():
        w = float(weights.get(name, 0.0))
        if w <= 0 or res is None or not len(res.track):
            continue
        tracks[name] = resample_to(res.track, n)
    if not tracks:
        return np.zeros(n, np.float32), {}
    total_w = sum(weights[k] for k in tracks)
    hype = sum(weights[k] * t for k, t in tracks.items()) / total_w
    if len(tracks) > 1 and agreement_bonus > 0:
        active = sum((t > 0.3).astype(np.float32) for t in tracks.values()) / len(tracks)
        hype = hype * (1.0 - agreement_bonus / 2 + agreement_bonus * active)
    # Let one very strong signal still register (e.g. a huge chat spike while the streamer is muted).
    peak_any = np.max(np.stack(list(tracks.values())), axis=0)
    hype = 0.85 * hype + 0.15 * peak_any
    if smoothing > 0:
        hype = gaussian_filter1d(hype, sigma=smoothing * HZ, mode="nearest")
    return np.clip(hype, 0, 1).astype(np.float32), tracks


def _window_mean(x: np.ndarray, start: float, end: float) -> float:
    a, b = max(0, t2i(start)), min(len(x), max(t2i(end), t2i(start) + 1))
    return float(np.mean(x[a:b])) if b > a else 0.0


def _window_max(x: np.ndarray, start: float, end: float) -> float:
    a, b = max(0, t2i(start)), min(len(x), max(t2i(end), t2i(start) + 1))
    return float(np.max(x[a:b])) if b > a else 0.0


def classify(results: dict[str, SignalResult], start: float, end: float, n: int) -> tuple[str, str, str | None, dict[str, float]]:
    """Category vote + human-readable reason + best quote for a window."""
    votes: dict[str, float] = {c: 0.0 for c in CATEGORIES}
    sub_strength: dict[str, float] = {}
    ai_reason: str | None = None
    ai_quote: str | None = None
    best_ai = 0.0
    shout = 0.0  # loud voice alone can be joy or anger, so it is assigned after the other votes are in

    for name, res in results.items():
        for sub_name, sub in res.sub_tracks.items():
            key = f"{name}.{sub_name}"
            v = _window_max(resample_to(sub, n), start, end)
            sub_strength[key] = v
            cat = SUBTRACK_CATEGORY.get(key)
            if key == "audio.scream" and v > 0.15:
                shout += v
            elif cat and v > 0.15:
                votes[cat] += v
        for ev in res.events:
            overlap = min(end, ev.end) - max(start, ev.start)
            if overlap <= 0:
                continue
            frac = overlap / max(ev.end - ev.start, 1e-3)
            weight = ev.strength * min(1.0, frac + 0.3)
            if ev.label == "Shouting":
                shout += weight
            elif ev.category in votes:
                votes[ev.category] += weight * (2.5 if res.name == "transcript" else 1.0)
            if res.name == "transcript" and ev.reason and weight > best_ai:
                best_ai, ai_reason, ai_quote = weight, ev.reason, ev.quote

    # What was said and how chat reacted decide whether the shouting was hype or rage.
    said = {c: sum(ev.strength for ev in results["transcript"].events
                   if ev.category == c and min(end, ev.end) > max(start, ev.start)) if "transcript" in results else 0.0
            for c in ("Rage", "Hype", "Clutch")}
    anger = said["Rage"] + sub_strength.get("chat.emote_rage", 0.0)
    joy = said["Hype"] + said["Clutch"] + max(sub_strength.get("chat.emote_hype", 0.0), sub_strength.get("chat.emote_clutch", 0.0))
    votes["Rage" if anger > joy else "Hype"] += shout

    category = max(votes, key=lambda c: votes[c])
    if votes[category] <= 0.05:
        speechy = sub_strength.get("transcript.speech", 0.0)
        category = "Story" if speechy > 0.5 and sub_strength.get("audio.loudness", 0) < 0.3 else "Hype"

    if ai_reason:
        reason = ai_reason
    else:
        ranked = sorted(((k, v) for k, v in sub_strength.items() if k in SIGNAL_PHRASES and v > 0.35), key=lambda kv: -kv[1])
        parts = [SIGNAL_PHRASES[k] for k, _ in ranked[:3]]
        if not parts:
            parts = [SIGNAL_PHRASES[k] for k, v in sorted(((k, _window_mean(resample_to(r.track, n), start, end)) for k, r in results.items()), key=lambda kv: -kv[1])[:2] if k in SIGNAL_PHRASES]
        reason = (f"{category} moment: " + ", ".join(parts) + ".") if parts else f"{category} moment."
        reason = reason[0].upper() + reason[1:]
    return category, reason, ai_quote, votes


def find_highlights(results: dict[str, SignalResult], duration: float, params: ScoringParams,
                    transcript: list[Segment] | None = None) -> tuple[list[Highlight], np.ndarray]:
    hype, tracks = fuse(results, params.weights, duration, smoothing=params.smoothing, agreement_bonus=params.agreement_bonus)
    n = len(hype)
    if n < 4 or float(hype.max()) <= 0:
        return [], hype

    peaks, props = find_peaks(hype, height=params.min_score, prominence=0.04, distance=max(1, int(params.min_gap * HZ)))
    order = np.argsort(-props["peak_heights"]) if len(peaks) else []
    snapper = BoundarySnapper(transcript or [])
    chosen: list[Highlight] = []

    for idx in order:
        p = int(peaks[idx])
        height = float(hype[p])
        thr = height * (1.0 - params.drop)
        # Grow while above threshold, but stop at a valley so we never swallow a neighbouring peak.
        left, lmin = p, height
        while left > 0 and hype[left - 1] > thr and (p - left) / HZ < params.max_len * 0.7:
            if hype[left - 1] > lmin + 0.04:
                break
            left -= 1
            lmin = min(lmin, float(hype[left]))
        right, rmin = p, height
        while right < n - 1 and hype[right + 1] > thr and (right - left) / HZ < params.max_len:
            if hype[right + 1] > rmin + 0.04:
                break
            right += 1
            rmin = min(rmin, float(hype[right]))
        start = left / HZ - params.pre_roll
        end = right / HZ + params.post_roll
        if end - start < params.min_len:  # grow, favouring setup (60% before the peak)
            missing = params.min_len - (end - start)
            start -= missing * 0.6
            end += missing * 0.4
        start, end = max(0.0, start), min(duration, end)
        if end - start > params.max_len:
            peak_t = p / HZ
            start = max(start, peak_t - params.max_len * 0.6)
            end = min(end, start + params.max_len)

        start, end = snapper.snap(start, end, duration, tolerance=params.snap_tolerance,
                                  min_len=params.min_len, max_len=params.max_len, anchor=p / HZ)

        # Overlap with a stronger highlight: trim away from it (keeping our own peak), skip if too little is left.
        peak_t = p / HZ
        clash = False
        for h in chosen:
            if min(end, h.end) - max(start, h.start) <= 0:
                continue
            if h.start <= peak_t <= h.end:
                clash = True
                break
            if h.peak < peak_t:
                start = max(start, h.end)
            else:
                end = min(end, h.start)
        if clash or end - start < params.min_len * 0.6:
            continue
        s2, e2 = snapper.snap(start, end, duration, tolerance=params.snap_tolerance / 2,
                              min_len=params.min_len * 0.6, max_len=params.max_len, anchor=peak_t)
        if not any(min(e2, h.end) - max(s2, h.start) > 0.5 for h in chosen):
            start, end = s2, e2

        category, reason, quote, _ = classify(results, start, end, n)
        mean = _window_mean(hype, start, end)
        score = round(100.0 * min(1.0, 0.72 * height + 0.28 * mean) ** 0.85, 1)
        contributions = {k: round(_window_max(t, start, end), 3) for k, t in tracks.items()}
        chosen.append(Highlight(start=start, end=end, peak=round(p / HZ, 2), score=score, category=category,
                                reason=reason, quote=quote, signals=contributions))
        if len(chosen) >= params.max_highlights:
            break

    chosen.sort(key=lambda h: -h.score)
    for i, h in enumerate(chosen):
        h.rank = i + 1
    return chosen, hype


def density_per_hour(highlights: list[Highlight], duration: float) -> float:
    hours = max(duration / 3600.0, 1e-6)
    return len(highlights) / hours
