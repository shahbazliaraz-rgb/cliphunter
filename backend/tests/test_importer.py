import http.server
import subprocess
import threading
from functools import partial

import pytest

from app import importer
from app.importer import ImportFailed, attempts, check_public, clean_url, explain, is_youtube


@pytest.mark.parametrize("pasted,expected", [
    ("https://youtu.be/abc?si=x", "https://youtu.be/abc?si=x"),
    ("  www.youtube.com/watch?v=abc ", "https://www.youtube.com/watch?v=abc"),
    ("Смотри: https://www.youtube.com/shorts/abc.", "https://www.youtube.com/shorts/abc"),
    ("vimeo.com/123", "https://vimeo.com/123"),
])
def test_clean_url(pasted, expected):
    assert clean_url(pasted) == expected


@pytest.mark.parametrize("bad", ["", "hello", "file:///etc/passwd", "ftp://a.b/c", "https://localhost/x"])
def test_clean_url_refuses(bad):
    with pytest.raises(ValueError):
        clean_url(bad)


@pytest.mark.parametrize("url", ["http://127.0.0.1/a.mp4", "http://192.168.1.5/a.mp4", "http://169.254.169.254/latest", "http://[::1]/a"])
def test_local_addresses_refused(url):
    with pytest.raises(ValueError):
        check_public(url)


def test_youtube_detection():
    assert is_youtube("https://m.youtube.com/watch?v=1") and is_youtube("https://youtu.be/1")
    assert not is_youtube("https://notyoutube.com/1") and not is_youtube("https://evil.com/?youtube.com")
    assert len(attempts("https://youtu.be/1")) == 3


@pytest.mark.parametrize("raw,word,final", [
    ("ERROR: [youtube] x: Sign in to confirm you’re not a bot. Use --cookies", "not a bot", False),
    ("ERROR: [youtube] x: Private video. Sign in if you've been granted access", "private", True),
    ("LIVE_NOW", "live", True),
    ("ERROR: Unsupported URL: https://a.b", "No video", True),
    ("ERROR: something odd", "something odd", False),
])
def test_explain(raw, word, final):
    msg, f = explain(raw)
    assert word in msg and f is final


@pytest.fixture
def site(tmp_path, monkeypatch):
    root = tmp_path / "site"
    root.mkdir()
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=320x180:d=2", "-f", "lavfi", "-i", "sine=d=2",
                    "-shortest", "-pix_fmt", "yuv420p", str(root / "clip.mp4")], check=True)
    (root / "page.html").write_text('<html><title>My stream</title><video src="clip.mp4"></video></html>')
    (root / "empty.html").write_text("<html><title>Nothing</title></html>")
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), partial(http.server.SimpleHTTPRequestHandler, directory=str(root)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(importer.get_settings(), "import_allow_private", True)
    monkeypatch.setattr(importer.get_settings(), "ytdlp_auto_update", False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def test_download_direct_link_and_page(site, tmp_path):
    for i, name in enumerate(("clip.mp4", "page.html")):
        path, chat, title = importer.download_url(f"{site}/{name}", tmp_path / str(i), lambda f, m: None)
        assert path.stat().st_size > 1000 and chat is None and title


def test_page_without_video(site, tmp_path):
    with pytest.raises(ImportFailed, match="No video"):
        importer.download_url(f"{site}/empty.html", tmp_path / "x", lambda f, m: None)


def test_falls_through_routes_then_updates(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(importer, "check_public", lambda u: None)
    monkeypatch.setattr(importer, "update_ytdlp", lambda: calls.append("update") or True)

    def run(job, progress):
        calls.append(job.get("extractor_args", {}).get("youtube", {}).get("player_client", ["default"])[0])
        return {"error": None, "path": str(tmp_path / "v.mp4"), "title": "T"} if "update" in calls else {"error": "HTTP Error 403: Forbidden"}

    monkeypatch.setattr(importer, "_run", run)
    assert importer.download_url("https://youtu.be/abc", tmp_path, lambda f, m: None)[2] == "T"
    assert calls == ["default", "tv", "android_vr", "update", "default"]
