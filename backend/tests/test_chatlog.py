import json

from app.detection.chatlog import parse_chat_bytes
from app.detection.lexicon import chat_categories, is_clip_request, speech_categories


def test_twitchdownloader_json():
    data = {"comments": [{"content_offset_seconds": 12.5, "commenter": {"display_name": "a"}, "message": {"body": "KEKW"}},
                         {"content_offset_seconds": 3, "commenter": {"display_name": "b"}, "message": {"body": "hi"}}]}
    msgs = parse_chat_bytes(json.dumps(data).encode())
    assert [m["t"] for m in msgs] == [3, 12.5] and msgs[1]["text"] == "KEKW"


def test_ytdlp_live_chat_jsonl():
    line = {"replayChatItemAction": {"videoOffsetTimeMsec": "61500", "actions": [{"addChatItemAction": {"item": {
        "liveChatTextMessageRenderer": {"message": {"runs": [{"text": "lets go "}, {"emoji": {"shortcuts": [":fire:"]}}]},
                                        "authorName": {"simpleText": "x"}}}}}]}}
    msgs = parse_chat_bytes((json.dumps(line) + "\n" + json.dumps(line)).encode())
    assert len(msgs) == 2 and msgs[0]["t"] == 61.5 and msgs[0]["text"] == "lets go fire"


def test_plain_text_and_csv():
    txt = "[0:01:05] alice: POG\n[00:02:00] <bob> clip it\nnot a line"
    msgs = parse_chat_bytes(txt.encode())
    assert [(m["t"], m["user"]) for m in msgs] == [(65.0, "alice"), (120.0, "bob")]
    csv_data = "time,user,message\n10,a,LUL\n5,b,W\n"
    assert [m["text"] for m in parse_chat_bytes(csv_data.encode(), "chat.csv")] == ["W", "LUL"]


def test_lexicons_multilingual():
    assert chat_categories("KEKW KEKW LUL")["Funny"] == 3
    assert chat_categories("Pog W")["Hype"] == 2
    assert is_clip_request("CLIP IT NOW") and not is_clip_request("nice")
    assert "Hype" in speech_categories("Не может быть! Давай!")
    assert "Wholesome" in speech_categories("Təşəkkür edirəm, sizi sevirəm")
