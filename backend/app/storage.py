"""Filesystem layout under DATA_DIR.

    projects/<project_id>/          original media, chat, transcript.json, timeline.json, poster, sprite
    cache/<fingerprint>/            audio.wav, proxy.mp4, whisper chunks, signal results, AI windows
    exports/<project_id>/           rendered clips, thumbnails, batch zips
    assets/                         logos, music, intros/outros
    uploads/<upload_id>/            in-flight chunked uploads
"""
from __future__ import annotations

from pathlib import Path

from .config import get_settings


def project_dir(pid: str) -> Path:
    d = get_settings().projects_dir / pid
    d.mkdir(parents=True, exist_ok=True)
    return d


def cache_dir(fingerprint: str) -> Path:
    d = get_settings().data_dir / "cache" / fingerprint
    d.mkdir(parents=True, exist_ok=True)
    return d


def export_dir(pid: str) -> Path:
    d = get_settings().exports_dir / pid
    d.mkdir(parents=True, exist_ok=True)
    return d


def media_url(path: str | Path | None) -> str | None:
    """Public URL for a file under DATA_DIR (served by /media with Range support)."""
    if not path:
        return None
    p = Path(path).resolve()
    root = get_settings().data_dir.resolve()
    try:
        rel = p.relative_to(root)
    except ValueError:
        return None
    return f"{get_settings().public_api_url}/media/{rel.as_posix()}"
