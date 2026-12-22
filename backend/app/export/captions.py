"""Animated word-by-word captions rendered as ASS subtitles (burned in with libass).

Styles:
  tiktok   big uppercase, thick outline, active word pops in yellow (3 words per page)
  karaoke  words fill left-to-right as they are spoken
  boxed    white text on a solid box, active word in accent colour
  neon     glowing outline, active word in magenta
  minimal  clean sentence captions, no animation
  classic  traditional bottom subtitles
"""
from __future__ import annotations

from dataclasses import dataclass

from ..detection.base import Segment, Word

STYLES = {
    "tiktok": {"label": "TikTok Pop", "words": 3, "upper": True, "size": 0.088, "outline": 0.0075, "shadow": 0.002,
               "primary": "FFFFFF", "outline_c": "000000", "accent": "FFE600", "pop": True, "box": False, "blur": 0},
    "karaoke": {"label": "Karaoke", "words": 6, "upper": False, "size": 0.056, "outline": 0.004, "shadow": 0.002,
                "primary": "FFFFFF", "outline_c": "101010", "accent": "38BDF8", "karaoke": True, "box": False, "blur": 0},
    "boxed": {"label": "Bold Box", "words": 4, "upper": True, "size": 0.058, "outline": 0.012, "shadow": 0,
              "primary": "FFFFFF", "outline_c": "111111", "accent": "A3E635", "pop": False, "box": True, "blur": 0},
    "neon": {"label": "Neon Glow", "words": 3, "upper": True, "size": 0.08, "outline": 0.005, "shadow": 0,
             "primary": "FFFFFF", "outline_c": "8B5CF6", "accent": "F0ABFC", "pop": True, "box": False, "blur": 6},
    "minimal": {"label": "Minimal", "words": 8, "upper": False, "size": 0.045, "outline": 0.0, "shadow": 0.003,
                "primary": "FFFFFF", "outline_c": "000000", "accent": None, "pop": False, "box": False, "blur": 0},
    "classic": {"label": "Classic", "words": 10, "upper": False, "size": 0.042, "outline": 0.003, "shadow": 0.001,
                "primary": "FFFFFF", "outline_c": "000000", "accent": None, "pop": False, "box": False, "blur": 0},
}


@dataclass
class CapWord:
    start: float
    end: float
    text: str


def _ass_color(hex_rgb: str, alpha: int = 0) -> str:
    r, g, b = hex_rgb[0:2], hex_rgb[2:4], hex_rgb[4:6]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def _ts(t: float) -> str:
    t = max(0.0, t)
    cs = int(round(t * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "(").replace("}", ")").replace("\n", " ")


def clip_words(segments: list[Segment], start: float, end: float, overrides: dict | None = None) -> list[CapWord]:
    """Words inside [start, end], re-timed relative to the clip, with user text overrides applied.

    ``overrides`` maps the word's absolute index within the clip (as a string) to replacement text;
    an empty string removes the word."""
    overrides = overrides or {}
    words: list[Word] = []
    for seg in segments:
        if seg.end < start or seg.start > end:
            continue
        if seg.words:
            words.extend(w for w in seg.words if w.end > start and w.start < end)
        else:
            words.append(Word(max(seg.start, start), min(seg.end, end), seg.text))
    out = []
    for i, w in enumerate(words):
        text = overrides.get(str(i), w.word).strip()
        if not text:
            continue
        out.append(CapWord(max(0.0, w.start - start), min(end - start, w.end - start), text))
    return out


def paginate(words: list[CapWord], per_page: int, max_chars: int = 28) -> list[list[CapWord]]:
    pages, cur = [], []
    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        chars = sum(len(x.text) + 1 for x in cur)
        brk = (len(cur) >= per_page or chars >= max_chars or w.text.endswith((".", "!", "?", ",", "…"))
               or (nxt is not None and nxt.start - w.end > 0.6) or nxt is None)
        if brk:
            pages.append(cur)
            cur = []
    return pages


def build_ass(words: list[CapWord], width: int, height: int, style: str = "tiktok", position: str = "bottom",
              font: str = "Inter", accent: str | None = None, offset: float = 0.0) -> str:
    st = dict(STYLES.get(style, STYLES["tiktok"]))
    if accent and st.get("accent"):
        st["accent"] = accent.lstrip("#").upper()
    base = min(width, height) if height > width else height
    size = int(base * st["size"] * (1.25 if height > width else 1.0))
    outline = max(0, round(base * st["outline"] * (1.2 if height > width else 1)))
    shadow = round(base * st["shadow"])
    align = {"bottom": 2, "middle": 5, "top": 8}.get(position, 2)
    margin_v = int(height * (0.22 if height > width and position == "bottom" else 0.08))
    border_style = 3 if st.get("box") else 1
    back = _ass_color("000000", 0x40) if not st.get("box") else _ass_color(st["outline_c"], 0x10)

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{font},{size},{_ass_color(st['primary'])},{_ass_color(st.get('accent') or st['primary'])},{_ass_color(st['outline_c'])},{back},-1,0,0,0,100,100,0,0,{border_style},{outline},{shadow},{align},{int(width * 0.06)},{int(width * 0.06)},{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = []
    blur = f"\\blur{st['blur']}" if st.get("blur") else ""
    pages = paginate(words, st["words"])
    sep = "\\h " if st.get("pop") else " "  # popped words grow; keep a visible gap after them
    for pi, page in enumerate(pages):
        texts = [(_escape(w.text.upper() if st["upper"] else w.text)) for w in page]
        hold = page[-1].end + 0.5
        if pi + 1 < len(pages):
            hold = min(hold, pages[pi + 1][0].start)
        p_start, p_end = page[0].start + offset, max(page[-1].end, hold) + offset
        if st.get("karaoke"):
            parts = []
            for i, w in enumerate(page):
                dur_cs = max(1, int(round(((page[i + 1].start if i + 1 < len(page) else w.end) - w.start) * 100)))
                parts.append(f"{{\\kf{dur_cs}}}{texts[i]}")
            lines.append(f"Dialogue: 0,{_ts(p_start)},{_ts(p_end)},Cap,,0,0,0,,{{{blur}}}" + " ".join(parts))
            continue
        if not st.get("accent"):
            lines.append(f"Dialogue: 0,{_ts(p_start)},{_ts(p_end)},Cap,,0,0,0,,{{{blur}\\fad(80,60)}}" + " ".join(texts))
            continue
        # One event per active word: the whole page is shown, the current word is accented (and pops).
        for i, w in enumerate(page):
            a = w.start + offset if i else p_start
            b = (page[i + 1].start + offset) if i + 1 < len(page) else p_end
            if b <= a:
                continue
            parts = []
            for j, t in enumerate(texts):
                if j == i:
                    pop = "\\fscx112\\fscy112\\t(0,90,\\fscx122\\fscy122)\\t(90,180,\\fscx112\\fscy112)" if st.get("pop") else ""
                    parts.append(f"{{\\c{_ass_color(st['accent'])}{pop}}}{t}{{\\r}}")
                else:
                    parts.append(t)
            lines.append(f"Dialogue: 0,{_ts(a)},{_ts(b)},Cap,,0,0,0,,{{{blur}}}" + sep.join(parts))
    return header + "\n".join(lines) + "\n"


def style_catalog() -> list[dict]:
    """Everything the web UI needs to preview a style live (sizes are fractions of output height)."""
    return [{"id": k, **v} for k, v in STYLES.items()]
