import numpy as np
import pytest

from app.detection.base import SignalEvent, SignalResult
from app.detection.scoring import classify

N = 60


def _results(said: str | None, emote: str | None) -> dict[str, SignalResult]:
    loud = np.zeros(N, np.float32)
    loud[20:40] = 1.0
    audio = SignalResult("audio", loud, {"scream": loud}, [SignalEvent(10, 15, 1.0, "Shouting", "audio", "Hype"),
                                                         SignalEvent(16, 20, 1.0, "Shouting", "audio", "Hype")])
    out = {"audio": audio}
    if emote:
        out["chat"] = SignalResult("chat", loud, {emote: 0.7 * loud})
    if said:
        out["transcript"] = SignalResult("transcript", loud, {}, [SignalEvent(10, 20, 0.8, f"{said} phrase", "transcript", said)])
    return out


@pytest.mark.parametrize("said,emote,expected", [
    ("Rage", "emote_rage", "Rage"),
    ("Rage", None, "Rage"),
    ("Hype", "emote_hype", "Hype"),
    (None, "emote_hype", "Hype"),
    (None, "emote_rage", "Rage"),
    (None, None, "Hype"),  # nothing but volume: keep the old default
])
def test_shouting_follows_words_and_chat(said, emote, expected):
    assert classify(_results(said, emote), 8, 22, N)[0] == expected
