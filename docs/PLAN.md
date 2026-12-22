# ClipHunter — Architecture Plan

## 1. System overview

```
 Browser (Next.js 15 UI)
   │  REST + chunked uploads  ─────────────►  FastAPI  (api container, :8000)
   │  WebSocket /ws  ◄── live job events ───    │  │
   │  <video> Range requests ◄── /media/* ───   │  └─► PostgreSQL  (SQLAlchemy, owns schema)
   │                                            │
   └─ Next server components ──► Prisma (read-only mirror of the same schema)
                                                │
                                Redis ◄─────────┤ enqueue (RQ)      pub/sub events
                                  │             │
                                  ▼             │
                          RQ workers (worker container, ×N)
                          FFmpeg · faster-whisper · librosa · PySceneDetect · MediaPipe · Claude
                                  │
                                  ▼
                          /data volume  (media, proxies, caches, exports, assets)
```

Containers: `web` (Next.js), `api` (FastAPI/uvicorn), `worker` (RQ, scale with `--scale worker=N`),
`postgres`, `redis`. Everything shares the `/data` volume.

## 2. Processing pipeline (one RQ job per project, resumable per stage)

| # | Stage | Output (cached under `/data/projects/<id>/cache`) | Cache key |
|---|-------|---------------------------------------------------|-----------|
| 1 | import | original file (upload / yt-dlp / demo) | — |
| 2 | probe + fingerprint | duration, codecs, fps, size; `sha256(first+last 8 MB + size)` | — |
| 3 | media prep | 16 kHz mono WAV, browser-safe proxy (only if needed), poster + sprite thumbnails, waveform peaks | fingerprint |
| 4 | audio signal | per-second loudness/peak/laughter/scream/music-drop tracks | fingerprint + detector version |
| 5 | chat signal | per-second message rate, emote categories, "clip it" mentions | chat file hash |
| 6 | transcription | faster-whisper, 10-min chunks, word timestamps, cached **per chunk** | fingerprint + model + lang + chunk |
| 7 | transcript signal | Claude flags moments per ~8-min window (cached per window), heuristic fallback without a key | window text hash + prompt version |
| 8 | visual signal | scene cuts (PySceneDetect ContentDetector on 2 fps / 160 px frames) + motion energy | fingerprint |
| 9 | fusion + ranking | hype curve, highlights (start/end/score/category/reason) | weights (instant re-score) |

Every stage writes a checkpoint; a crashed or retried job skips finished stages. On worker start a
recovery sweep re-enqueues jobs left in `running` with no live RQ job. RQ `Retry(max=3, interval=[10,30,90])`.

## 3. Detection engine

```python
class SignalDetector(Protocol):
    name: str            # "audio" | "chat" | "transcript" | "visual" | ...
    version: str         # bump → cache invalidated
    def available(self, ctx: AnalysisContext) -> bool: ...
    def analyze(self, ctx: AnalysisContext, progress: ProgressFn) -> SignalResult: ...

@dataclass
class SignalResult:
    name: str
    track: np.ndarray            # 1 Hz, normalized 0..1, len == ceil(duration)
    sub_tracks: dict[str, np.ndarray]   # e.g. audio.laughter, chat.emote_funny
    events: list[SignalEvent]    # discrete flagged moments (start, end, strength, label, category, reason)
```

New signals = one new class registered in `detection/registry.py`.

**Fusion** (`scoring.py`): weighted mean of available tracks (weights renormalized over present
signals) + event boosts → smoothed (Gaussian σ≈2 s) hype curve → peak picking (`scipy.signal.find_peaks`,
prominence, min distance) → window grow until the curve drops below `peak·(1-drop)` → pre-roll for
setup context → clamp to [min_len, max_len] → **boundary snapping** (`boundaries.py`): start snaps
back to the nearest sentence start, end snaps forward to the nearest sentence end within tolerance;
never inside a word, never across a silence gap > tolerance → NMS de-overlap → rank.
Category = vote of AI category, chat emote categories and audio sub-signals
(Funny, Hype, Rage, Wholesome, Clutch, Fail, Story). Explanation = AI reason or a generated one
naming the dominant signals.

## 4. Database schema (PostgreSQL, owned by SQLAlchemy; Prisma mirrors it read-only)

- `projects` id, title, source_type, source_url, status, stage, progress, error, file_path,
  fingerprint, duration, width, height, fps, size_bytes, video_codec, thumbnail_path, proxy_path,
  language, has_chat, favorite, tags[], weights(json), detection(json), processing_seconds,
  created_at, updated_at
- `uploads` id, filename, size, chunk_size, received_chunks(json), status, project_id
- `transcript_segments` id, project_id, idx, start, end, text, words(json), `tsv` (GIN, FTS)
- `analyses` project_id, signal, version, cache_key, path, meta(json) — signal cache index
- `highlights` id, project_id, rank, start, end, peak, score, category, reason, quote, signals(json), status, favorite, tags[]
- `clips` id, project_id, highlight_id, name, start, end, position, favorite, tags[], category, score,
  caption_overrides(json), ai_content(json), thumbnails(json)
- `jobs` id, project_id, clip_id, kind (process|export|content|thumbnail|batch), rq_id, status, stage, progress,
  attempts, error, payload(json), result(json), timestamps
- `exports` id, clip_id, project_id, batch_id, preset(json), status, progress, output_path, size_bytes, encoder, error
- `export_batches` id, project_id, name, status, zip_path
- `assets` id, kind (logo|music|intro|outro|font), name, path, meta

## 5. Export (Clip Studio)

FFmpeg filter graph built in `export/render.py`:
aspect (16:9 / 9:16 / 1:1) × layout (`auto_reframe` face-tracked, `facecam_top`, `split`, `blur_fill`, `fit`)
→ captions (ASS, word-by-word animated, 6 styles, user overrides) → watermark → intro/outro concat →
music with `sidechaincompress` ducking → two-pass `loudnorm` to −14 LUFS → encoder auto-detect
(`h264_nvenc` → `h264_qsv` → `h264_videotoolbox` → `libx264`). Progress from `-progress pipe:1`.
Face tracking: MediaPipe face detection sampled at 4 fps → dead-zone virtual camera → smoothed path → `sendcmd` crop keyframes.

## 6. AI (Claude `claude-sonnet-5-5`)

- Transcript moment detection: structured JSON output, windows run concurrently, cached.
- Content tools: 3 titles, description, hashtags, hook line — in the clip's language (en / ru / az).
- Server-side refusal fallback enabled (`fallbacks: "default"`). Missing key → deterministic heuristics so everything still runs.

## 7. Frontend

Routes: `/` dashboard · `/library` · `/projects/[id]` timeline editor · `/projects/[id]/studio` · `/exports` · `/search` · `/assets` · `/settings`.
Editor: canvas timeline (heatmap, waveform, chat graph, markers, clip ranges with trim handles, zoom/scroll),
J/K/L, I/O, space, ←/→ frame step, weights sliders with live re-score, transcript panel, merge/split/duplicate/delete.
Dark + light themes, Framer Motion, skeletons, empty states, sonner toasts, live WebSocket progress.

## 8. Build order

1. Detection engine + sample video + unit tests (scoring, boundaries)
2. API + worker + DB, process the sample end to end
3. Frontend: library, editor
4. Export + Clip Studio + AI content + thumbnails
5. Dashboard, search, assets, settings
6. Docker Compose, README, end-to-end verification
