"""Runs every available detector with on-disk caching, then fuses the results."""
from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Callable

import numpy as np

from .base import AnalysisContext, SignalResult
from .registry import get_detectors
from .scoring import Highlight, ScoringParams, find_highlights

log = logging.getLogger(__name__)


def signal_cache_dir(ctx: AnalysisContext) -> Path:
    return ctx.work_dir / "signals"


def run_signals(ctx: AnalysisContext, progress: Callable[[str, float, str], None] | None = None,
                force: bool = False, only: set[str] | None = None) -> dict[str, SignalResult]:
    """Run (or load cached) detectors. ``progress(signal_name, fraction, message)``."""
    results: dict[str, SignalResult] = {}
    cdir = signal_cache_dir(ctx)
    for det in get_detectors():
        if only and det.name not in only:
            continue
        if not det.available(ctx):
            log.info("signal %s unavailable for %s", det.name, ctx.project_id)
            continue
        path = cdir / det.cache_key(ctx)
        if not force and SignalResult.exists(path):
            results[det.name] = SignalResult.load(path)
            if progress:
                progress(det.name, 1.0, f"{det.label}: cached")
            continue
        t0 = time.time()
        cb = (lambda f, m, _n=det.name: progress(_n, f, m)) if progress else (lambda f, m: None)
        res = det.analyze(ctx, cb)
        res.meta["seconds"] = round(time.time() - t0, 2)
        res.save(path)
        results[det.name] = res
        log.info("signal %s done in %.1fs", det.name, time.time() - t0)
    return results


def load_cached_signals(ctx: AnalysisContext) -> dict[str, SignalResult]:
    results = {}
    cdir = signal_cache_dir(ctx)
    for det in get_detectors():
        if not det.available(ctx):
            continue
        path = cdir / det.cache_key(ctx)
        if SignalResult.exists(path):
            results[det.name] = SignalResult.load(path)
    return results


def score(ctx: AnalysisContext, results: dict[str, SignalResult], params: ScoringParams) -> tuple[list[Highlight], np.ndarray]:
    return find_highlights(results, ctx.duration, params, ctx.transcript)
