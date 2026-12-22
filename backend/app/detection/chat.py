"""Chat signal: message-rate spikes, emote spam by category, unique chatters and "clip it" requests.

Chat reacts a few seconds *after* the moment, so the track is shifted back by ``chat_delay``.
"""
from __future__ import annotations

import hashlib

import numpy as np
from scipy.ndimage import uniform_filter1d

from .base import HZ, AnalysisContext, ProgressFn, SignalDetector, SignalEvent, SignalResult, n_samples, spike_score
from .chatlog import load_normalized
from .lexicon import chat_categories, is_clip_request

CATS = ["Funny", "Hype", "Clutch", "Fail", "Rage", "Wholesome"]


class ChatDetector(SignalDetector):
    name = "chat"
    label = "Chat"
    version = "3"
    default_weight = 1.2
    description = "Message-rate spikes, emote spam (KEKW, LUL, Pog, W, F), 'clip it' requests"

    def available(self, ctx: AnalysisContext) -> bool:
        return bool(ctx.chat_path and ctx.chat_path.exists() and ctx.chat_path.stat().st_size > 0)

    def cache_key(self, ctx: AnalysisContext) -> str:
        h = hashlib.sha1(ctx.chat_path.read_bytes()).hexdigest()[:12] if ctx.chat_path else "none"
        delay = ctx.settings.get("chat_delay", 5.0)
        return f"{self.name}-v{self.version}-{h}-d{delay}"

    def analyze(self, ctx: AnalysisContext, progress: ProgressFn) -> SignalResult:
        msgs = load_normalized(ctx.chat_path)
        n = n_samples(ctx.duration)
        delay = float(ctx.settings.get("chat_delay", 5.0))
        count = np.zeros(n, np.float32)
        authors: list[set[str]] = [set() for _ in range(n)]
        cats = {c: np.zeros(n, np.float32) for c in CATS}
        clip_req = np.zeros(n, np.float32)

        for i, m in enumerate(msgs):
            idx = int((m["t"] - delay) * HZ)
            if not 0 <= idx < n:
                continue
            count[idx] += 1
            if m.get("user"):
                authors[idx].add(m["user"])
            for c, k in chat_categories(m.get("text", "")).items():
                cats[c][idx] += min(k, 3)
            if is_clip_request(m.get("text", "")):
                clip_req[idx] += 1
            if i % 20000 == 0:
                progress(i / max(len(msgs), 1) * 0.8, f"chat {i}/{len(msgs)} msgs")

        win = 5 * HZ  # 5 s smoothing window
        rate = uniform_filter1d(count, size=win) * HZ  # msgs per second
        uniq = uniform_filter1d(np.array([len(a) for a in authors], np.float32), size=win) * HZ
        rate_score = spike_score(np.log1p(rate), window_s=600, knee=0.6, scale=1.5)
        uniq_score = spike_score(np.log1p(uniq), window_s=600, knee=0.6, scale=1.5)

        subs: dict[str, np.ndarray] = {"rate": rate_score, "unique": uniq_score}
        for c in CATS:
            smoothed = uniform_filter1d(cats[c], size=win) * HZ
            share = smoothed / (rate + 0.5)  # share of chat reacting with this category
            subs[f"emote_{c.lower()}"] = np.clip(spike_score(smoothed, window_s=600, knee=0.5, scale=1.2) * 0.6 + share * 0.6, 0, 1).astype(np.float32)
        clip_s = np.clip(uniform_filter1d(clip_req, size=win * 2) * HZ * 2.5, 0, 1).astype(np.float32)
        subs["clip_requests"] = clip_s

        emote_max = np.max(np.stack([subs[f"emote_{c.lower()}"] for c in CATS]), axis=0)
        track = np.clip(0.55 * np.maximum(rate_score, uniq_score) + 0.3 * emote_max + 0.35 * clip_s, 0, 1)

        events: list[SignalEvent] = []
        on = clip_s > 0.5
        i = 0
        while i < n:
            if on[i]:
                j = i
                while j < n and on[j]:
                    j += 1
                events.append(SignalEvent(start=i / HZ, end=j / HZ, strength=float(clip_s[i:j].max()),
                                          label="Clip requests", source="chat", category=None))
                i = j
            else:
                i += 1

        baseline = float(np.median(rate[rate > 0])) if np.any(rate > 0) else 0.0
        progress(1.0, "chat done")
        return SignalResult(
            name=self.name,
            track=track.astype(np.float32),
            sub_tracks={k: v.astype(np.float32) for k, v in subs.items()} | {"msgs_per_s": rate.astype(np.float32)},
            events=events,
            meta={"messages": len(msgs), "baseline_rate": baseline, "peak_rate": float(rate.max()) if n else 0.0},
        )
