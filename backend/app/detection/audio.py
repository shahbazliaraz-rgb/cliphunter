"""Audio signal: loudness spikes, sudden peaks, laughter, shouting/screaming and music drops.

Streams the 16 kHz mono WAV in blocks so a 10+ hour stream never sits in memory at once.
All per-frame features are computed at ``HZ`` and then scored against a rolling baseline.
"""
from __future__ import annotations

import numpy as np

from scipy.ndimage import uniform_filter1d

from .base import HZ, AnalysisContext, ProgressFn, SignalDetector, SignalEvent, SignalResult, n_samples, rolling_percentile, spike_score

SR = 16000
FRAME = SR // HZ  # samples per analysis frame
BLOCK_S = 120  # seconds per streamed block


def _events_from(track: np.ndarray, thr: float, label: str, category: str, min_s: float = 0.8) -> list[SignalEvent]:
    events: list[SignalEvent] = []
    on = track > thr
    i, n = 0, len(track)
    while i < n:
        if on[i]:
            j = i
            while j < n and on[j]:
                j += 1
            if (j - i) / HZ >= min_s:
                events.append(SignalEvent(start=i / HZ, end=j / HZ, strength=float(track[i:j].max()), label=label,
                                          source="audio", category=category))
            i = j
        else:
            i += 1
    return events


class AudioDetector(SignalDetector):
    name = "audio"
    label = "Audio"
    version = "4"
    default_weight = 1.0
    description = "Volume spikes, sudden peaks, laughter, screaming and music drops"

    def available(self, ctx: AnalysisContext) -> bool:
        return bool(ctx.audio_path and ctx.audio_path.exists())

    def analyze(self, ctx: AnalysisContext, progress: ProgressFn) -> SignalResult:
        import librosa
        import soundfile as sf

        info = sf.info(str(ctx.audio_path))
        total_frames = int(np.ceil(info.frames / FRAME))
        rms_db = np.zeros(total_frames, np.float32)
        crest = np.zeros(total_frames, np.float32)
        flux = np.zeros(total_frames, np.float32)
        centroid = np.zeros(total_frames, np.float32)
        bass = np.zeros(total_frames, np.float32)
        am_ratio = np.zeros(total_frames, np.float32)
        zcr = np.zeros(total_frames, np.float32)

        block = BLOCK_S * SR
        pos_frame = 0
        hop = 320  # 20 ms
        n_fft = 1024
        for bi, y in enumerate(sf.blocks(str(ctx.audio_path), blocksize=block, dtype="float32", always_2d=False)):
            if y.ndim > 1:
                y = y.mean(axis=1)
            nf = min(int(np.ceil(len(y) / FRAME)), total_frames - pos_frame)
            if nf <= 0:
                break
            y = y[: nf * FRAME]
            pad = nf * FRAME - len(y)
            if pad:
                y = np.pad(y, (0, pad))
            frames = y.reshape(nf, FRAME)
            r = np.sqrt(np.mean(frames ** 2, axis=1) + 1e-12)
            sl = slice(pos_frame, pos_frame + nf)
            rms_db[sl] = 20 * np.log10(r + 1e-9)
            crest[sl] = np.max(np.abs(frames), axis=1) / (r + 1e-6)
            zcr[sl] = np.mean(np.abs(np.diff(np.signbit(frames), axis=1)), axis=1)

            S = np.abs(librosa.stft(y, n_fft=n_fft, hop_length=hop, center=False)) + 1e-9
            per = FRAME // hop  # stft frames per analysis frame (25)
            m = S.shape[1] // per * per
            if m == 0:
                pos_frame += nf
                continue
            freqs = librosa.fft_frequencies(sr=SR, n_fft=n_fft)
            cent = (freqs[:, None] * S).sum(axis=0) / S.sum(axis=0)
            fl = np.sqrt(np.mean(np.maximum(0, np.diff(np.log(S), axis=1)) ** 2, axis=0))
            fl = np.concatenate([[0.0], fl])
            low = S[freqs < 150].sum(axis=0) / S.sum(axis=0)
            env = np.sqrt(np.mean(S ** 2, axis=0))
            k = min(nf, m // per)
            centroid[pos_frame:pos_frame + k] = cent[: k * per].reshape(k, per).mean(axis=1)
            flux[pos_frame:pos_frame + k] = fl[: k * per].reshape(k, per).max(axis=1)
            bass[pos_frame:pos_frame + k] = low[: k * per].reshape(k, per).mean(axis=1)

            # Laughter: *periodic* syllable bursts. Normalized autocorrelation of the 50 Hz envelope at
            # lags of 3.5-7 Hz over ~1.5 s windows. Laughter is far more regular (~0.6+) than speech (~0.3).
            env_rate = SR / hop  # 50 Hz
            win = int(1.5 * env_rate)
            lo_lag, hi_lag = int(env_rate / 7), int(env_rate / 3.5)
            env_n = env / (env.max() + 1e-9)
            for f in range(k):
                c = f * per + per // 2
                a, b = max(0, c - win // 2), min(len(env_n), c + win // 2)
                seg = env_n[a:b]
                if len(seg) < hi_lag * 2 or seg.mean() < 0.01:
                    continue
                seg = seg - seg.mean()
                r = np.correlate(seg, seg, "full")[len(seg) - 1:]
                am_ratio[pos_frame + f] = max(0.0, float(r[lo_lag:hi_lag + 1].max() / (r[0] + 1e-12)))
            pos_frame += nf
            progress(min(0.99, pos_frame / max(total_frames, 1)), f"audio {pos_frame / HZ / 60:.0f} min")

        n = n_samples(ctx.duration)
        fit = lambda a: np.pad(a, (0, max(0, n - len(a))))[:n]  # noqa: E731
        rms_db, crest, flux, centroid, bass, am_ratio, zcr = map(fit, (rms_db, crest, flux, centroid, bass, am_ratio, zcr))

        silence = rms_db < (np.percentile(rms_db, 10) + 3)
        # Loudness relative to the streamer's own *speaking* level (rolling 75th percentile of voiced frames),
        # so a quiet streamer's shout counts as much as a loud streamer's.
        voiced_mask = rms_db > (np.percentile(rms_db, 30) + 4)
        level = rolling_percentile(np.where(voiced_mask, rms_db, np.nan), 75, window_s=300)
        loud = np.clip((rms_db - level - 2.0) / 8.0, 0, 1) * voiced_mask
        peaks = spike_score(flux, knee=1.0, scale=2.0) * (~silence)
        crest_s = spike_score(crest, knee=1.0, scale=2.0) * (~silence)
        laugh_raw = np.clip((am_ratio - 0.38) / 0.3, 0, 1) * voiced_mask
        laughter = np.clip(uniform_filter1d(laugh_raw, size=2 * HZ) * 1.6, 0, 1)
        bright = spike_score(centroid, knee=0.3, scale=1.2)
        scream = np.clip(loud * (0.65 + 0.5 * bright), 0, 1) * (loud > 0.35)
        bass_jump = np.maximum(0, bass - np.convolve(bass, np.ones(8 * HZ) / (8 * HZ), mode="same"))
        music_drop = spike_score(bass_jump, knee=1.2, scale=1.5) * (loud > 0.15)

        track = np.clip(0.55 * loud + 0.15 * np.maximum(peaks, crest_s) + 0.6 * laughter + 0.25 * scream + 0.25 * music_drop, 0, 1)

        events = (_events_from(laughter, 0.5, "Laughter", "Funny", min_s=1.0)
                  + _events_from(scream, 0.6, "Shouting", "Hype")
                  + _events_from(music_drop, 0.6, "Music drop", "Hype", min_s=0.5))
        progress(1.0, "audio done")
        return SignalResult(
            name=self.name,
            track=track.astype(np.float32),
            sub_tracks={"loudness": loud, "peaks": np.maximum(peaks, crest_s), "laughter": laughter, "scream": scream,
                        "music_drop": music_drop, "rms_db": rms_db.astype(np.float32)},
            events=events,
            meta={"mean_db": float(np.mean(rms_db)), "p95_db": float(np.percentile(rms_db, 95))},
        )
