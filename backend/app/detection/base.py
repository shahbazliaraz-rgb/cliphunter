"""Core types shared by every detection signal.

Every detector turns a stream into a fixed-rate *track* (``HZ`` samples per second, values 0..1)
plus optional sub-tracks and discrete events. The fusion step only ever sees these types, so a new
signal is one new ``SignalDetector`` subclass registered in ``registry.py``.
"""
from __future__ import annotations

import json
import math
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable

import numpy as np

HZ = 2  # analysis resolution: samples per second

CATEGORIES = ("Funny", "Hype", "Rage", "Wholesome", "Clutch", "Fail", "Story")

ProgressFn = Callable[[float, str], None]


def n_samples(duration: float) -> int:
    return max(1, int(math.ceil(duration * HZ)))


def t2i(t: float) -> int:
    return int(round(t * HZ))


@dataclass
class Word:
    start: float
    end: float
    word: str
    prob: float = 1.0


@dataclass
class Segment:
    start: float
    end: float
    text: str
    words: list[Word] = field(default_factory=list)

    @staticmethod
    def from_dict(d: dict) -> "Segment":
        return Segment(
            start=float(d["start"]),
            end=float(d["end"]),
            text=d.get("text", ""),
            words=[Word(float(w["start"]), float(w["end"]), w["word"], float(w.get("prob", 1.0))) for w in d.get("words", [])],
        )

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class SignalEvent:
    start: float
    end: float
    strength: float  # 0..1
    label: str
    source: str
    category: str | None = None
    reason: str | None = None
    quote: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class SignalResult:
    name: str
    track: np.ndarray
    sub_tracks: dict[str, np.ndarray] = field(default_factory=dict)
    events: list[SignalEvent] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        arrays = {"track": self.track.astype(np.float32)}
        arrays.update({f"sub__{k}": v.astype(np.float32) for k, v in self.sub_tracks.items()})
        tmp = path.with_suffix(".tmp.npz")
        np.savez_compressed(tmp, **arrays)
        tmp.replace(path.with_suffix(".npz"))
        path.with_suffix(".json").write_text(
            json.dumps({"name": self.name, "events": [e.to_dict() for e in self.events], "meta": self.meta})
        )

    @staticmethod
    def load(path: Path) -> "SignalResult":
        npz = np.load(path.with_suffix(".npz"))
        info = json.loads(path.with_suffix(".json").read_text())
        subs = {k[5:]: npz[k] for k in npz.files if k.startswith("sub__")}
        return SignalResult(
            name=info["name"],
            track=npz["track"],
            sub_tracks=subs,
            events=[SignalEvent(**e) for e in info["events"]],
            meta=info.get("meta", {}),
        )

    @staticmethod
    def exists(path: Path) -> bool:
        return path.with_suffix(".npz").exists() and path.with_suffix(".json").exists()


@dataclass
class AnalysisContext:
    project_id: str
    duration: float
    work_dir: Path
    media_path: Path | None = None
    audio_path: Path | None = None  # 16 kHz mono wav
    chat_path: Path | None = None
    transcript: list[Segment] = field(default_factory=list)
    language: str | None = None
    fingerprint: str = ""
    settings: dict[str, Any] = field(default_factory=dict)


class SignalDetector(ABC):
    name: str = "signal"
    label: str = "Signal"
    version: str = "1"
    default_weight: float = 1.0
    description: str = ""

    @abstractmethod
    def available(self, ctx: AnalysisContext) -> bool: ...

    @abstractmethod
    def analyze(self, ctx: AnalysisContext, progress: ProgressFn) -> SignalResult: ...

    def cache_key(self, ctx: AnalysisContext) -> str:
        return f"{self.name}-v{self.version}-{ctx.fingerprint}"


# --------------------------------------------------------------------------------------------
# Signal-processing helpers
# --------------------------------------------------------------------------------------------

def resample_to(x: np.ndarray, length: int) -> np.ndarray:
    if len(x) == length:
        return x.astype(np.float32)
    if len(x) == 0:
        return np.zeros(length, np.float32)
    src = np.linspace(0.0, 1.0, num=len(x))
    dst = np.linspace(0.0, 1.0, num=length)
    return np.interp(dst, src, x).astype(np.float32)


def rolling_baseline(x: np.ndarray, window_s: float = 300.0) -> np.ndarray:
    """Slow-moving baseline (rolling median) so long-term level changes don't read as spikes."""
    from scipy.ndimage import median_filter

    if len(x) < 4:
        return np.full_like(x, np.median(x) if len(x) else 0.0)
    step = max(1, HZ * 5)  # compute on a 0.2 Hz grid, then interpolate
    coarse = x[: len(x) // step * step].reshape(-1, step).mean(axis=1) if len(x) >= step * 2 else x
    size = max(3, int(window_s * HZ / (step if len(x) >= step * 2 else 1)))
    base = median_filter(coarse, size=min(size, max(3, len(coarse))), mode="nearest")
    return resample_to(base, len(x))


def rolling_percentile(x: np.ndarray, q: float, window_s: float = 300.0) -> np.ndarray:
    """Rolling percentile that ignores NaNs (computed on a 0.2 Hz grid, then interpolated)."""
    x = np.asarray(x, dtype=np.float64)
    if len(x) == 0:
        return x
    valid = x[~np.isnan(x)]
    fallback = float(np.percentile(valid, q)) if len(valid) else 0.0
    step = HZ * 5
    m = int(np.ceil(len(x) / step))
    padded = np.pad(x, (0, m * step - len(x)), constant_values=np.nan).reshape(m, step)
    half = max(1, int(window_s / 5 / 2))
    out = np.empty(m)
    for i in range(m):
        block = padded[max(0, i - half): i + half + 1].ravel()
        block = block[~np.isnan(block)]
        out[i] = np.percentile(block, q) if len(block) >= 10 else fallback
    return resample_to(out, len(x)).astype(np.float64)


def spike_score(x: np.ndarray, window_s: float = 300.0, knee: float = 0.5, scale: float = 1.5) -> np.ndarray:
    """Robust "how unusual is this right now" score in 0..1.

    z = (x - local baseline) / global robust spread, mapped with a soft knee so ordinary
    fluctuation (z < knee) reads as 0 and strong outliers saturate toward 1.
    """
    x = np.asarray(x, dtype=np.float64)
    if len(x) == 0:
        return x.astype(np.float32)
    base = rolling_baseline(x, window_s)
    resid = x - base
    mad = np.median(np.abs(resid - np.median(resid))) * 1.4826
    spread = max(mad, np.std(resid) * 0.25, 1e-6)
    z = resid / spread
    return np.clip(1.0 - np.exp(-np.maximum(z - knee, 0.0) / scale), 0.0, 1.0).astype(np.float32)


def bump(length: int, start: float, end: float, strength: float, ramp_s: float = 1.5) -> np.ndarray:
    """A smooth plateau between start and end (seconds) with soft edges."""
    out = np.zeros(length, np.float32)
    a, b = max(0, t2i(start - ramp_s)), min(length, t2i(end + ramp_s) + 1)
    if b <= a:
        return out
    t = np.arange(a, b) / HZ
    rise = np.clip((t - (start - ramp_s)) / max(ramp_s, 1e-3), 0, 1)
    fall = np.clip(((end + ramp_s) - t) / max(ramp_s, 1e-3), 0, 1)
    out[a:b] = strength * np.minimum(rise, fall)
    return out
