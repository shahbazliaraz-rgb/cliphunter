from app.ai.content import _heuristic, generate_content


def test_template_hashtags_skip_filler_words():
    t = "Alright, alright, about to do this. About time! Dragon dragon dragon, the dragon is down"
    tags = _heuristic(t, "Hype", None, "en")["hashtags"]
    assert "alright" not in tags and "about" not in tags
    assert "dragon" in tags
    assert all(" " not in x and "#" not in x for x in tags)


def test_template_is_deterministic_and_localized():
    a = generate_content("Не может быть, последний шанс!", "Funny", "", None, "ru")
    b = generate_content("Не может быть, последний шанс!", "Funny", "", None, "ru")
    assert a == b and a["source"] == "template"
    assert len(a["titles"]) == 3 and any("а" <= ch <= "я" for ch in "".join(a["titles"]).lower())
    az = generate_content("Inanılmaz!", "Hype", "", None, "az")
    assert az["titles"] != generate_content("Inanılmaz!", "Hype", "", None, "en")["titles"]
