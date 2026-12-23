"""Child process that runs one yt-dlp download. Reads a JSON job from argv, prints JSON lines.

It is a separate process so that a yt-dlp updated at runtime (see importer.update_ytdlp) is used
straight away. It must not import anything from ``app``.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def emit(**d) -> None:
    print(json.dumps(d, ensure_ascii=False), flush=True)


class Log:
    def __init__(self) -> None:
        self.errors: list[str] = []

    def debug(self, m: str) -> None: ...
    def info(self, m: str) -> None: ...

    def warning(self, m: str) -> None:
        print(m, file=sys.stderr)

    def error(self, m: str) -> None:
        self.errors.append(m)


def options(job: dict, log: Log) -> dict:
    last = {"t": 0.0}

    def hook(d: dict) -> None:
        import time

        if d.get("status") == "downloading" and time.time() - last["t"] > 0.5:
            last["t"] = time.time()
            emit(type="progress", got=d.get("downloaded_bytes") or 0, speed=d.get("speed") or 0,
                 total=d.get("total_bytes") or d.get("total_bytes_estimate") or 0)

    o = {
        "outtmpl": str(Path(job["dest"]) / "source.%(ext)s"),
        "format": "bv*+ba/b",
        "format_sort": ["res:1080", "vcodec:h264", "acodec:aac"],  # best up to 1080p, H.264 when there is a choice
        "merge_output_format": "mp4/mkv",
        "progress_hooks": [hook],
        "logger": log,
        "noprogress": True,
        "noplaylist": True,
        "playlist_items": "1",  # a channel or playlist link means its newest video
        "retries": 10,
        "fragment_retries": 10,
        "extractor_retries": 3,
        "socket_timeout": 30,
        "continuedl": True,  # resume partial downloads after a crash
        "concurrent_fragment_downloads": 4,
        "extractor_args": {"generic": {"impersonate": [""]}, **job.get("extractor_args", {})},
    }
    for k in ("cookiefile", "proxy", "format"):
        if job.get(k):
            o[k] = job[k]
    return o


def main() -> int:
    job = json.loads(sys.argv[1])
    log = Log()
    try:
        import yt_dlp

        with yt_dlp.YoutubeDL(options(job, log)) as ydl:
            info = ydl.extract_info(job["url"], download=False)
            while info and info.get("entries") is not None:
                info = next((e for e in info["entries"] if e), None)
            if not info:
                emit(type="error", message="no video found at this link")
                return 1
            if info.get("is_live") or info.get("live_status") in ("is_live", "is_upcoming"):
                emit(type="error", message="LIVE_NOW")
                return 1
            emit(type="info", title=info.get("title"), duration=info.get("duration"))
            info = ydl.process_ie_result(info, download=True)
            files = [d.get("filepath") for d in info.get("requested_downloads") or []]
        path = next((f for f in files if f and Path(f).exists()), None)
        if not path:
            emit(type="error", message=(log.errors or ["the download produced no file"])[-1])
            return 1
        chat = None
        if "live_chat" in (info.get("subtitles") or {}):  # a missing chat replay never fails the import
            try:
                emit(type="chat")
                o = {**options(job, Log()), "skip_download": True, "writesubtitles": True, "subtitleslangs": ["live_chat"]}
                with yt_dlp.YoutubeDL(o) as ydl:
                    ydl.extract_info(info.get("webpage_url") or job["url"], download=True)
                chat = next((str(p) for p in Path(job["dest"]).glob("source*.live_chat.json")), None)
            except Exception as e:  # noqa: BLE001
                print(f"chat replay skipped: {e}", file=sys.stderr)
        emit(type="done", path=path, chat=chat)
        return 0
    except Exception as e:  # noqa: BLE001
        emit(type="error", message=str(e))
        return 1


if __name__ == "__main__":
    sys.exit(main())
