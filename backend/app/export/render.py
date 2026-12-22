"""Clip renderer: builds one FFmpeg filter graph per export.

aspect (16:9 / 9:16 / 1:1) × layout (auto_reframe, facecam_top, split, blur_fill, fit, center_crop)
→ animated captions (ASS) → watermark → background music with sidechain ducking →
two-pass loudnorm to the target LUFS (default −14) → hardware encoder when available →
optional intro/outro concat.
"""
from __future__ import annotations

import json
import logging
import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from ..detection.base import Segment
from ..media.ffmpeg import FFMPEG, detect_encoder, probe, run, run_with_progress, video_encoder_args
from . import captions as cap
from . import reframe

log = logging.getLogger(__name__)

SIZES = {
    ("9:16", "high"): (1080, 1920), ("9:16", "draft"): (720, 1280),
    ("16:9", "high"): (1920, 1080), ("16:9", "draft"): (1280, 720),
    ("1:1", "high"): (1080, 1080), ("1:1", "draft"): (720, 720),
}
LAYOUTS = ["auto_reframe", "facecam_top", "split", "blur_fill", "fit", "center_crop"]
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}

DEFAULT_PRESET: dict[str, Any] = {
    "aspect": "9:16",
    "layout": "auto_reframe",
    "quality": "high",
    "fps": 30,
    "facecam": {"mode": "auto", "region": None},  # region: [x, y, w, h] normalized
    "captions": {"enabled": True, "style": "tiktok", "position": "bottom", "accent": None, "font": "Inter"},
    "watermark": {"asset_id": None, "position": "top-right", "opacity": 0.85, "scale": 0.16},
    "intro_asset_id": None,
    "outro_asset_id": None,
    "music": {"asset_id": None, "volume": 0.22, "duck": True},
    "loudness": {"enabled": True, "target": -14.0},
}


def merge_preset(p: dict | None) -> dict:
    out = json.loads(json.dumps(DEFAULT_PRESET))
    for k, v in (p or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k].update({kk: vv for kk, vv in v.items()})
        elif v is not None or k.endswith("_asset_id"):
            out[k] = v
    return out


@dataclass
class RenderResult:
    path: Path
    encoder: str
    duration: float
    size_bytes: int
    width: int
    height: int
    loudness: dict | None


def _even(x: float) -> int:
    return max(2, int(round(x / 2)) * 2)


def _video_chain(layout: str, src_w: int, src_h: int, W: int, H: int, tmp: Path, preset: dict, faces: list | None,
                 progress: Callable[[str, float], None]) -> str:
    """Filter chain from [0:v] to [vbase]."""
    src_ar, dst_ar = src_w / src_h, W / H
    fit = f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:black"

    if layout == "fit" or (layout in ("facecam_top", "split") and dst_ar >= 1.3):
        return f"[0:v]{fit},setsar=1[vbase]"

    if layout == "blur_fill":
        return (f"[0:v]split=2[bgsrc][fgsrc];"
                f"[bgsrc]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=25:4,eq=brightness=-0.07:saturation=1.15[bg];"
                f"[fgsrc]scale={W}:{H}:force_original_aspect_ratio=decrease[fg];"
                f"[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1[vbase]")

    if layout == "split":
        half = _even(H / 2)
        return (f"[0:v]split=2[l][r];"
                f"[l]crop=iw/2:ih:0:0,scale={W}:{half}:force_original_aspect_ratio=increase,crop={W}:{half}[top];"
                f"[r]crop=iw/2:ih:iw/2:0,scale={W}:{H - half}:force_original_aspect_ratio=increase,crop={W}:{H - half}[bot];"
                f"[top][bot]vstack=inputs=2,setsar=1[vbase]")

    if layout == "facecam_top":
        region = (preset.get("facecam") or {}).get("region")
        if not region and faces:
            region = reframe.facecam_box(faces)
        if not region:
            region = [0.0, 0.0, 0.3, 0.32]
        fx, fy, fw, fh = region
        top_h = _even(H * (0.38 if dst_ar < 0.8 else 0.34))
        cx, cy, cw, ch = (_even(fx * src_w), _even(fy * src_h), _even(fw * src_w), _even(fh * src_h))
        cw, ch = min(cw, src_w - cx), min(ch, src_h - cy)
        return (f"[0:v]split=2[fc][gp];"
                f"[fc]crop={cw}:{ch}:{cx}:{cy},scale={W}:{top_h}:force_original_aspect_ratio=increase,crop={W}:{top_h}[top];"
                f"[gp]scale={W}:{H - top_h}:force_original_aspect_ratio=increase,crop={W}:{H - top_h}[bot];"
                f"[top][bot]vstack=inputs=2,setsar=1[vbase]")

    # auto_reframe / center_crop
    if src_ar > dst_ar:  # crop width
        crop_w, crop_h = _even(src_h * dst_ar), _even(src_h)
        if layout == "auto_reframe" and faces:
            keys = reframe.camera_path(faces, float(preset.get("_duration", 60)), crop_w / src_w)
            script = tmp / "reframe.cmd"
            script.write_text(reframe.sendcmd_script(keys, src_w, crop_w))
            x0 = max(0, min(src_w - crop_w, int(round(keys[0][1] * src_w - crop_w / 2))))
            return f"[0:v]sendcmd=f='{script.as_posix()}',crop@rf=w={crop_w}:h={crop_h}:x={x0}:y=0,scale={W}:{H},setsar=1[vbase]"
        return f"[0:v]crop={crop_w}:{crop_h}:(iw-{crop_w})/2:0,scale={W}:{H},setsar=1[vbase]"
    crop_w, crop_h = _even(src_w), _even(src_w / dst_ar)
    return f"[0:v]crop={crop_w}:{crop_h}:0:(ih-{crop_h})/2,scale={W}:{H},setsar=1[vbase]"


def _overlay_xy(position: str, margin: int) -> str:
    return {
        "top-left": f"{margin}:{margin}", "top-right": f"W-w-{margin}:{margin}",
        "bottom-left": f"{margin}:H-h-{margin}", "bottom-right": f"W-w-{margin}:H-h-{margin}",
        "center": "(W-w)/2:(H-h)/2",
    }.get(position, f"W-w-{margin}:{margin}")


def _audio_chain(dur: float, music_idx: int | None, music: dict, loud_filter: str | None) -> str:
    fade_out = max(0.0, dur - 0.08)
    parts = [f"[0:a]aresample=48000,aformat=channel_layouts=stereo,afade=t=in:d=0.04,afade=t=out:st={fade_out:.3f}:d=0.08[voice]"]
    last = "voice"
    if music_idx is not None:
        vol = float(music.get("volume", 0.22))
        parts.append(f"[{music_idx}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{dur:.3f},asetpts=N/SR/TB,"
                     f"volume={vol:.3f},afade=t=in:d=0.8,afade=t=out:st={max(0.0, dur - 1.5):.3f}:d=1.5[mus]")
        if music.get("duck", True):
            parts.append("[voice]asplit=2[vo][sc]")
            parts.append("[mus][sc]sidechaincompress=threshold=0.02:ratio=12:attack=15:release=350:makeup=1[duck]")
            parts.append("[vo][duck]amix=inputs=2:duration=first:normalize=0[mix]")
        else:
            parts.append("[voice][mus]amix=inputs=2:duration=first:normalize=0[mix]")
        last = "mix"
    if loud_filter:
        parts.append(f"[{last}]{loud_filter},aresample=48000[aout]")
    else:
        parts.append(f"[{last}]anull[aout]")
    return ";".join(parts)


def _measure_loudness(inputs: list[str], audio_graph: str, target: float) -> dict | None:
    graph = audio_graph.replace("[aout]", "[pre]") + f";[pre]loudnorm=I={target}:TP=-1.0:LRA=11:print_format=json[aout]"
    try:
        proc = run([FFMPEG, "-hide_banner", "-nostats", *inputs, "-filter_complex", graph, "-map", "[aout]", "-vn", "-f", "null", "-"])
    except Exception as e:
        log.warning("loudness measurement failed: %s", e)
        return None
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", proc.stderr, re.S)
    return json.loads(m.group(0)) if m else None


def render_clip(src: Path, start: float, end: float, preset_in: dict, segments: list[Segment], out_path: Path,
                assets: dict[str, Path], caption_overrides: dict | None = None,
                progress: Callable[[str, float], None] | None = None) -> RenderResult:
    progress = progress or (lambda s, f: None)
    preset = merge_preset(preset_in)
    dur = round(end - start, 3)
    preset["_duration"] = dur
    info = probe(src)
    if not info["has_video"]:
        raise RuntimeError("source has no video")
    W, H = SIZES.get((preset["aspect"], preset.get("quality", "high")), (1080, 1920))
    fps = int(preset.get("fps") or 30)
    layout = preset["layout"] if preset["layout"] in LAYOUTS else "auto_reframe"
    tmp = Path(tempfile.mkdtemp(prefix="render_"))
    try:
        faces = None
        if layout in ("auto_reframe", "facecam_top") and W / H < info["width"] / info["height"]:
            progress("tracking faces", 0.02)
            try:
                faces = reframe.track_faces(src, start, dur, fps=4.0)
            except Exception as e:
                log.warning("face tracking failed: %s", e)
                faces = []

        inputs = ["-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", str(src)]
        idx = 1
        music_idx = wm_idx = None
        music = preset.get("music") or {}
        if music.get("asset_id") and music["asset_id"] in assets:
            inputs += ["-stream_loop", "-1", "-i", str(assets[music["asset_id"]])]
            music_idx, idx = idx, idx + 1
        wm = preset.get("watermark") or {}
        if wm.get("asset_id") and wm["asset_id"] in assets:
            inputs += ["-i", str(assets[wm["asset_id"]])]
            wm_idx, idx = idx, idx + 1

        vgraph = _video_chain(layout, info["width"], info["height"], W, H, tmp, preset, faces, progress)
        last = "vbase"
        cps = preset.get("captions") or {}
        if cps.get("enabled") and segments:
            words = cap.clip_words(segments, start, end, caption_overrides)
            if words:
                ass = tmp / "captions.ass"
                ass.write_text(cap.build_ass(words, W, H, cps.get("style", "tiktok"), cps.get("position", "bottom"),
                                             cps.get("font") or "Inter", cps.get("accent")), encoding="utf-8")
                vgraph += f";[{last}]ass='{ass.as_posix()}'[vcap]"
                last = "vcap"
        if wm_idx is not None:
            scale = float(wm.get("scale", 0.16))
            op = float(wm.get("opacity", 0.85))
            vgraph += (f";[{wm_idx}:v]scale={_even(W * scale)}:-2,format=rgba,colorchannelmixer=aa={op:.2f}[wm]"
                       f";[{last}][wm]overlay={_overlay_xy(wm.get('position', 'top-right'), int(W * 0.035))}[vwm]")
            last = "vwm"
        vgraph += f";[{last}]fps={fps},format=yuv420p[vout]"

        loud = preset.get("loudness") or {}
        loud_filter, measured = None, None
        if loud.get("enabled", True):
            target = float(loud.get("target", -14.0))
            progress("measuring loudness", 0.08)
            measured = _measure_loudness(inputs, _audio_chain(dur, music_idx, music, None), target)
            if measured:
                loud_filter = (f"loudnorm=I={target}:TP=-1.0:LRA=11:measured_I={measured['input_i']}:measured_TP={measured['input_tp']}"
                               f":measured_LRA={measured['input_lra']}:measured_thresh={measured['input_thresh']}"
                               f":offset={measured['target_offset']}:linear=true")
            else:
                loud_filter = f"loudnorm=I={target}:TP=-1.0:LRA=11"
        agraph = _audio_chain(dur, music_idx, music, loud_filter) if info["has_audio"] else None

        main = tmp / "main.mp4"
        graph = vgraph + (";" + agraph if agraph else "")
        cmd = [FFMPEG, "-y", *inputs, "-filter_complex", graph, "-map", "[vout]"]
        if agraph:
            cmd += ["-map", "[aout]", "-c:a", "aac", "-b:a", "192k", "-ar", "48000"]
        cmd += [*video_encoder_args(preset.get("quality", "high")), "-r", str(fps), "-movflags", "+faststart", "-t", f"{dur:.3f}", str(main)]
        progress("encoding", 0.12)
        run_with_progress(cmd, dur, lambda f: progress("encoding", 0.12 + 0.78 * f))

        intro = assets.get(preset.get("intro_asset_id") or "")
        outro = assets.get(preset.get("outro_asset_id") or "")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        if intro or outro:
            progress("adding intro/outro", 0.92)
            _concat([p for p in (intro, main, outro) if p], out_path, W, H, fps, preset.get("quality", "high"))
        else:
            shutil.move(str(main), out_path)
        final = probe(out_path)
        progress("done", 1.0)
        return RenderResult(out_path, detect_encoder(), final["duration"], out_path.stat().st_size, W, H, measured)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _concat(parts: list[Path], out: Path, W: int, H: int, fps: int, quality: str) -> None:
    inputs, filters, labels = [], [], []
    k = 0
    for p in parts:
        info = probe(p) if p.suffix.lower() not in IMAGE_EXT else {"has_audio": False, "duration": 2.5}
        if p.suffix.lower() in IMAGE_EXT:
            inputs += ["-loop", "1", "-t", "2.5", "-i", str(p)]
        else:
            inputs += ["-i", str(p)]
        vi = k
        k += 1
        if info["has_audio"]:
            a_label = f"[{vi}:a]"
        else:
            inputs += ["-f", "lavfi", "-t", f"{info['duration']:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
            a_label = f"[{k}:a]"
            k += 1
        filters.append(f"[{vi}:v]scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:black,"
                       f"setsar=1,fps={fps},format=yuv420p[v{len(labels)}]")
        filters.append(f"{a_label}aresample=48000,aformat=channel_layouts=stereo[a{len(labels)}]")
        labels.append(f"[v{len(labels)}][a{len(labels)}]")
    graph = ";".join(filters) + ";" + "".join(labels) + f"concat=n={len(labels)}:v=1:a=1[v][a]"
    total = sum((probe(p)["duration"] if p.suffix.lower() not in IMAGE_EXT else 2.5) for p in parts)
    run_with_progress([FFMPEG, "-y", *inputs, "-filter_complex", graph, "-map", "[v]", "-map", "[a]",
                       *video_encoder_args(quality), "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out)], total)
