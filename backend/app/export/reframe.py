"""Face tracking for vertical reframing and facecam detection.

MediaPipe face detection (Tasks API, BlazeFace short-range) on frames decoded at a few fps; OpenCV
Haar cascade as a fallback when the MediaPipe model is unavailable. The raw detections drive a
"virtual camera operator": it holds still while the face stays inside a dead zone and eases toward
it when it leaves, so the crop never jitters.
"""
from __future__ import annotations

import logging
import subprocess
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

from ..config import get_settings
from ..media.ffmpeg import FFMPEG

log = logging.getLogger(__name__)
ANALYSIS_W = 960


@dataclass
class Face:
    t: float
    cx: float  # normalized 0..1
    cy: float
    w: float
    h: float
    score: float


@lru_cache
def _mp_detector():
    try:
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision

        model = get_settings().models_dir / "blaze_face_short_range.tflite"
        if not model.exists():
            return None
        opts = vision.FaceDetectorOptions(base_options=BaseOptions(model_asset_path=str(model)), min_detection_confidence=0.5)
        return vision.FaceDetector.create_from_options(opts), mp
    except Exception as e:  # pragma: no cover - depends on platform wheels
        log.warning("MediaPipe face detector unavailable (%s); using OpenCV fallback", e)
        return None


@lru_cache
def _haar():
    import cv2

    return cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")


def _tiles(w: int, h: int) -> list[tuple[int, int, int]]:
    """Square tiles (x, y, size) at two scales so small facecam faces still reach the detector's
    128 px input at a usable size: full-height squares, then half-height squares."""
    out = [(0, 0, 0)]  # (0,0,0) = whole frame
    for size in (h, h // 2):
        nx = max(1, int(np.ceil((w - size) / (size * 0.66))) + 1)
        ny = max(1, int(np.ceil((h - size) / (size * 0.66))) + 1)
        for iy in range(ny):
            for ix in range(nx):
                x = 0 if nx == 1 else int(round(ix * (w - size) / (nx - 1)))
                y = 0 if ny == 1 else int(round(iy * (h - size) / (ny - 1)))
                out.append((x, y, size))
    return out


def _nms(dets: list[tuple[float, float, float, float, float]]) -> list[tuple[float, float, float, float, float]]:
    kept: list[tuple[float, float, float, float, float]] = []
    for d in sorted(dets, key=lambda d: -d[4]):
        if all(abs(d[0] - k[0]) > (d[2] + k[2]) / 3 or abs(d[1] - k[1]) > (d[3] + k[3]) / 3 for k in kept):
            kept.append(d)
    return kept


def detect_faces_rgb(frame: np.ndarray) -> list[tuple[float, float, float, float, float]]:
    """Faces in an RGB frame as normalized (cx, cy, w, h, score)."""
    h, w = frame.shape[:2]
    det = _mp_detector()
    out = []
    if det is not None:
        detector, mp = det
        for tx, ty, size in _tiles(w, h):
            crop = frame if size == 0 else frame[ty:ty + size, tx:tx + size]
            ch, cw = crop.shape[:2]
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(crop))
            for d in detector.detect(image).detections:
                bb = d.bounding_box
                score = float(d.categories[0].score) if d.categories else 0.5
                out.append(((tx + bb.origin_x + bb.width / 2) / w, (ty + bb.origin_y + bb.height / 2) / h,
                            bb.width / w, bb.height / h, score))
        return _nms(out)
    import cv2

    gray = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY)
    for (x, y, fw, fh) in _haar().detectMultiScale(gray, scaleFactor=1.15, minNeighbors=6, minSize=(24, 24)):
        out.append(((x + fw / 2) / w, (y + fh / 2) / h, fw / w, fh / h, 0.6))
    return out


def iter_frames(video: Path, start: float, duration: float, fps: float, width: int = ANALYSIS_W):
    """Yield (t_rel, rgb_frame) decoded by ffmpeg."""
    import json

    probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                            "-of", "json", str(video)], capture_output=True, text=True)
    st = json.loads(probe.stdout or "{}").get("streams", [{}])[0]
    sw, sh = int(st.get("width", 16)), int(st.get("height", 9))
    height = int(round(width * sh / sw / 2) * 2)
    cmd = [FFMPEG, "-v", "error", "-ss", f"{start:.3f}", "-t", f"{duration:.3f}", "-i", str(video), "-an",
           "-vf", f"fps={fps},scale={width}:{height}", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    size = width * height * 3
    i = 0
    assert proc.stdout is not None
    while True:
        buf = proc.stdout.read(size)
        if len(buf) < size:
            break
        yield i / fps, np.frombuffer(buf, np.uint8).reshape(height, width, 3)
        i += 1
    proc.wait()


def track_faces(video: Path, start: float, duration: float, fps: float = 4.0) -> list[Face]:
    faces = []
    for t, frame in iter_frames(video, start, duration, fps):
        dets = detect_faces_rgb(frame)
        if dets:
            cx, cy, w, h, sc = max(dets, key=lambda d: d[2] * d[3] * d[4])  # largest confident face
            faces.append(Face(t, cx, cy, w, h, sc))
    return faces


def camera_path(faces: list[Face], duration: float, crop_frac: float, rate: float = 10.0,
                dead_zone: float = 0.18, ease: float = 0.12) -> list[tuple[float, float]]:
    """Smoothed horizontal crop *centre* (normalized 0..1) sampled at ``rate`` Hz.

    crop_frac: crop width as a fraction of the source width."""
    half = crop_frac / 2
    if not faces:
        return [(0.0, 0.5)]
    ts = np.array([f.t for f in faces])
    xs = np.array([f.cx for f in faces])
    n = max(1, int(duration * rate) + 1)
    grid = np.arange(n) / rate
    target = np.interp(grid, ts, xs)
    cam = np.empty(n)
    c = float(np.clip(target[0], half, 1 - half))
    for i in range(n):
        off = target[i] - c
        if abs(off) > dead_zone * crop_frac:
            c += off * ease
        c = float(np.clip(c, half, 1 - half))
        cam[i] = c
    # drop redundant keyframes
    keys = [(0.0, float(cam[0]))]
    for i in range(1, n):
        if abs(cam[i] - keys[-1][1]) > 0.0015:
            keys.append((float(grid[i]), float(cam[i])))
    return keys


def facecam_box(faces: list[Face]) -> tuple[float, float, float, float] | None:
    """A stable facecam rectangle (normalized x, y, w, h) from repeated face detections in one area."""
    if len(faces) < 3:
        return None
    cx, cy = np.median([f.cx for f in faces]), np.median([f.cy for f in faces])
    near = [f for f in faces if abs(f.cx - cx) < 0.08 and abs(f.cy - cy) < 0.08]
    if len(near) < max(3, 0.5 * len(faces)):
        return None
    fw, fh = np.median([f.w for f in near]), np.median([f.h for f in near])
    w, h = min(1.0, fw * 3.0), min(1.0, fh * 2.6)
    x, y = float(np.clip(cx - w / 2, 0, 1 - w)), float(np.clip(cy - h / 2.3, 0, 1 - h))
    return x, y, float(w), float(h)


def sendcmd_script(keys: list[tuple[float, float]], src_w: int, crop_w: int, target: str = "crop@rf") -> str:
    lines = []
    for t, c in keys:
        x = int(round(c * src_w - crop_w / 2))
        x = max(0, min(src_w - crop_w, x))
        lines.append(f"{t:.3f} {target} x {x};")
    return "\n".join(lines) + "\n"
