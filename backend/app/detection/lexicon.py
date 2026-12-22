"""Emote / keyword lexicons used by the chat signal and the heuristic transcript fallback.

Matching is case-insensitive on whole tokens (emotes) or substrings (phrases).
English, Russian and Azerbaijani phrases are included.
"""
from __future__ import annotations

import re

# Chat emotes and short reactions → category
CHAT_EMOTES: dict[str, list[str]] = {
    "Funny": [
        "kekw", "lul", "lulw", "omegalul", "lmao", "lmfao", "lol", "haha", "hahaha", "xd", "xdd",
        "icant", "😂", "🤣", "pepelaugh", "kappa", "4head", "ахах", "ахаха", "хаха", "хахаха", "ору", "лол", "кек",
        "güldüm", "haha", "hahah",
    ],
    "Hype": [
        "pog", "pogchamp", "poggers", "pogu", "w", "ww", "www", "letsgo", "lets go", "hype", "🔥", "🚀",
        "insane", "sheesh", "omg", "pogg", "goat", "ез", "имба", "вау", "мощь", "əla", "super",
    ],
    "Clutch": ["clutch", "1v1", "1v2", "1v3", "1v4", "1v5", "ace", "gg", "ggwp", "carried", "клатч", "тащер", "затащил"],
    "Fail": ["f", "rip", "lll", "l", "💀", "throw", "throwing", "bruh", "fail", "pepehands", "sadge", "рип", "f in chat", "zəif"],
    "Rage": ["madge", "rage", "angery", "😡", "🤬", "tilted", "tilt", "wtf", "бомбит", "бесит", "сгорел", "əsəb"],
    "Wholesome": ["<3", "❤", "❤️", "💜", "🥰", "wholesome", "love", "cute", "aww", "peeposhy", "люблю", "мило", "sevirəm", "çox gözəl"],
}

CLIP_REQUESTS = ["clip it", "clip that", "clipit", "clip", "клип", "клипни", "клипай", "klip"]

# Spoken phrases → (category, weight)
SPEECH_PHRASES: dict[str, list[str]] = {
    "Hype": [
        "no way", "let's go", "lets go", "oh my god", "oh my gosh", "insane", "unbelievable", "holy",
        "what was that", "are you serious", "that was crazy", "yes!", "boom",
        "не может быть", "давай", "погнали", "охренеть", "офигеть", "вот это да", "невероятно", "да ладно",
        "inanılmaz", "ola bilməz", "gedək", "vay",
    ],
    "Funny": [
        "haha", "hahaha", "i'm dying", "that's hilarious", "so funny", "i can't", "lmao", "bro what",
        "ахах", "хаха", "смешно", "угар", "ору",
        "gülməli", "haha",
    ],
    "Rage": [
        "are you kidding", "kidding me", "so broken", "this game", "i hate", "what the hell", "are you serious",
        "unbelievable", "trash", "garbage", "rigged", "come on", "seriously",
        "да вы издеваетесь", "бесит", "что за бред", "ненавижу", "серьёзно",
        "zəhləm gedir", "bu nədir",
    ],
    "Fail": ["oh no", "i'm dead", "i died", "i messed up", "my bad", "i missed", "nooo", "noo", "ой нет", "я умер", "блин", "eh yox", "öldüm"],
    "Clutch": ["clutch", "one hp", "1 hp", "last second", "just in time", "barely", "last one", "на последнем", "впритык", "son anda"],
    "Wholesome": [
        "thank you so much", "thank you", "love you", "you guys are amazing", "appreciate", "means a lot",
        "community", "welcome", "спасибо", "люблю вас", "вы лучшие", "təşəkkür", "sağ olun", "sizi sevirəm",
    ],
    "Story": [
        "let me tell you", "so yesterday", "story time", "one time", "back when", "you know what happened",
        "true story", "remember when", "расскажу", "история", "однажды", "bir dəfə", "hekayə",
    ],
}

_TOKEN_RE = re.compile(r"[\w<>❤️💜🥰😂🤣🔥🚀💀😡🤬']+", re.UNICODE)


def tokenize(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN_RE.findall(text)]


_EMOTE_INDEX: dict[str, str] = {}
for _cat, _words in CHAT_EMOTES.items():
    for _w in _words:
        _EMOTE_INDEX.setdefault(_w.lower(), _cat)


def chat_categories(text: str) -> dict[str, int]:
    """Category counts for one chat message (each emote occurrence counts once)."""
    counts: dict[str, int] = {}
    low = text.lower()
    for tok in tokenize(low):
        cat = _EMOTE_INDEX.get(tok)
        if cat:
            counts[cat] = counts.get(cat, 0) + 1
    for phrase in ("lets go", "let's go", "f in chat", "i can't"):
        if phrase in low:
            cat = _EMOTE_INDEX.get(phrase.replace("'", "")) or ("Hype" if "go" in phrase else "Fail" if phrase.startswith("f") else "Funny")
            counts[cat] = counts.get(cat, 0) + 1
    return counts


def is_clip_request(text: str) -> bool:
    low = text.lower()
    return any(p in low for p in CLIP_REQUESTS[:3]) or low.strip() in CLIP_REQUESTS


def speech_categories(text: str) -> dict[str, float]:
    low = text.lower()
    out: dict[str, float] = {}
    for cat, phrases in SPEECH_PHRASES.items():
        hits = sum(1 for p in phrases if p in low)
        if hits:
            out[cat] = out.get(cat, 0.0) + hits
    excl = text.count("!")
    if excl:
        out["Hype"] = out.get("Hype", 0.0) + 0.5 * min(excl, 4)
    caps = sum(1 for w in text.split() if len(w) > 2 and w.isupper())
    if caps:
        out["Hype"] = out.get("Hype", 0.0) + 0.3 * min(caps, 4)
    return out
