"""Visual signal: scene cuts (PySceneDetect ContentDetector) and motion energy.

FFmpeg decodes a tiny low-fps BGR stream (default 2 fps, 160 px wide) which is fed frame by frame
into PySceneDetect, so a 10-hour VOD is analysed in minutes without a full-resolution decode pass.
"""
from __future__ import annotations

import subprocess

import numpy as np
from scipy.ndimage import uniform_filter1d

from ..media.ffmpeg import FFMPEG, hwaccel_decode_args
from .base import HZ, AnalysisContext, ProgressFn, SignalDetector, SignalEvent, SignalResult, n_samples, resample_to, spike_score

W, H = 160, 90


class VisualDetector(SignalDetector):
    name = "visual"
    label = "Visual"
    version = "2"
    default_weight = 0.5
    description = "Scene changes, sudden motion and on-screen events"

    def available(self, ctx: AnalysisContext) -> bool:
        return bool(ctx.media_path and ctx.media_path.exists() and ctx.settings.get("has_video", True))

    def analyze(self, ctx: AnalysisContext, progress: ProgressFn) -> SignalResult:
        from scenedetect import ContentDetector, FrameTimecode

        fps = float(ctx.settings.get("visual_fps", 2.0))
        cmd = [FFMPEG, "-v", "error", *hwaccel_decode_args(), "-i", str(ctx.media_path), "-an", "-sn",
               "-vf", f"fps={fps},scale={W}:{H}:flags=fast_bilinear", "-f", "rawvideo", "-pix_fmt", "bgr24", "pipe:1"]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=W * H * 3 * 16)
        detector = ContentDetector(threshold=27.0, min_scene_len=2)
        frame_bytes = W * H * 3
        motion: list[float] = []
        brightness: list[float] = []
        cuts: list[float] = []
        prev = None
        expected = max(1, int(ctx.duration * fps))
        i = 0
        assert proc.stdout is not None
        while True:
            buf = proc.stdout.read(frame_bytes)
            if len(buf) < frame_bytes:
                break
            frame = np.frombuffer(buf, np.uint8).reshape(H, W, 3)
            gray = frame.mean(axis=2)
            motion.append(float(np.mean(np.abs(gray - prev))) if prev is not None else 0.0)
            brightness.append(float(gray.mean()))
            prev = gray
            for tc in detector.process_frame(FrameTimecode(i, fps=fps), frame):
                cuts.append(tc.seconds if hasattr(tc, "seconds") else tc.get_seconds())
            i += 1
            if i % 500 == 0:
                progress(min(0.99, i / expected), f"visual {i / fps / 60:.0f} min")
        proc.wait()

        n = n_samples(ctx.duration)
        if i == 0:
            return SignalResult(self.name, np.zeros(n, np.float32), meta={"frames": 0})
        mot = resample_to(np.asarray(motion, np.float32), max(1, int(round(i / fps * HZ))))
        mot = np.pad(mot, (0, max(0, n - len(mot))))[:n]
        bri = resample_to(np.asarray(brightness, np.float32), len(mot))
        cut_arr = np.zeros(n, np.float32)
        for c in cuts:
            k = int(c * HZ)
            if 0 <= k < n:
                cut_arr[k] = 1.0
        cut_density = uniform_filter1d(cut_arr, size=10 * HZ) * 10 * HZ  # cuts per 10 s

        motion_s = spike_score(mot, window_s=300, knee=0.6, scale=1.6)
        cuts_s = np.clip(spike_score(cut_density, window_s=600, knee=0.3, scale=1.0), 0, 1)
        flash = spike_score(np.abs(np.gradient(bri)), window_s=300, knee=1.5, scale=2.0)
        track = np.clip(0.6 * motion_s + 0.35 * cuts_s + 0.2 * flash, 0, 1)

        events = [SignalEvent(start=c, end=c + 0.5, strength=0.5, label="Scene cut", source="visual") for c in cuts[:2000]]
        progress(1.0, "visual done")
        return SignalResult(
            name=self.name,
            track=track.astype(np.float32),
            sub_tracks={"motion": motion_s.astype(np.float32), "cuts": cuts_s.astype(np.float32), "flash": flash.astype(np.float32)},
            events=events,
            meta={"frames": i, "scene_cuts": len(cuts), "cut_times": cuts[:5000]},
        )
