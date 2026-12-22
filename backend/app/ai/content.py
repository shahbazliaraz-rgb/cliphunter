"""AI content tools: 3 title options, description, hashtags and a first-second hook per clip.

Claude writes them in the clip's language (English, Russian or Azerbaijani). Without an API key a
template-based fallback produces usable drafts so the Studio always has something to edit.
"""
from __future__ import annotations

import random
import zlib
import re

from . import claude

LANG_NAMES = {"en": "English", "ru": "Russian", "az": "Azerbaijani"}

SYSTEM = """You write viral packaging for short-form clips cut from livestreams (YouTube Shorts, TikTok, \
Reels). You are given the clip's transcript, its category and why it was picked. Write:
- titles: exactly 3 different title options, each under 70 characters, punchy, curiosity-driven, no clickbait lies
- description: 1-3 short sentences for the video description, ending with a call to watch the full stream
- hashtags: 6-10 relevant hashtags without the # sign, mixing broad and specific tags, no spaces inside a tag
- hook: one line (max 8 words) shown as on-screen text in the first second to stop the scroll
Write everything in the requested language. Do not invent events that are not in the transcript."""

SCHEMA = {
    "type": "object",
    "properties": {
        "titles": {"type": "array", "items": {"type": "string"}},
        "description": {"type": "string"},
        "hashtags": {"type": "array", "items": {"type": "string"}},
        "hook": {"type": "string"},
    },
    "required": ["titles", "description", "hashtags", "hook"],
    "additionalProperties": False,
}

TEMPLATES = {
    "en": {
        "Funny": ["I can't believe this just happened 😂", "Chat lost it after this", "The funniest moment of the stream"],
        "Hype": ["THIS was insane 🔥", "Nobody expected this play", "Chat went absolutely crazy"],
        "Clutch": ["1 HP clutch for the win", "The most clutch moment ever", "How did this even work?!"],
        "Fail": ["Well... that went wrong 💀", "The fail that broke chat", "I should've seen this coming"],
        "Rage": ["This game is BROKEN 😡", "The moment I lost it", "Are you kidding me?!"],
        "Wholesome": ["This community is the best ❤️", "A moment I'll never forget", "Thank you all so much"],
        "Story": ["Story time: you won't believe this", "So this actually happened…", "The craziest story from the stream"],
        "hook": {"Funny": "Wait for it…", "Hype": "Watch this 🔥", "Clutch": "1 HP. Last chance.", "Fail": "This went so wrong",
                 "Rage": "I lost it here", "Wholesome": "This made my day", "Story": "You won't believe this"},
        "desc": "Clipped from the live stream. Catch the full VOD for more!",
    },
    "ru": {
        "Funny": ["Не могу поверить, что это случилось 😂", "Чат умер со смеху", "Самый смешной момент стрима"],
        "Hype": ["Это было безумие 🔥", "Никто не ожидал такого", "Чат сошёл с ума"],
        "Clutch": ["Клатч на 1 HP", "Самый невероятный клатч", "Как это вообще сработало?!"],
        "Fail": ["Ну... что-то пошло не так 💀", "Фейл, который сломал чат", "Я должен был это предвидеть"],
        "Rage": ["Эта игра СЛОМАНА 😡", "Момент, когда я сгорел", "Вы издеваетесь?!"],
        "Wholesome": ["Лучшее комьюнити ❤️", "Момент, который я не забуду", "Спасибо вам всем"],
        "Story": ["История: вы не поверите", "Вот что случилось на самом деле…", "Самая безумная история со стрима"],
        "hook": {"Funny": "Подожди…", "Hype": "Смотри 🔥", "Clutch": "1 HP. Последний шанс.", "Fail": "Всё пошло не так",
                 "Rage": "Тут я сгорел", "Wholesome": "Это до слёз", "Story": "Вы не поверите"},
        "desc": "Клип со стрима. Полная запись — на канале!",
    },
    "az": {
        "Funny": ["Bunun baş verdiyinə inana bilmirəm 😂", "Çat gülməkdən öldü", "Yayımın ən gülməli anı"],
        "Hype": ["Bu dəlilik idi 🔥", "Heç kim bunu gözləmirdi", "Çat dəli oldu"],
        "Clutch": ["1 HP ilə qələbə", "Ən inanılmaz an", "Bu necə alındı?!"],
        "Fail": ["Nəsə səhv getdi 💀", "Çatı sındıran uğursuzluq", "Bunu gözləməli idim"],
        "Rage": ["Bu oyun XARABDIR 😡", "Əsəbləşdiyim an", "Zarafat edirsiniz?!"],
        "Wholesome": ["Ən yaxşı icma ❤️", "Unutmayacağım an", "Hamınıza təşəkkürlər"],
        "Story": ["Hekayə vaxtı: inanmayacaqsınız", "Bu həqiqətən baş verdi…", "Yayımdan ən dəli hekayə"],
        "hook": {"Funny": "Gözlə…", "Hype": "Bax 🔥", "Clutch": "1 HP. Son şans.", "Fail": "Hər şey səhv getdi",
                 "Rage": "Burada əsəbləşdim", "Wholesome": "Bu günümü gözəl etdi", "Story": "İnanmayacaqsınız"},
        "desc": "Yayımdan klip. Tam yayım kanalda!",
    },
}

BASE_TAGS = {"Funny": ["funny", "fail", "lol"], "Hype": ["hype", "insane", "epic"], "Clutch": ["clutch", "gaming", "epic"],
             "Fail": ["fail", "funny", "rip"], "Rage": ["rage", "gaming", "tilted"], "Wholesome": ["wholesome", "community", "love"],
             "Story": ["storytime", "streamer", "irl"]}


# filler words that make useless hashtags (en / ru / az)
_STOP = set("""
about above after again alright always another anything around because before being below between could doesn didn
every everyone going gonna gotta having maybe might never nothing other really right should something still their
there these thing things think those though through today together under until wanna where which while would yeah
yours actually literally basically probably whatever okay
когда тогда потому чтобы этого этот этой какой какая какие который которая только теперь сейчас вообще просто очень
можно нужно будет будто здесь там тоже такой такая такие даже всего всех вот если ладно короче кстати блин может
сказал сказать говорю знаешь думаю
amma çünki bəlkə indi sonra hələ artıq yenə həmin bunlar onlar bizim sizin necə nəyə harada burada orada lakin
""".split())


def _heuristic(transcript: str, category: str, quote: str | None, language: str) -> dict:
    t = TEMPLATES.get(language, TEMPLATES["en"])
    titles = list(t.get(category, t["Hype"]))
    if quote and 8 <= len(quote) <= 60:
        titles[2] = f"\u201c{quote.strip().rstrip('.')}\u201d"
    words = [w.lower() for w in re.findall(r"[A-Za-zА-Яа-яЁёƏəĞğİıÖöŞşÜüÇç]{5,}", transcript)]
    words = [w for w in words if w not in _STOP]
    counts: dict[str, int] = {}
    for w in words:
        counts[w] = counts.get(w, 0) + 1
    # only words that actually recur in the clip say something about it
    specific = [w for w, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])) if n >= 2][:3]
    tags = BASE_TAGS.get(category, ["highlights"]) + ["shorts", "streamer", "twitch", "clips"] + specific
    seen, hashtags = set(), []
    for tag in tags:
        tag = re.sub(r"\W", "", tag)
        if tag and tag not in seen:
            seen.add(tag)
            hashtags.append(tag)
    rnd = random.Random(zlib.crc32(transcript.encode()))
    rnd.shuffle(titles)
    return {"titles": titles[:3], "description": t["desc"], "hashtags": hashtags[:10],
            "hook": t["hook"].get(category, t["hook"]["Hype"]), "source": "template"}


def generate_content(transcript: str, category: str, reason: str | None, quote: str | None, language: str | None,
                     stream_title: str = "", duration: float = 0.0) -> dict:
    lang = language if language in LANG_NAMES else "en"
    if claude.enabled() and transcript.strip():
        user = (f"Language: {LANG_NAMES[lang]}\nStream title: {stream_title or 'unknown'}\nClip length: {duration:.0f}s\n"
                f"Category: {category}\nWhy it was picked: {reason or 'n/a'}\n\n<transcript>\n{transcript[:6000]}\n</transcript>")
        res = claude.structured_call(SYSTEM, user, SCHEMA, max_tokens=4000)
        if res and res.get("titles"):
            res["titles"] = [x.strip() for x in res["titles"]][:3]
            res["hashtags"] = [re.sub(r"[#\s]", "", h) for h in res.get("hashtags", []) if h.strip()][:12]
            res["source"] = "claude"
            return res
    return _heuristic(transcript, category, quote, lang)
