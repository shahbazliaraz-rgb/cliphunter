import random

import pytest

from app.detection.base import Segment, Word
from app.detection.boundaries import BoundarySnapper, build_sentences, flatten_words


def make_transcript(spec):
    """spec: list of (start, sentence). Words get 0.3 s each with 0.05 s gaps."""
    segs = []
    for start, text in spec:
        words, t = [], start
        for w in text.split():
            words.append(Word(round(t, 3), round(t + 0.3, 3), w))
            t += 0.35
        segs.append(Segment(words[0].start, words[-1].end, text, words))
    return segs


SPEC = [
    (0.0, "Hey everyone welcome back."),
    (3.0, "Today we try the hardest level."),
    (10.0, "So let me tell you a story."),
    (13.0, "It was a long day!"),
    (20.0, "Wait what just happened?"),
    (22.0, "No way that was insane!"),
    (30.0, "Okay back to the game."),
]


def words_cut(snapper, t):
    return any(w.start < t < w.end for w in snapper.words)


def test_sentences_split_on_punctuation_and_pauses():
    segs = make_transcript(SPEC)
    sents = build_sentences(flatten_words(segs))
    assert [s.text.split()[0] for s in sents] == ["Hey", "Today", "So", "It", "Wait", "No", "Okay"]


def test_snap_moves_to_sentence_breaks():
    sn = BoundarySnapper(make_transcript(SPEC))
    s, e = sn.snap(20.6, 23.0, 40.0, tolerance=4, min_len=2, max_len=30, anchor=22.5)
    assert s <= 20.0 and s >= 19.8  # start of "Wait ..." minus padding
    assert e >= 23.7  # end of "... insane!"
    assert not words_cut(sn, s) and not words_cut(sn, e)


def test_snap_keeps_setup_before_anchor():
    sn = BoundarySnapper(make_transcript(SPEC))
    s, _ = sn.snap(21.0, 25.0, 40.0, tolerance=4, min_len=2, max_len=30, anchor=22.5)
    assert s < 20.1  # pulled back to include the setup sentence


def test_snap_respects_max_len():
    sn = BoundarySnapper(make_transcript(SPEC))
    s, e = sn.snap(0.0, 40.0, 40.0, tolerance=4, min_len=5, max_len=15, anchor=5)
    assert e - s <= 15 + 0.5
    assert not words_cut(sn, s) and not words_cut(sn, e)


def test_snap_extends_to_min_len():
    sn = BoundarySnapper(make_transcript(SPEC))
    s, e = sn.snap(20.0, 21.0, 40.0, tolerance=1, min_len=6, max_len=30, anchor=20.5)
    assert e - s >= 3.5  # extended by whole sentences
    assert not words_cut(sn, e)


def test_no_leading_dead_air():
    sn = BoundarySnapper(make_transcript(SPEC))
    s, _ = sn.snap(16.5, 24.0, 40.0, tolerance=1, min_len=2, max_len=30, anchor=22)
    assert s >= 19.5  # silence 15-20 s is skipped


def test_skips_orphan_tail_sentence():
    spec = [(0.0, "And then my neighbor saw me."), (2.2, "True story."), (8.0, "Wait did I walk into the wall?")]
    sn = BoundarySnapper(make_transcript(spec))
    s, _ = sn.snap(4.0, 12.0, 20.0, tolerance=4, min_len=2, max_len=30, anchor=9)
    assert s >= 7.8


def test_no_transcript_returns_input():
    sn = BoundarySnapper([])
    assert sn.snap(5.0, 15.0, 40.0) == (5.0, 15.0)


@pytest.mark.parametrize("seed", range(40))
def test_never_cuts_words_property(seed):
    rng = random.Random(seed)
    spec, t = [], 0.0
    for _ in range(rng.randint(5, 40)):
        n = rng.randint(1, 12)
        text = " ".join(rng.choice(["go", "wow", "this", "is", "insane", "what", "no", "yes"]) for _ in range(n))
        text += rng.choice([".", "!", "?", "", ","])
        spec.append((round(t, 2), text))
        t += n * 0.35 + rng.uniform(0.0, 3.0)
    duration = t + 5
    sn = BoundarySnapper(make_transcript(spec))
    for _ in range(25):
        a = rng.uniform(0, duration - 1)
        b = min(duration, a + rng.uniform(1, 60))
        s, e = sn.snap(a, b, duration, tolerance=rng.uniform(0.5, 6), min_len=rng.uniform(1, 10),
                       max_len=rng.uniform(15, 90), anchor=(a + b) / 2)
        assert 0 <= s < e <= duration
        assert not words_cut(sn, s), (s, a, b)
        assert not words_cut(sn, e), (e, a, b)
