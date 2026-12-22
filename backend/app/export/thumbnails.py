"""Thumbnail generator: picks the best frames of a clip and renders text-overlay thumbnails.

Frame score = face presence/size + facial expression (MediaPipe FaceLandmarker blendshapes:
open mouth, smile, wide eyes, raised brows) + sharpness + colourfulness. The top frames (spread
across the clip) are rendered as 16:9 and 9:16 thumbnails with a bold title overlay.
"""
from __future__ import annotations

import logging
import subprocess
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from ..config import get_settings
from ..media.ffmpeg import FFMPEG
from . import reframe

log = logging.getLogger(__name__)

EXPRESSIVE = {"jawOpen": 1.0, "mouthSmileLeft": 0.5, "mouthSmileRight": 0.5, "eyeWideLeft": 0.4, "eyeWideRight": 0.4,
              "browInnerUp": 0.5, "mouthFunnel": 0.3, "browDownLeft": 0.25, "browDownRight": 0.25}


@lru_cache
def _landmarker():
    try:
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision

        model = get_settings().models_dir / "face_landmarker.task"
        if not model.exists():
            return None
        opts = vision.FaceLandmarkerOptions(base_options=BaseOptions(model_asset_path=str(model)),
                                            output_face_blendshapes=True, num_faces=1)
        return vision.FaceLandmarker.create_from_options(opts), mp
    except Exception as e:  # pragma: no cover
        log.warning("FaceLandmarker unavailable: %s", e)
        return None


@lru_cache
def font_path(bold: bool = True) -> str | None:
    for pattern in ("Inter:style=Black", "Inter:style=ExtraBold", "Montserrat:style=Black", "DejaVu Sans:style=Bold"):
        try:
            out = subprocess.run(["fc-match", "-f", "%{file}", pattern], capture_output=True, text=True, timeout=5).stdout
            if out and Path(out).exists():
                return out
        except Exception:
            continue
    return None


def _expression(frame: np.ndarray, face: tuple[float, float, float, float, float]) -> float:
    lm = _landmarker()
    if lm is None:
        return 0.0
    landmarker, mp = lm
    h, w = frame.shape[:2]
    cx, cy, fw, fh, _ = face
    size = int(max(fw * w, fh * h) * 2.2)
    x0, y0 = int(max(0, cx * w - size / 2)), int(max(0, cy * h - size / 2))
    crop = np.ascontiguousarray(frame[y0:y0 + size, x0:x0 + size])
    if crop.size == 0:
        return 0.0
    res = landmarker.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=crop))
    if not res.face_blendshapes:
        return 0.0
    scores = {c.category_name: c.score for c in res.face_blendshapes[0]}
    return float(min(1.0, sum(scores.get(k, 0.0) * wt for k, wt in EXPRESSIVE.items()) / 1.6))


def score_frame(frame: np.ndarray) -> dict:
    import cv2

    gray = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY)
    sharp = float(np.clip(cv2.Laplacian(gray, cv2.CV_64F).var() / 800.0, 0, 1))
    r, g, b = [frame[..., i].astype(np.float32) for i in range(3)]
    rg, yb = np.abs(r - g), np.abs(0.5 * (r + g) - b)
    color = float(np.clip((np.sqrt(rg.std() ** 2 + yb.std() ** 2) + 0.3 * np.sqrt(rg.mean() ** 2 + yb.mean() ** 2)) / 110.0, 0, 1))
    bright = float(gray.mean() / 255.0)
    exposure = 1.0 - min(1.0, abs(bright - 0.5) * 2.2)
    faces = reframe.detect_faces_rgb(frame)
    face_score, expr, best = 0.0, 0.0, None
    if faces:
        best = max(faces, key=lambda f: f[2] * f[3] * f[4])
        area = best[2] * best[3]
        face_score = float(np.clip(np.sqrt(area / 0.06), 0, 1)) * best[4]
        expr = _expression(frame, best)
    total = 0.38 * face_score + 0.3 * expr + 0.14 * sharp + 0.1 * color + 0.08 * exposure
    return {"score": round(total, 4), "face": round(face_score, 3), "expression": round(expr, 3), "sharp": round(sharp, 3),
            "color": round(color, 3), "face_box": best}


def pick_frames(src: Path, start: float, end: float, count: int = 3, samples: int = 24) -> list[dict]:
    dur = max(0.5, end - start)
    fps = samples / dur
    scored = []
    for t, frame in reframe.iter_frames(src, start, dur, fps, width=960):
        s = score_frame(frame)
        s["t"] = round(start + t, 3)
        scored.append(s)
    scored.sort(key=lambda s: -s["score"])
    chosen: list[dict] = []
    for s in scored:
        if all(abs(s["t"] - c["t"]) > dur / (count * 2) for c in chosen):
            chosen.append(s)
        if len(chosen) >= count:
            break
    return chosen


def _grab(src: Path, t: float) -> Image.Image:
    out = subprocess.run([FFMPEG, "-v", "error", "-ss", f"{t:.3f}", "-i", str(src), "-frames:v", "1", "-f", "image2pipe",
                          "-vcodec", "png", "pipe:1"], capture_output=True, check=True).stdout
    from io import BytesIO

    return Image.open(BytesIO(out)).convert("RGB")


def _fill(img: Image.Image, W: int, H: int, focus_x: float = 0.5, focus_y: float = 0.5, zoom: float = 1.0) -> Image.Image:
    scale = max(W / img.width, H / img.height) * zoom
    im = img.resize((int(img.width * scale + 0.5), int(img.height * scale + 0.5)), Image.LANCZOS)
    x = int(np.clip(focus_x * im.width - W / 2, 0, im.width - W))
    y = int(np.clip(focus_y * im.height - H / 2, 0, im.height - H))
    return im.crop((x, y, x + W, y + H))


def _wrap(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_w: int, max_lines: int) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if draw.textlength(trial, font=font) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1].rstrip(".,!?") + "…"
    return lines


def compose(img: Image.Image, text: str, W: int, H: int, face_box=None, accent=(255, 230, 0), vertical: bool = False) -> Image.Image:
    fx, fy = (face_box[0], face_box[1]) if face_box else (0.5, 0.45)
    zoom = float(np.clip(np.sqrt(0.05 / max(face_box[2] * face_box[3], 1e-4)), 1.0, 1.8)) if face_box else 1.0
    canvas = _fill(img, W, H, fx, fy, zoom)
    # subtle punch: contrast + saturation
    from PIL import ImageEnhance

    canvas = ImageEnhance.Color(ImageEnhance.Contrast(canvas).enhance(1.12)).enhance(1.18)
    grad = Image.new("L", (1, H))
    for y in range(H):
        v = (y / H) if not vertical else (1 - y / H)
        grad.putpixel((0, y), int(255 * max(0.0, v - 0.35) / 0.65 * 0.85))
    shade = Image.new("RGB", (W, H), (0, 0, 0))
    canvas = Image.composite(shade, canvas, grad.resize((W, H)))
    if not text:
        return canvas
    draw = ImageDraw.Draw(canvas)
    fp = font_path()
    size = int(H * (0.064 if vertical else 0.13))
    font = ImageFont.truetype(fp, size) if fp else ImageFont.load_default()
    lines = _wrap(draw, text.upper(), font, int(W * 0.88), 4 if vertical else 2)
    line_h = int(size * 1.08)
    total = line_h * len(lines)
    y = int(H * 0.1) if vertical else H - total - int(H * 0.08)
    stroke = max(3, size // 11)
    for i, line in enumerate(lines):
        x = int(W * 0.06) if not vertical else int((W - draw.textlength(line, font=font)) / 2)
        fill = accent if i == len(lines) - 1 else (255, 255, 255)
        # drop shadow
        sh = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        ImageDraw.Draw(sh).text((x + stroke, y + stroke * 1.5), line, font=font, fill=(0, 0, 0, 170))
        canvas.paste(sh.filter(ImageFilter.GaussianBlur(stroke)), (0, 0), sh.filter(ImageFilter.GaussianBlur(stroke)))
        draw.text((x, y), line, font=font, fill=fill, stroke_width=stroke, stroke_fill=(0, 0, 0))
        y += line_h
    return canvas


def generate_thumbnails(src: Path, start: float, end: float, text: str, out_dir: Path, count: int = 3) -> list[dict]:
    out_dir.mkdir(parents=True, exist_ok=True)
    picks = pick_frames(src, start, end, count=count)
    results = []
    for i, pk in enumerate(picks):
        frame = _grab(src, pk["t"])
        h_path, v_path = out_dir / f"thumb_{i}_16x9.jpg", out_dir / f"thumb_{i}_9x16.jpg"
        compose(frame, text, 1280, 720, pk["face_box"]).save(h_path, quality=90)
        compose(frame, text, 1080, 1920, pk["face_box"], vertical=True).save(v_path, quality=90)
        results.append({"t": pk["t"], "score": pk["score"], "face": pk["face"], "expression": pk["expression"],
                        "horizontal": str(h_path), "vertical": str(v_path)})
    return results
