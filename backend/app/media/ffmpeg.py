"""FFmpeg / ffprobe helpers: probing, audio extraction, proxies, thumbnails, waveform peaks,
hardware encoder detection and progress-reporting runs."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path
from typing import Callable

import numpy as np

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"

BROWSER_VCODECS = {"h264", "vp8", "vp9", "av1"}
BROWSER_CONTAINERS = {"mov,mp4,m4a,3gp,3g2,mj2", "webm", "matroska,webm"}


class FFmpegError(RuntimeError):
    pass


def run(cmd: list[str], *, timeout: float | None = None) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        raise FFmpegError(f"{Path(cmd[0]).name} failed ({proc.returncode}): {proc.stderr[-2000:]}")
    return proc


def run_with_progress(cmd: list[str], duration: float, on_progress: Callable[[float], None] | None = None) -> None:
    """Run ffmpeg with ``-progress pipe:1`` and report 0..1 progress."""
    full = [cmd[0], "-hide_banner", "-nostats", "-progress", "pipe:1", *cmd[1:]]
    proc = subprocess.Popen(full, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    assert proc.stdout is not None
    for line in proc.stdout:
        if line.startswith("out_time_us=") or line.startswith("out_time_ms="):
            try:
                us = int(line.split("=", 1)[1].strip())
            except ValueError:
                continue
            if on_progress and duration > 0:
                on_progress(min(0.999, us / 1e6 / duration))
    _, err = proc.communicate()
    if proc.returncode != 0:
        raise FFmpegError(f"ffmpeg failed ({proc.returncode}): {err[-3000:]}")


def probe(path: Path) -> dict:
    out = run([FFPROBE, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)]).stdout
    info = json.loads(out)
    fmt = info.get("format", {})
    v = next((s for s in info.get("streams", []) if s.get("codec_type") == "video" and s.get("disposition", {}).get("attached_pic", 0) == 0), None)
    a = next((s for s in info.get("streams", []) if s.get("codec_type") == "audio"), None)
    fps = 0.0
    if v and v.get("avg_frame_rate") and v["avg_frame_rate"] != "0/0":
        num, den = v["avg_frame_rate"].split("/")
        fps = float(num) / float(den) if float(den) else 0.0
    duration = float(fmt.get("duration") or (v or {}).get("duration") or (a or {}).get("duration") or 0.0)
    return {
        "duration": duration,
        "format_name": fmt.get("format_name", ""),
        "size_bytes": int(fmt.get("size") or path.stat().st_size),
        "has_video": v is not None,
        "has_audio": a is not None,
        "width": int(v["width"]) if v else 0,
        "height": int(v["height"]) if v else 0,
        "fps": round(fps, 3),
        "video_codec": v.get("codec_name") if v else None,
        "audio_codec": a.get("codec_name") if a else None,
    }


def fingerprint(path: Path) -> str:
    """Fast content fingerprint: size + first/last 8 MB. Identical files are never re-processed."""
    h = hashlib.sha256()
    size = path.stat().st_size
    h.update(str(size).encode())
    with path.open("rb") as f:
        h.update(f.read(8 << 20))
        if size > 16 << 20:
            f.seek(-(8 << 20), os.SEEK_END)
            h.update(f.read(8 << 20))
    return h.hexdigest()[:24]


def browser_playable(info: dict) -> bool:
    return info["video_codec"] in BROWSER_VCODECS and info["format_name"] in BROWSER_CONTAINERS and (info["audio_codec"] in (None, "aac", "mp3", "opus", "vorbis"))


def extract_audio(src: Path, dst: Path, duration: float, on_progress=None) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(".tmp.wav")
    run_with_progress([FFMPEG, "-y", "-i", str(src), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(tmp)], duration, on_progress)
    tmp.replace(dst)


def make_proxy(src: Path, dst: Path, duration: float, on_progress=None) -> None:
    """Browser-safe 540p H.264 proxy (only built when the original can't be played in <video>)."""
    enc = video_encoder_args(quality="proxy")
    tmp = dst.with_suffix(".tmp.mp4")
    run_with_progress([FFMPEG, "-y", *hwaccel_decode_args(), "-i", str(src), "-vf", "scale=-2:540", *enc,
                       "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(tmp)], duration, on_progress)
    tmp.replace(dst)


def poster(src: Path, dst: Path, t: float, width: int = 640) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    run([FFMPEG, "-y", "-ss", f"{max(0.0, t):.3f}", "-i", str(src), "-frames:v", "1", "-vf", f"scale={width}:-2", "-q:v", "3", str(dst)])


def sprite_sheet(src: Path, dst: Path, duration: float, count: int = 100, tile_w: int = 160, cols: int = 10) -> dict:
    """Timeline thumbnail sprite: ``count`` evenly spaced frames in a grid."""
    interval = max(duration / count, 0.5)
    rows = int(np.ceil(count / cols))
    run([FFMPEG, "-y", "-skip_frame", "nokey", "-i", str(src), "-vf",
         f"fps=1/{interval:.4f},scale={tile_w}:-2,tile={cols}x{rows}", "-frames:v", "1", "-vsync", "vfr", "-q:v", "5", str(dst)])
    return {"interval": interval, "count": count, "cols": cols, "rows": rows, "tile_w": tile_w}


def waveform_peaks(wav: Path, points_per_s: int = 10) -> list[float]:
    """Downsampled peak envelope (0..1) for the timeline waveform."""
    import soundfile as sf

    peaks: list[float] = []
    step = 16000 // points_per_s
    for block in sf.blocks(str(wav), blocksize=step * 600, dtype="float32", always_2d=False):
        nb = len(block) // step
        if nb == 0:
            continue
        peaks.extend(np.abs(block[: nb * step]).reshape(nb, step).max(axis=1).tolist())
    arr = np.asarray(peaks, np.float32)
    if len(arr) and arr.max() > 0:
        arr = np.sqrt(arr / np.percentile(arr, 99.5)).clip(0, 1)
    return [round(float(x), 3) for x in arr]


# ---------------------------------------------------------------------------------------------
# Hardware acceleration
# ---------------------------------------------------------------------------------------------

@lru_cache
def available_encoders() -> set[str]:
    try:
        out = run([FFMPEG, "-hide_banner", "-encoders"]).stdout
    except Exception:
        return set()
    return set(re.findall(r"^\s*V\S*\s+(\S+)", out, re.M))


def _encoder_works(name: str) -> bool:
    try:
        run([FFMPEG, "-hide_banner", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.2", "-frames:v", "3",
             "-c:v", name, "-f", "null", "-"], timeout=20)
        return True
    except Exception:
        return False


@lru_cache
def detect_encoder() -> str:
    """Pick the best working H.264 encoder: NVENC → QuickSync → VideoToolbox → libx264."""
    pref = os.environ.get("FFMPEG_HWACCEL", "auto").lower()
    candidates = {"nvenc": "h264_nvenc", "qsv": "h264_qsv", "videotoolbox": "h264_videotoolbox"}
    if pref == "none":
        return "libx264"
    order = [candidates[pref]] if pref in candidates else list(candidates.values())
    encs = available_encoders()
    for enc in order:
        if enc in encs and _encoder_works(enc):
            return enc
    return "libx264"


# peak bitrate caps — constant quality, but capped like the platforms' own upload guidance
# (noisy/grainy gameplay at CRF 20 can otherwise hit 15+ Mbps for no visible gain after re-encode)
MAXRATE = {"high": ("10M", "20M"), "proxy": ("2M", "4M"), "draft": ("4M", "8M")}


def video_encoder_args(quality: str = "high") -> list[str]:
    enc = detect_encoder()
    crf = {"high": 20, "proxy": 28, "draft": 30}[quality]
    maxrate, bufsize = MAXRATE[quality]
    cap = ["-maxrate", maxrate, "-bufsize", bufsize]
    if enc == "h264_nvenc":
        return ["-c:v", enc, "-preset", "p5" if quality == "high" else "p2", "-rc", "vbr", "-cq", str(crf + 1), "-b:v", "0", *cap, "-pix_fmt", "yuv420p"]
    if enc == "h264_qsv":
        return ["-c:v", enc, "-global_quality", str(crf + 2), *cap, "-pix_fmt", "nv12"]
    if enc == "h264_videotoolbox":
        return ["-c:v", enc, "-q:v", "65" if quality == "high" else "45", *cap, "-pix_fmt", "yuv420p"]
    return ["-c:v", "libx264", "-preset", "medium" if quality == "high" else "veryfast", "-crf", str(crf), *cap, "-pix_fmt", "yuv420p"]


def hwaccel_decode_args() -> list[str]:
    enc = detect_encoder()
    if enc == "h264_nvenc":
        return ["-hwaccel", "cuda"]
    if enc == "h264_qsv":
        return ["-hwaccel", "qsv"]
    if enc == "h264_videotoolbox":
        return ["-hwaccel", "videotoolbox"]
    return []
