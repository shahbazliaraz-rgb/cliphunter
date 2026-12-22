import numpy as np

from app.detection.base import HZ, SignalEvent, SignalResult, bump, n_samples, spike_score
from app.detection.scoring import ScoringParams, classify, find_highlights, fuse

DUR = 600.0


def flat(n, v=0.05):
    return np.full(n, v, np.float32)


def signals_with_peaks(peaks):
    """peaks: list of (time, {signal: strength})"""
    n = n_samples(DUR)
    out = {name: flat(n) for name in ("audio", "chat", "transcript", "visual")}
    for t, strengths in peaks:
        for name, s in strengths.items():
            out[name] = np.maximum(out[name], bump(n, t - 3, t + 3, s))
    return {k: SignalResult(k, v) for k, v in out.items()}


def test_spike_score_flags_outliers_only():
    rng = np.random.default_rng(0)
    x = rng.normal(10, 1, 4000)
    x[2000:2010] += 12
    s = spike_score(x)
    assert s[2000:2010].min() > 0.8
    assert np.median(s) < 0.05


def test_fuse_renormalizes_missing_signals():
    n = n_samples(DUR)
    only_chat = {"chat": SignalResult("chat", bump(n, 100, 110, 1.0))}
    hype, tracks = fuse(only_chat, {"audio": 1, "chat": 1, "transcript": 1}, DUR, smoothing=0)
    assert set(tracks) == {"chat"}
    assert hype[105 * HZ] > 0.9


def test_zero_weight_disables_signal():
    res = signals_with_peaks([(100, {"audio": 1.0})])
    hype, tracks = fuse(res, {"audio": 0.0, "chat": 1, "transcript": 1, "visual": 1}, DUR)
    assert "audio" not in tracks
    assert hype[100 * HZ] < 0.2


def test_agreement_beats_single_signal():
    res = signals_with_peaks([(100, {"audio": 0.9}), (300, {"audio": 0.9, "chat": 0.9, "transcript": 0.9})])
    hype, _ = fuse(res, {"audio": 1, "chat": 1, "transcript": 1, "visual": 1}, DUR)
    assert hype[300 * HZ] > hype[100 * HZ] * 2


def test_find_highlights_ranks_by_strength():
    res = signals_with_peaks([
        (100, {"audio": 0.6, "chat": 0.6}),
        (300, {"audio": 1.0, "chat": 1.0, "transcript": 1.0}),
        (500, {"chat": 0.8, "transcript": 0.7}),
    ])
    hl, _ = find_highlights(res, DUR, ScoringParams())
    assert len(hl) == 3
    assert hl[0].start <= 300 <= hl[0].end
    assert [h.rank for h in hl] == [1, 2, 3]
    assert all(hl[i].score >= hl[i + 1].score for i in range(len(hl) - 1))


def test_highlight_lengths_within_limits():
    res = signals_with_peaks([(t, {"audio": 0.9, "chat": 0.9}) for t in (60, 200, 350, 520)])
    p = ScoringParams(min_len=10, max_len=40)
    hl, _ = find_highlights(res, DUR, p)
    assert hl
    for h in hl:
        assert p.min_len - 0.5 <= h.end - h.start <= p.max_len + 0.5
        assert 0 <= h.start < h.end <= DUR


def test_highlights_do_not_overlap():
    res = signals_with_peaks([(100, {"audio": 1.0, "chat": 1.0}), (112, {"audio": 0.8, "chat": 0.8}),
                              (124, {"audio": 0.7, "chat": 0.7})])
    hl, _ = find_highlights(res, DUR, ScoringParams(min_gap=5))
    spans = sorted((h.start, h.end) for h in hl)
    for (a0, a1), (b0, b1) in zip(spans, spans[1:]):
        assert a1 <= b0 + 0.5


def test_quiet_stream_has_no_highlights():
    n = n_samples(DUR)
    res = {k: SignalResult(k, flat(n, 0.02)) for k in ("audio", "chat")}
    hl, _ = find_highlights(res, DUR, ScoringParams())
    assert hl == []


def test_max_highlights_cap():
    res = signals_with_peaks([(t, {"audio": 0.9, "chat": 0.9}) for t in range(30, 590, 40)])
    hl, _ = find_highlights(res, DUR, ScoringParams(max_highlights=5))
    assert len(hl) == 5


def test_classify_prefers_ai_category_and_reason():
    n = n_samples(DUR)
    res = {
        "chat": SignalResult("chat", bump(n, 100, 110, 0.8), sub_tracks={"emote_hype": bump(n, 100, 110, 0.6)}),
        "transcript": SignalResult("transcript", bump(n, 100, 110, 0.9), events=[
            SignalEvent(100, 110, 0.9, "Funny", "transcript", category="Funny", reason="He roasts his own aim", quote="I can't aim")]),
    }
    cat, reason, quote, _ = classify(res, 98, 112, n)
    assert cat == "Funny"
    assert reason == "He roasts his own aim"
    assert quote == "I can't aim"


def test_classify_uses_subtracks_without_ai():
    n = n_samples(DUR)
    res = {"audio": SignalResult("audio", bump(n, 100, 110, 0.8), sub_tracks={"laughter": bump(n, 100, 110, 0.9)})}
    cat, reason, _, _ = classify(res, 98, 112, n)
    assert cat == "Funny"
    assert "laughter" in reason


def test_params_from_dict_merges_weights():
    p = ScoringParams.from_dict({"weights": {"chat": 2.0}, "max_len": 45})
    assert p.weights["chat"] == 2.0 and p.weights["audio"] == 1.0 and p.max_len == 45.0
