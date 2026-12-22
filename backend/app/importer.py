"""Import by URL with yt-dlp (Twitch VODs, YouTube, Kick). Only for content the user owns or has
permission to use — the API refuses URL imports without an explicit rights confirmation."""
from __future__ import annotations

from pathlib import Path
from typing import Callable

SUPPORTED_HOSTS = ("twitch.tv", "youtube.com", "youtu.be", "kick.com")


def is_supported(url: str) -> bool:
    return any(h in url.lower() for h in SUPPORTED_HOSTS)


def download_url(url: str, dest: Path, progress: Callable[[float, str], None]) -> tuple[Path, Path | None]:
    import yt_dlp

    dest.mkdir(parents=True, exist_ok=True)

    def hook(d: dict) -> None:
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            got = d.get("downloaded_bytes") or 0
            if total:
                speed = (d.get("speed") or 0) / 1e6
                progress(min(0.99, got / total), f"downloading {got / 1e9:.2f}/{total / 1e9:.2f} GB · {speed:.1f} MB/s")

    opts = {
        "outtmpl": str(dest / "source.%(ext)s"),
        "format": "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[height<=1080]/bv*+ba/b",
        "merge_output_format": "mp4",
        "progress_hooks": [hook],
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "writesubtitles": True,
        "subtitleslangs": ["live_chat"],
        "retries": 10,
        "fragment_retries": 10,
        "continuedl": True,  # resume partial downloads after a crash
        "concurrent_fragment_downloads": 4,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        path = Path(ydl.prepare_filename(info))
    if not path.exists():
        mp4 = path.with_suffix(".mp4")
        path = mp4 if mp4.exists() else next(dest.glob("source.*"))
    chat = next(iter(dest.glob("source*.live_chat.json")), None)
    progress(1.0, "download complete")
    return path, chat
