"""faster-whisper transcription with word timestamps, chunked and cached per chunk.

* GPU (CUDA, float16) when available, otherwise CPU int8.
* Long audio is split into ~10-minute chunks at the quietest point near each nominal boundary,
  so no word is cut between chunks. Each chunk's result is cached → a crash or retry resumes.
* Language: auto-detected once (on the first speech chunk) and then fixed, or forced (en/ru/az...).
"""
from __future__ import annotations

import json
import logging
import os
from functools import lru_cache
from pathlib import Path
from typing import Callable

import numpy as np

from ..config import get_settings
from ..detection.base import Segment, Word

# Plain HTTPS model downloads: behind a firewall the xet client retries silently for many minutes,
# while plain HTTP either works or fails fast. Set before huggingface_hub is imported.
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

log = logging.getLogger(__name__)
SR = 16000


class TranscriptionUnavailable(RuntimeError):
    pass


def _device() -> tuple[str, str]:
    s = get_settings()
    device = s.whisper_device
    if device == "auto":
        try:
            import ctranslate2

            device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
        except Exception:
            device = "cpu"
    compute = s.whisper_compute_type
    if compute == "auto":
        compute = "float16" if device == "cuda" else "int8"
    return device, compute


@lru_cache(maxsize=2)
def load_model(size: str):
    try:
        from faster_whisper import WhisperModel
    except ImportError as e:
        raise TranscriptionUnavailable("faster-whisper is not installed") from e
    device, compute = _device()
    root = str(get_settings().data_dir / "models")
    tries = [(device, compute, True), (device, compute, False)]  # a model that is already on disk needs no network
    if device == "cuda":  # CUDA libs missing, out of memory, ...
        tries += [("cpu", "int8", True), ("cpu", "int8", False)]
    err: Exception | None = None
    for dev, comp, local in tries:
        try:
            model = WhisperModel(size, device=dev, compute_type=comp, download_root=root, local_files_only=local)
            log.info("whisper %s loaded on %s/%s", size, dev, comp)
            return model
        except Exception as e:  # noqa: BLE001
            if not local:
                log.warning("whisper %s on %s failed: %s", size, dev, e)
            err = e
    raise TranscriptionUnavailable(f"could not load whisper model '{size}': {err}") from err


def _cut_points(wav: Path, duration: float, chunk_s: float) -> list[float]:
    """Chunk boundaries placed at the quietest 100 ms within ±5 s of each nominal boundary."""
    import soundfile as sf

    points = [0.0]
    t = chunk_s
    with sf.SoundFile(str(wav)) as f:
        while t < duration - 30:
            a = max(0.0, t - 5)
            f.seek(int(a * SR))
            y = f.read(int(10 * SR), dtype="float32")
            if y.ndim > 1:
                y = y.mean(axis=1)
            hop = SR // 10
            nb = len(y) // hop
            if nb:
                e = np.sqrt((y[: nb * hop].reshape(nb, hop) ** 2).mean(axis=1))
                t = a + int(np.argmin(e)) * 0.1 + 0.05
            points.append(t)
            t += chunk_s
    points.append(duration)
    return points


def transcribe(wav: Path, duration: float, cache_dir: Path, *, language: str | None = None,
               progress: Callable[[float, str], None] | None = None) -> tuple[list[Segment], str | None]:
    import soundfile as sf

    s = get_settings()
    cache_dir.mkdir(parents=True, exist_ok=True)
    points = _cut_points(wav, duration, float(s.whisper_chunk_s))
    meta_path = cache_dir / "meta.json"
    meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
    if meta.get("model") != s.whisper_model or meta.get("points") != [round(p, 2) for p in points] or meta.get("forced_language") != language:
        for p in cache_dir.glob("chunk_*.json"):
            p.unlink()
        meta = {"model": s.whisper_model, "points": [round(p, 2) for p in points], "forced_language": language, "language": language}
        meta_path.write_text(json.dumps(meta))

    lang = meta.get("language") or language
    model = None
    segments: list[Segment] = []
    n = len(points) - 1
    for i in range(n):
        a, b = points[i], points[i + 1]
        cp = cache_dir / f"chunk_{i:04d}.json"
        if cp.exists():
            data = json.loads(cp.read_text())
        else:
            if model is None:
                if progress:
                    progress(i / n, f"loading Whisper '{s.whisper_model}' (downloaded once on first use)")
                model = load_model(s.whisper_model)
            with sf.SoundFile(str(wav)) as f:
                f.seek(int(a * SR))
                audio = f.read(int((b - a) * SR), dtype="float32")
            if audio.ndim > 1:
                audio = audio.mean(axis=1)
            segs_iter, info = model.transcribe(
                audio, language=lang, word_timestamps=True, vad_filter=True, beam_size=5,
                condition_on_previous_text=False, vad_parameters={"min_silence_duration_ms": 500},
            )
            data = []
            for sg in segs_iter:
                words = [{"start": round(a + w.start, 3), "end": round(a + w.end, 3), "word": w.word.strip(), "prob": round(w.probability, 3)}
                         for w in (sg.words or []) if w.word.strip()]
                data.append({"start": round(a + sg.start, 3), "end": round(a + sg.end, 3), "text": sg.text.strip(), "words": words})
                if progress:  # segments are decoded lazily, so this advances in real time
                    done = min(b, a + sg.end)
                    progress((i + (done - a) / max(b - a, 1e-6)) / n, f"transcribed {done / 60:.0f}/{duration / 60:.0f} min")
            if lang is None and data:
                lang = info.language
                meta["language"] = lang
                meta_path.write_text(json.dumps(meta))
            cp.write_text(json.dumps(data, ensure_ascii=False))
        segments.extend(Segment.from_dict(d) for d in data)
        if progress:
            progress((i + 1) / n, f"transcribed {b / 60:.0f}/{duration / 60:.0f} min")
    return segments, lang
