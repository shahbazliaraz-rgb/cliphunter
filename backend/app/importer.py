"""Import by URL with yt-dlp: YouTube, Twitch, Kick, and any other site or direct video link it can
read. Only for content the user owns or has permission to use: the API refuses URL imports without
an explicit rights confirmation.

Sites change often, so an import tries several routes before giving up: the normal one, other
YouTube player clients, then the newest yt-dlp release.
"""
from __future__ import annotations

import ipaddress
import json
import logging
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

from .config import get_settings

log = logging.getLogger(__name__)

YOUTUBE = ("youtube.com", "youtu.be", "youtube-nocookie.com")
RUNNER = Path(__file__).with_name("ytdl_run.py")


class ImportFailed(RuntimeError):
    """Message is shown to the user as is."""


def clean_url(text: str) -> str:
    """The link inside whatever was pasted: share text, a missing https://, trailing punctuation."""
    text = (text or "").strip()
    m = re.search(r"https?://[^\s<>\"']+", text, re.I)
    url = m.group(0) if m else text.split()[0] if text else ""
    url = url.rstrip(".,;)]}»”")
    if url and "://" not in url:
        url = "https://" + url
    parts = urlsplit(url)
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname or "." not in parts.hostname:
        raise ValueError("This doesn't look like a link. Paste the full address of the video.")
    return url


def check_public(url: str) -> None:
    """Refuse links that point into the machine or its local network."""
    if get_settings().import_allow_private:
        return
    host = urlsplit(url).hostname or ""
    try:
        addrs = {ipaddress.ip_address(a[4][0].split("%")[0]) for a in socket.getaddrinfo(host, None)}
    except (socket.gaierror, UnicodeError):
        return  # behind a proxy local DNS may not resolve; yt-dlp reports a really unknown host itself
    if any(not a.is_global for a in addrs):
        raise ValueError("Links to local network addresses can't be imported.")


def is_youtube(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return any(host == h or host.endswith("." + h) for h in YOUTUBE)


def default_title(url: str) -> str:
    return (url.split("/")[-1] or url)[:120]


def cookies_path() -> Path:
    return get_settings().data_dir / "cookies.txt"


def _update_dir() -> Path:
    return get_settings().data_dir / "yt-dlp"


def attempts(url: str) -> list[dict]:
    if is_youtube(url):
        return [{}, {"extractor_args": {"youtube": {"player_client": ["tv", "web_safari", "mweb"]}}},
                {"extractor_args": {"youtube": {"player_client": ["android_vr", "web_embedded"]}}}]
    return [{}, {"format": "b/bv*+ba"}]


# (pattern, message, is another attempt pointless?)
ERRORS = [
    (r"LIVE_NOW|live event will begin|premieres in", "This stream is live or hasn't started yet. Import it once the recording is available.", True),
    (r"private video|this video is private", "This video is private. Add your cookies in Settings if your account can open it.", True),
    (r"members[- ]only|join this channel|subscriber[- ]only|must be subscribed", "This video is for members only. Add your cookies in Settings if your account can open it.", True),
    (r"video (is )?unavailable|has been removed|account.*terminated|no longer available|does not exist|HTTP Error 404", "The video was removed or the link is wrong.", False),
    (r"\bDRM\b", "This video is DRM-protected and can't be imported.", True),
    (r"confirm you.?re not a bot|HTTP Error 429|rate.?limit", "The site asks to confirm you're not a bot. Add your cookies in Settings and try again.", False),
    (r"confirm your age|age.?restricted|inappropriate for some users", "This video is age-restricted. Add your cookies in Settings and try again.", False),
    (r"login required|log ?in|sign in|cookies", "The site only shows this video to signed-in users. Add your cookies in Settings and try again.", False),
    (r"not available in your country|geo.?restrict|blocked it in your country", "The video is blocked in your country. Set YTDLP_PROXY in .env to import it through another region.", True),
    (r"unsupported url|no video", "No video was found at this link. Open the video itself and copy its address.", True),
    (r"name or service not known|failed to resolve|getaddrinfo|temporary failure in name|connection refused|network is unreachable|tunnel connection failed|timed out", "The site can't be reached from the server. Check the internet connection.", False),
    (r"no space left", "The disk is full. Free some space and try again.", True),
]


def explain(raw: str) -> tuple[str, bool]:
    for pat, msg, final in ERRORS:
        if re.search(pat, raw, re.I):
            return msg, final
    short = re.sub(r"\x1b\[[0-9;]*m", "", raw).replace("ERROR: ", "").split("; please report")[0].strip()
    return f"Couldn't download this link: {short[:300]}", False


def _run(job: dict, progress: Callable[[float, str], None]) -> dict:
    env = dict(os.environ)
    if (_update_dir() / "yt_dlp").exists():
        env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(_update_dir()), env.get("PYTHONPATH")]))
    env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env.get("PATH", "")  # deno lives next to python
    out: dict = {"error": "the downloader stopped unexpectedly"}
    # -P keeps app/ off sys.path: the runner stands next to modules such as events.py
    with tempfile.TemporaryFile("w+") as err, subprocess.Popen(
            [sys.executable, "-P", str(RUNNER), json.dumps(job)], stdout=subprocess.PIPE, stderr=err, text=True, env=env) as p:
        try:
            for line in p.stdout:
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if d["type"] == "progress":
                    unit, div = ("GB", 1e9) if max(d["got"], d["total"]) >= 1e9 else ("MB", 1e6)
                    size = f"{d['got'] / div:.1f}" + (f"/{d['total'] / div:.1f}" if d["total"] else "") + f" {unit}"
                    progress(min(0.98, d["got"] / d["total"]) if d["total"] else 0.1, f"downloading {size} · {d['speed'] / 1e6:.1f} MB/s")
                elif d["type"] == "info":
                    out["title"] = d.get("title")
                    progress(0.0, "video found, downloading")
                elif d["type"] == "chat":
                    progress(0.99, "downloading chat replay")
                elif d["type"] == "error":
                    out["error"] = d["message"]
                elif d["type"] == "done":
                    out.update(path=d["path"], chat=d.get("chat"), error=None)
        except BaseException:
            p.kill()
            raise
        p.wait()
        err.seek(0)
        if out["error"]:
            log.warning("yt-dlp: %s\n%s", out["error"], err.read()[-3000:])
    return out


def update_ytdlp() -> bool:
    """Install the newest yt-dlp into the data volume. Sites break old releases every few weeks."""
    stamp = _update_dir() / ".checked"
    if not get_settings().ytdlp_auto_update or (stamp.exists() and time.time() - stamp.stat().st_mtime < 12 * 3600):
        return False
    try:
        subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--upgrade", "--target", str(_update_dir()), "yt-dlp[default]"],
                       check=True, capture_output=True, timeout=300)
        stamp.touch()
        return True
    except (subprocess.SubprocessError, OSError) as e:
        log.warning("yt-dlp update failed: %s", e)
        return False


def download_url(url: str, dest: Path, progress: Callable[[float, str], None]) -> tuple[Path, Path | None, str | None]:
    """Returns (video file, chat replay file, title)."""
    st = get_settings()
    url = clean_url(url)
    check_public(url)
    dest.mkdir(parents=True, exist_ok=True)
    base = {"url": url, "dest": str(dest), "proxy": st.ytdlp_proxy}
    if cookies_path().exists():
        base["cookiefile"] = str(cookies_path())
    routes = attempts(url)
    message = ""
    for i, extra in enumerate([*routes, None]):
        if extra is None:
            progress(0.0, "updating the downloader")
            if not update_ytdlp():
                break
            extra = {}
        progress(0.0, "opening the link" if i == 0 else f"trying another way ({i + 1})")
        r = _run({**base, **extra}, progress)
        if not r["error"]:
            progress(1.0, "download complete")
            return Path(r["path"]), Path(r["chat"]) if r.get("chat") else None, r.get("title")
        msg, final = explain(r["error"])
        message = message or msg
        if final:
            message = msg
            break
    raise ImportFailed(message)
