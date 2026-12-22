"""Smart clip boundaries.

Clips must start and end at natural sentence breaks and never cut a word. Given a rough
[start, end] window from the hype curve, we snap:

* start → back to the nearest sentence start (keeps the setup), else the start of a silence gap
* end   → forward to the nearest sentence end (keeps the punchline), else the end of a word

The invariant tested in ``tests/test_boundaries.py``: no returned boundary lies strictly inside a word.
"""
from __future__ import annotations

import bisect
from dataclasses import dataclass

from .base import Segment, Word

SENTENCE_END = (".", "!", "?", "…", "。", "！", "？")
GAP_BREAK = 0.8  # a pause this long counts as a sentence break even without punctuation
PAD_BEFORE = 0.15
PAD_AFTER = 0.30
LEAD_SILENCE = 1.0  # max silence allowed before the first word of a clip


def _r(t: float, duration: float) -> float:
    return min(max(0.0, round(t, 3)), duration)


@dataclass
class Sentence:
    start: float
    end: float
    text: str


def flatten_words(segments: list[Segment]) -> list[Word]:
    words: list[Word] = []
    for seg in segments:
        if seg.words:
            words.extend(seg.words)
        elif seg.text.strip():
            # No word timings: treat the whole segment as one unbreakable unit.
            words.append(Word(seg.start, seg.end, seg.text.strip()))
    words.sort(key=lambda w: w.start)
    return words


def build_sentences(words: list[Word]) -> list[Sentence]:
    sentences: list[Sentence] = []
    cur: list[Word] = []
    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        ends = w.word.strip().endswith(SENTENCE_END)
        gap = (nxt.start - w.end) if nxt else 999.0
        if ends or gap >= GAP_BREAK or nxt is None:
            sentences.append(Sentence(cur[0].start, cur[-1].end, " ".join(x.word.strip() for x in cur)))
            cur = []
    return sentences


class BoundarySnapper:
    def __init__(self, segments: list[Segment]):
        self.words = flatten_words(segments)
        self.sentences = build_sentences(self.words)
        self.s_starts = [s.start for s in self.sentences]
        self.s_ends = [s.end for s in self.sentences]
        self.w_starts = [w.start for w in self.words]

    # -- helpers ---------------------------------------------------------------------------
    def word_at(self, t: float) -> Word | None:
        """Word strictly containing t, if any."""
        i = bisect.bisect_right(self.w_starts, t) - 1
        if 0 <= i < len(self.words):
            w = self.words[i]
            if w.start < t < w.end:
                return w
        return None

    def prev_word_end(self, t: float) -> float:
        i = bisect.bisect_right(self.w_starts, t) - 1
        while i >= 0:
            if self.words[i].end <= t:
                return self.words[i].end
            i -= 1
        return 0.0

    def next_word_start(self, t: float) -> float | None:
        i = bisect.bisect_left(self.w_starts, t)
        return self.words[i].start if i < len(self.words) else None

    def _safe(self, t: float, direction: int) -> float:
        """Move t out of any word it falls inside (direction -1 → word start, +1 → word end)."""
        w = self.word_at(t)
        if w is None:
            return t
        return w.start if direction < 0 else w.end

    # -- main API --------------------------------------------------------------------------
    def snap(
        self,
        start: float,
        end: float,
        duration: float,
        *,
        tolerance: float = 4.0,
        min_len: float = 8.0,
        max_len: float = 90.0,
        anchor: float | None = None,
    ) -> tuple[float, float]:
        start, end = max(0.0, start), min(duration, end)
        anchor = anchor if anchor is not None else (start + end) / 2
        if not self.words:
            return _r(start, duration), _r(end, duration)

        # Start: latest sentence start in [start - tol, start + tol/2], preferring earlier (setup).
        new_start = start
        lo = bisect.bisect_left(self.s_starts, start - tolerance)
        hi = bisect.bisect_right(self.s_starts, min(start + tolerance / 2, anchor))
        if hi > lo:
            cands = self.s_starts[lo:hi]
            before = [c for c in cands if c <= start]
            new_start = before[-1] if before else cands[0]
        else:
            new_start = self._safe(start, -1)

        # Don't open on the orphaned tail of the previous topic: if the sentence we start on ends before
        # the rough start and is followed by a real pause, begin at the next sentence instead.
        i = bisect.bisect_left(self.s_starts, new_start - 1e-6)
        while (i + 1 < len(self.sentences) and abs(self.s_starts[i] - new_start) < 1e-6
               and self.s_ends[i] < start and self.s_starts[i + 1] <= anchor
               and self.s_starts[i + 1] - self.s_ends[i] >= 1.2):
            i += 1
            new_start = self.s_starts[i]

        # End: earliest sentence end in [end - tol/2, end + tol] that keeps the anchor.
        new_end = end
        lo = bisect.bisect_left(self.s_ends, max(end - tolerance / 2, anchor))
        hi = bisect.bisect_right(self.s_ends, end + tolerance)
        if hi > lo:
            cands = self.s_ends[lo:hi]
            after = [c for c in cands if c >= end]
            new_end = after[0] if after else cands[-1]
        else:
            new_end = self._safe(end, +1)

        # Enforce max length: pull the end back to a sentence end, else a word end.
        if new_end - new_start > max_len:
            limit = new_start + max_len
            j = bisect.bisect_right(self.s_ends, limit) - 1
            if j >= 0 and self.s_ends[j] > max(new_start + min_len, anchor):
                new_end = self.s_ends[j]
            else:
                new_end = self._safe(limit, -1)
                if new_end <= new_start:
                    new_end = limit

        # Enforce min length: extend the end by whole sentences, else by whole words.
        while new_end - new_start < min_len and new_end < duration:
            j = bisect.bisect_right(self.s_ends, new_end + 1e-6)
            if j < len(self.s_ends) and self.s_ends[j] - new_start <= max_len:
                new_end = self.s_ends[j]
            else:
                new_end = self._safe(min(duration, new_start + min_len), +1)
                break

        # Breathing room without touching neighbouring words.
        # No dead air at the start: if speech begins well after the cut, start just before it.
        nws_start = self.next_word_start(new_start)
        if nws_start is not None and nws_start - new_start > LEAD_SILENCE and nws_start < anchor:
            new_start = nws_start
        new_start = max(0.0, new_start - PAD_BEFORE, self.prev_word_end(new_start))
        nws = self.next_word_start(new_end)
        padded_end = min(duration, new_end + PAD_AFTER)
        if nws is None or nws >= padded_end:
            new_end = padded_end
        elif nws > new_end:
            new_end = nws

        new_start = self._safe(new_start, -1)
        new_end = self._safe(new_end, +1)
        new_start, new_end = max(0.0, new_start), min(duration, new_end)
        if new_end <= new_start:
            return _r(start, duration), _r(end, duration)
        return _r(new_start, duration), _r(new_end, duration)

    def is_clean(self, t: float) -> bool:
        return self.word_at(t) is None
