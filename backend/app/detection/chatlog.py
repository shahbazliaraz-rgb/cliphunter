"""Chat replay parsers → normalized ``[{t, user, text}]`` sorted by time.

Supported:
* TwitchDownloader JSON (``comments[].content_offset_seconds``)
* chat-downloader JSON list (``time_in_seconds`` / ``message``)
* yt-dlp YouTube ``live_chat.json`` (JSON lines with ``replayChatItemAction``)
* plain-text logs: ``[0:12:34] user: msg``, ``00:12:34 <user> msg``, ``12:34 user: msg``
* CSV with time/offset, user/author, message/text columns
"""
from __future__ import annotations

import csv
import io
import json
import re
from pathlib import Path

ChatMsg = dict  # {"t": float, "user": str, "text": str}

_TS_LINE = re.compile(r"^\s*\[?(?P<ts>\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?)\]?\s*(?:<(?P<u1>[^>]+)>|(?P<u2>[^:]{1,40}):)\s*(?P<msg>.*)$")


def _ts_to_s(ts: str) -> float:
    parts = [float(p) for p in ts.split(":")]
    s = 0.0
    for p in parts:
        s = s * 60 + p
    return s


def _yt_runs(runs: list[dict]) -> str:
    out = []
    for r in runs:
        if "text" in r:
            out.append(r["text"])
        elif "emoji" in r:
            sc = r["emoji"].get("shortcuts") or []
            out.append(sc[0].strip(":") if sc else r["emoji"].get("emojiId", ""))
    return "".join(out)


def _parse_json(stripped: str) -> list[ChatMsg]:
    msgs: list[ChatMsg] = []
    try:
        obj = json.loads(stripped)
    except json.JSONDecodeError:
        obj = None
    if isinstance(obj, dict) and "comments" in obj:  # TwitchDownloader
        for c in obj["comments"]:
            body = (c.get("message") or {}).get("body") or ""
            user = (c.get("commenter") or {}).get("display_name") or (c.get("commenter") or {}).get("name") or ""
            msgs.append({"t": float(c.get("content_offset_seconds", 0)), "user": user, "text": body})
    elif isinstance(obj, list):  # chat-downloader / generic list
        for c in obj:
            if not isinstance(c, dict):
                continue
            t = c.get("time_in_seconds", c.get("t", c.get("offset", c.get("time"))))
            if t is None:
                continue
            author = c.get("author")
            user = author.get("name", "") if isinstance(author, dict) else (author or c.get("user", ""))
            msgs.append({"t": float(t), "user": str(user), "text": str(c.get("message", c.get("text", "")) or "")})
    elif obj is None:  # yt-dlp live_chat.json is JSON lines
        for line in stripped.splitlines():
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            rep = ev.get("replayChatItemAction") if isinstance(ev, dict) else None
            if not rep:
                continue
            t = int(rep.get("videoOffsetTimeMsec", 0)) / 1000.0
            for act in rep.get("actions", []):
                item = (act.get("addChatItemAction") or {}).get("item") or {}
                r = item.get("liveChatTextMessageRenderer") or item.get("liveChatPaidMessageRenderer")
                if not r:
                    continue
                msgs.append({"t": t, "user": (r.get("authorName") or {}).get("simpleText", ""),
                             "text": _yt_runs((r.get("message") or {}).get("runs", []))})
    return msgs


def _parse_csv(text: str) -> list[ChatMsg]:
    msgs: list[ChatMsg] = []
    for row in csv.DictReader(io.StringIO(text)):
        low = {k.lower().strip(): v for k, v in row.items() if k}
        t = low.get("time") or low.get("offset") or low.get("timestamp") or low.get("t")
        if t is None:
            continue
        try:
            ts = float(t)
        except ValueError:
            ts = _ts_to_s(t)
        msgs.append({"t": ts, "user": low.get("user") or low.get("author") or low.get("username") or "",
                     "text": low.get("message") or low.get("text") or ""})
    return msgs


def parse_chat_bytes(data: bytes, filename: str = "") -> list[ChatMsg]:
    text = data.decode("utf-8", errors="replace").lstrip("\ufeff")
    stripped = text.strip()
    msgs: list[ChatMsg] = []

    if stripped.startswith("{") or stripped.startswith("["):
        msgs = _parse_json(stripped)
    if not msgs:
        first = stripped.splitlines()[0] if stripped else ""
        if filename.lower().endswith(".csv") or ("," in first and any(k in first.lower() for k in ("time", "offset"))):
            msgs = _parse_csv(text)
        else:
            for line in text.splitlines():
                m = _TS_LINE.match(line)
                if m:
                    msgs.append({"t": _ts_to_s(m.group("ts")), "user": (m.group("u1") or m.group("u2") or "").strip(),
                                 "text": m.group("msg")})

    msgs = [m for m in msgs if m["t"] >= 0]
    msgs.sort(key=lambda m: m["t"])
    return msgs


def save_normalized(msgs: list[ChatMsg], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for m in msgs:
            f.write(json.dumps(m, ensure_ascii=False) + "\n")


def load_normalized(path: Path) -> list[ChatMsg]:
    out = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                out.append(json.loads(line))
    return out
