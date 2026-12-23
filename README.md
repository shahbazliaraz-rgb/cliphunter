# ClipHunter

**AI that finds the best moments in hours-long livestream recordings and turns them into ready-to-post clips.**

Drop in a 10-hour VOD. ClipHunter listens to the audio, reads chat, transcribes and reads what was said, and watches the
action. It fuses those signals into a hype curve and ranks every moment worth posting, with a one-line explanation for each.
You can trim them in a frame-accurate timeline editor and export vertical Shorts/TikToks with face-tracked reframing,
animated word-by-word captions, branding and normalized audio. Each clip also gets three title options, a description,
hashtags and a hook.

![stack](https://img.shields.io/badge/Next.js_15-black) ![stack](https://img.shields.io/badge/FastAPI-009688) ![stack](https://img.shields.io/badge/Claude-sonnet--5--5-d97757) ![stack](https://img.shields.io/badge/faster--whisper-word_timestamps-blue)

---

## Features

| Area | What you get |
|---|---|
| **Import** | Chunked, resumable uploads (16 MB chunks, 3 in flight, survive disconnects and reloads, 10+ hour files). Import by link from YouTube, Twitch, Kick and most other video sites via yt-dlp, with fallback routes and a self-updating downloader, **only for content you own or have permission to use** (explicit confirmation required). Chat logs: TwitchDownloader JSON, chat-downloader JSON, yt-dlp `live_chat.json`, CSV, plain `[h:mm:ss] user: msg` text. Project library with thumbnails, duration, live status and progress. |
| **Detection engine** | Four independent detectors behind one `SignalDetector` interface. **Audio**: loudness spikes vs. a rolling baseline, peaks, laughter (envelope periodicity), screaming, music drops. **Chat**: message-rate and unique-chatter spikes, emote spam per category (KEKW/LUL/OMEGALUL, Pog/W, F/RIP, <3…), "clip it" requests, latency compensation. **Transcript**: Claude reads the transcript in overlapping windows and flags funny / emotional / controversial / epic / quotable moments with a reason and a quote; falls back to a multilingual heuristic without a key. **Visual**: PySceneDetect scene cuts, motion energy, flashes. |
| **Scoring** | Weighted fusion with user-adjustable sliders (instant re-rank, no reprocessing), agreement bonus when signals coincide, smoothing, peak picking. Each moment gets a valley-aware window, a pre-roll, and **smart boundaries snapped to sentence breaks, never mid-word**. Category vote → Funny / Hype / Rage / Wholesome / Clutch / Fail / Story, plus a one-line explanation. |
| **Timeline editor** | Player and full-stream canvas timeline: hype heatmap, waveform, chat activity graph, AI-pick markers and clips, sprite-sheet hover previews, zoom 4 s → 10 h. Frame-accurate trim handles with magnetic snapping. `J K L` shuttle, `I`/`O` marks, `Space`, frame stepping, merge / split / duplicate / delete, preview / loop, transcript with click-to-seek and search. |
| **Clip Studio** | 9:16 / 1:1 / 16:9. Layouts: **auto-reframe** (MediaPipe face tracking + dead-zone virtual camera), **facecam-top + gameplay** (auto-detected facecam box), split screen, blurred-background fill, fit, center crop. Six animated caption styles (TikTok pop, karaoke, boxed, neon, minimal, classic) with editable words. Watermark/logo, intro/outro, background music with **auto-ducking**, **−14 LUFS** two-pass loudness normalization. Live canvas preview of the exact layout and captions. |
| **Exports** | Hardware-accelerated FFmpeg (NVENC → QuickSync → VideoToolbox → libx264, test-encoded at startup). Export queue with live progress, retry, batch "export top N" → zip. |
| **AI content** | Per clip: 3 titles, description, hashtags, hook line, written by Claude in **English, Russian or Azerbaijani**. Thumbnail generator ranks frames by face size, expression (MediaPipe blendshapes: open mouth, smile, wide eyes), sharpness and colour, then renders 16:9 and 9:16 thumbnails with a bold text overlay. |
| **Dashboard** | Streams processed, clips found, clips exported, hours saved, per-stream highlight density, moment mix, best moments across streams, favorites & tags, full-text search across every transcript (Postgres FTS). |
| **UX** | Dark premium editor look plus light mode, Framer Motion transitions, drag-and-drop anywhere, skeletons, empty states, toasts, real-time progress over WebSocket, responsive down to phones. |

## Architecture

```
 Browser ── Next.js 15 (App Router, Tailwind, shadcn-style Radix UI, Framer Motion, Prisma read-model)
    │  REST + chunked uploads + HTTP range media + WebSocket (live events)
    ▼
 FastAPI ──► Postgres (SQLAlchemy models: projects, highlights, clips, jobs, exports, transcript FTS)
    │  enqueue                     ▲
    ▼                              │ progress → Redis pub/sub → WebSocket
 Redis + RQ ──► Worker(s): import → prepare → transcribe → signals → score   |   render / zip / AI copy / thumbnails
                         FFmpeg · faster-whisper · librosa · PySceneDetect · MediaPipe · Claude
                         shared /data volume (media, per-file analysis cache, exports)
```

Full design notes (pipeline stages, DB schema, scoring math, export graph) are in [`docs/PLAN.md`](docs/PLAN.md).

**Engineering details**
- **Never reprocess unchanged files.** Every artifact is cached by a content fingerprint (size + head/tail hash): audio,
  proxy, waveform, sprites, Whisper chunks, each detector's output (keyed by detector version + params) and each Claude
  window. Re-uploading the same file, or re-running analysis, only computes what is missing.
- **Chunked processing.** Audio is streamed in 2-minute blocks, Whisper runs in ~10-minute chunks cut at the quietest
  moment near each boundary, video is analyzed at 2 fps at 160 px, and Claude reads 8-minute windows with overlap.
  Memory stays flat on 10-hour streams.
- **Resumable jobs.** Jobs are mirrored in Postgres. On startup a worker re-enqueues anything that was queued or running
  when a worker died. RQ retries failures 3× with backoff (10 s / 30 s / 90 s), and stages resume from cache.
- **Graceful degradation.** No Claude key → heuristic transcript scoring and template copy. No transcript → audio, chat
  and visual still work. No face → centered crop. No hardware encoder → libx264.

## Quick start (Docker)

```bash
cp .env.example .env        # add ANTHROPIC_API_KEY for the AI features (optional)
docker compose up --build
```

Then open **http://localhost:3000** and click **Try the demo**. It synthesizes a 3-minute stream with speech, laughter, a
clutch moment with a music drop, a rage moment and a matching chat replay, runs the whole pipeline, and shows the ranked
moments in the editor in about a minute.

| Service | URL |
|---|---|
| Web app | http://localhost:3000 |
| API + OpenAPI docs | http://localhost:8000/docs |

Scale processing with more workers: `docker compose up --scale worker=3`.

### GPU (NVIDIA)

Install the [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/), then:

```bash
GPU=1 docker compose -f docker-compose.yml -f docker-compose.gpu.yml up --build
```

This builds the backend with CUDA 12 runtime libraries for faster-whisper, runs Whisper in `float16` on the GPU (roughly
10–20× faster than CPU for `large-v3`) and exposes NVENC to FFmpeg. ClipHunter test-encodes at startup and uses
`h264_nvenc` automatically. Intel QuickSync works when `/dev/dri` is passed through (`devices: ["/dev/dri:/dev/dri"]`).
On macOS, run the backend natively (see below) to use VideoToolbox. Settings → *Video encoder* shows which encoder is active.

Whisper model guide (`WHISPER_MODEL`): `small` is a good CPU default, `large-v3-turbo` the best speed/quality on GPU,
and `large-v3` the most accurate for Russian and Azerbaijani.

## If a link doesn't import

ClipHunter tries several ways to fetch a link, then updates yt-dlp and tries again. What can still stop it:

| Message | What to do |
|---|---|
| Asks to confirm you're not a bot, age-restricted, members only, signed-in only | Settings → Import by link → add your `cookies.txt` (Netscape format, from a browser extension) |
| Blocked in your country | Set `YTDLP_PROXY` in `.env` |
| Live or not started | Import the recording once the stream ends |
| DRM-protected | Not possible |

The cookies file gives access to your account. It is stored only in the `cliphunter-data` volume and can be removed in Settings.

## Local development

Requirements: Python 3.12, Node 22 + pnpm, FFmpeg, PostgreSQL 16, Redis 7, `espeak-ng` (demo only).

```bash
# backend
cd backend
python3.12 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
createdb cliphunter   # or point DATABASE_URL elsewhere
uvicorn app.main:app --reload --port 8000        # terminal 1
python -m app.worker.main                        # terminal 2
pytest                                           # unit tests

# frontend
cd frontend
pnpm install
pnpm prisma generate
pnpm dev                                         # http://localhost:3000
```

Backend settings come from environment variables or `.env` (see [`.env.example`](.env.example)). Defaults expect
Postgres at `postgresql+psycopg://cliphunter:cliphunter@localhost:5432/cliphunter` and Redis at `redis://localhost:6379/0`.

Generate the demo stream standalone: `python -m app.demo.make_sample ./sample`.

## Keyboard shortcuts (editor)

| Keys | Action | Keys | Action |
|---|---|---|---|
| `Space` / `K` | play · pause | `J` / `L` | shuttle back / forward (repeat = faster) |
| `←` / `→` | step one frame | `⇧←` / `⇧→` | jump 5 s |
| `I` / `O` | mark in / out | `C` / `Enter` | clip from marks (or selected AI pick) |
| `S` | split at playhead | `M` | merge selected clips |
| `D` | duplicate | `Del` | delete |
| `[` / `]` | previous / next AI pick | `P` | preview selected clip |
| `+` / `−` / `\` | zoom in / out / fit | `?` | all shortcuts |

## Tests

```bash
docker compose run --rm api pytest      # inside the stack
cd backend && pytest                    # or locally
```

67 tests cover the scoring and fusion math, highlight windows and overlap trimming, clip boundary snapping (including a
randomized property test that a clip never starts or ends mid-word), the chat-log parsers, AI copy fallbacks, and the
database pool's fork safety for RQ work-horses.

## Project layout

```
backend/app/
  detection/   base interface, audio · chat · transcript · visual detectors, fusion & scoring, boundary snapping, lexicons
  transcription/  chunked faster-whisper with per-chunk cache
  media/       ffmpeg helpers (probe, proxy, sprites, waveform, HW encoder detection)
  export/      render graph, layouts, face tracking & virtual camera, ASS caption builder, thumbnails
  ai/          Claude client (structured outputs) and clip copywriting
  api/         FastAPI routers: projects, uploads, clips, exports, search, assets, system
  worker/      RQ queues, tasks, crash recovery
  pipeline.py  import → prepare → transcribe → signals → score
frontend/src/
  app/         dashboard, library, editor, studio, exports, search, brand kit, settings
  components/  editor (player, canvas timeline, panels), studio (live preview), UI kit
  lib/         API client, WebSocket events, resumable uploader, Prisma read-model
```

## Notes

- **Rights.** URL import exists for your own VODs and content you are licensed to edit and repost. ClipHunter asks you to
  confirm this for every URL import.
- **Privacy.** Media and analysis stay on your machine or server. Only transcript text is sent to the Anthropic API, and
  only when `ANTHROPIC_API_KEY` is set.
- **Whisper models** download from Hugging Face on first use into the data volume (`/data/models`).
