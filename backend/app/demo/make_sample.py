"""Generate a short synthetic "livestream" for demo mode and tests.

3 minutes, 1280x720: a facecam box + "gameplay", TTS commentary (espeak-ng), laughter, a clutch
moment with shouting + music drop + fast motion, a rage moment, a wholesome thank-you, and a
TwitchDownloader-format chat replay that reacts to each moment. A word-timed transcript of the
script is written too, so the demo works even where no Whisper model can be downloaded.

Usage: python -m app.demo.make_sample OUT_DIR
"""
from __future__ import annotations

import json
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

SR = 22050
DURATION = 180.0
FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
]

# (time, text, style)   style: normal | loud | angry | laugh | soft
SCRIPT: list[tuple[float, str, str]] = [
    (0.6, "Hey everyone, welcome back to the stream!", "normal"),
    (4.2, "Today we are finally trying the hardest level in the game.", "normal"),
    (9.0, "Let me know in chat how you are all doing.", "normal"),
    (14.0, "Okay, so the plan is simple. We go left, grab the key, and avoid the boss.", "normal"),
    (21.5, "I have been practicing this all week, so I feel pretty good about it.", "normal"),
    (31.0, "So let me tell you a story about what happened yesterday.", "normal"),
    (35.0, "I was walking my dog, and he saw a squirrel and just took off.", "normal"),
    (40.5, "I ended up running through the whole park in my slippers.", "normal"),
    (45.5, "And then my neighbor saw me and started filming. True story.", "normal"),
    (56.0, "Wait, did I just walk straight into the wall?", "loud"),
        (62.4, "I can't, that is so funny! Ha ha ha!", "laugh"),
    (68.5, "Okay, okay, focus. Back to the run.", "normal"),
    (74.0, "Grab the key, jump over the spikes, nice and easy.", "normal"),
    (81.0, "The boss is coming up, everybody stay calm.", "normal"),
    (87.5, "He has one health bar left. I have one hit point left. This is it.", "normal"),
    (95.0, "Here we go, last chance.", "normal"),
    (100.4, "NO WAY! NO WAY! LET'S GO!", "loud"),
    (104.2, "That was insane! One hit point! Clutch!", "loud"),
    (109.0, "Chat, did you see that? Unbelievable!", "loud"),
    (115.0, "Alright, next level. Let's see what this one is about.", "normal"),
    (122.0, "Hmm, this looks tricky. Lots of moving platforms.", "normal"),
    (130.0, "Careful, careful, careful.", "soft"),
    (139.4, "Are you kidding me? This game is so broken!", "angry"),
    (143.6, "I was on the platform! Come on! Seriously!", "angry"),
    (150.0, "Okay, I need a second. Deep breath.", "soft"),
    (154.0, "Thank you so much for the subs, you guys are amazing.", "normal"),
    (158.6, "I love this community, it really means a lot to me.", "normal"),
    (164.0, "Seriously, thank you for being here every day.", "normal"),
    (170.0, "That's it for today, see you all tomorrow. Bye!", "normal"),
]

STYLE_ARGS = {
    "normal": ["-s", "165", "-p", "45", "-a", "110"],
    "soft": ["-s", "150", "-p", "40", "-a", "70"],
    "loud": ["-s", "185", "-p", "80", "-a", "200"],
    "angry": ["-s", "175", "-p", "65", "-a", "200"],
    "laugh": ["-s", "260", "-p", "90", "-a", "170"],
}

# Scenes: (start, end, lavfi source, hue)
SCENES = [
    (0, 30, "testsrc2", 0), (30, 55, "testsrc2", 120), (55, 66, "life", 0), (66, 100, "testsrc2", 240),
    (100, 110, "mandelbrot", 0), (110, 139, "testsrc2", 60), (139, 148, "cellauto", 0), (148, 180, "testsrc2", 300),
]


def _tts(text: str, style: str, tmp: Path) -> np.ndarray:
    out = tmp / f"tts_{abs(hash((text, style)))}.wav"
    subprocess.run(["espeak-ng", "-v", "en-us", *STYLE_ARGS[style], "-w", str(out), text], check=True, capture_output=True)
    y, sr = sf.read(str(out), dtype="float32")
    if y.ndim > 1:
        y = y.mean(axis=1)
    if sr != SR:
        y = np.interp(np.linspace(0, len(y), int(len(y) * SR / sr), endpoint=False), np.arange(len(y)), y).astype(np.float32)
    return y


def _voiced_span(y: np.ndarray) -> tuple[int, int]:
    env = np.abs(y)
    idx = np.where(env > 0.02 * env.max())[0]
    return (int(idx[0]), int(idx[-1])) if len(idx) else (0, len(y))


def _noise(n: int, rng: np.random.Generator) -> np.ndarray:
    white = rng.standard_normal(n).astype(np.float32)
    # cheap pink-ish noise
    b = np.cumsum(white)
    b -= np.convolve(b, np.ones(400) / 400, mode="same")
    return (b / (np.abs(b).max() + 1e-9)).astype(np.float32)


def build_audio(tmp: Path, rng: np.random.Generator) -> tuple[np.ndarray, list[dict]]:
    n = int(DURATION * SR)
    mix = 0.025 * _noise(n, rng)  # game ambience
    segments = []
    for t, text, style in SCRIPT:
        y = _tts(text, style, tmp)
        a = int(t * SR)
        b = min(n, a + len(y))
        gain = {"loud": 1.0, "angry": 0.95, "laugh": 0.5, "soft": 0.3, "normal": 0.45}[style]
        mix[a:b] += gain * y[: b - a] / (np.abs(y).max() + 1e-9)
        v0, v1 = _voiced_span(y)
        s0, s1 = t + v0 / SR, t + v1 / SR
        words = text.split()
        weights = np.array([len(w) + 2 for w in words], np.float64)
        bounds = s0 + np.concatenate([[0], np.cumsum(weights)]) / weights.sum() * (s1 - s0)
        segments.append({
            "start": round(s0, 3), "end": round(s1, 3), "text": text,
            "words": [{"start": round(float(bounds[i]), 3), "end": round(float(bounds[i + 1]) - 0.02, 3), "word": w, "prob": 0.99}
                      for i, w in enumerate(words)],
        })

    tt = np.arange(n) / SR
    # Laughter: periodic voiced+breathy "ha" bursts (~5 per second) from 59.5 to 66 s
    t_burst = 59.5
    while t_burst < 66.0:
        dur = float(rng.uniform(0.09, 0.13))
        a, b = int(t_burst * SR), int((t_burst + dur) * SR)
        tb = np.arange(b - a) / SR
        f0 = float(rng.uniform(240, 330))
        env = np.sin(np.pi * tb / dur) ** 1.5
        voice = sum(np.sin(2 * np.pi * f0 * k * tb) / k for k in range(1, 6))
        mix[a:b] += 0.55 * env * (0.6 * voice / 2.3 + 0.4 * _noise(b - a, rng))
        t_burst += dur + float(rng.uniform(0.07, 0.11))
    # Clutch: crowd cheer + music drop (kick + bass) at 100.3-110 s
    cm = (tt >= 100.3) & (tt <= 110.0)
    mix[cm] += 0.25 * _noise(int(cm.sum()), rng)
    beat = (tt - 100.3) % 0.47
    kick = np.sin(2 * np.pi * (55 + 90 * np.exp(-beat * 30)) * beat) * np.exp(-beat * 9)
    mix[cm] += 0.9 * kick[cm]
    mix[cm] += 0.35 * np.sin(2 * np.pi * 49 * tt[cm])
    # Rage: desk slam at 141.2 s
    slam = (tt >= 141.2) & (tt <= 141.5)
    mix[slam] += 0.9 * _noise(int(slam.sum()), rng) * np.exp(-(tt[slam] - 141.2) * 15)

    mix = np.clip(mix / max(1.0, np.abs(mix).max() / 0.95), -1, 1).astype(np.float32)
    return mix, segments


def build_chat(rng: random.Random) -> dict:
    users = [f"viewer_{i}" for i in range(180)] + ["NightOwl", "PixelPanda", "GG_Gary", "modbot", "LunaLoot", "Kira_42"]
    calm = ["hi", "hello", "nice", "gl", "what game is this?", "hey!", "o7", "first time here", "pretty chill", "lol",
            "how long have you been streaming?", "good luck", "ez", "nice run", "W stream", "hype"]
    spikes = [
        (36, 50, 1.4, ["LOL", "the slippers KEKW", "true story", "LUL", "🤣", "your poor neighbor"]),
        (57, 70, 7.0, ["KEKW", "KEKW KEKW", "LUL", "OMEGALUL", "LMAO the wall", "😂😂", "he walked into the wall KEKW", "ICANT", "clip it"]),
        (100.5, 114, 9.0, ["POG", "PogChamp", "W", "WWW", "LETS GOOO", "CLIP IT", "clip that", "CLUTCH", "1 HP POG", "insane", "🔥🔥", "Pog"]),
        (140, 150, 4.5, ["F", "rip", "F in chat", "KEKW broken", "LUL", "💀", "throw", "Madge", "it's rigged"]),
        (154.5, 168, 3.5, ["<3", "❤️", "love you", "wholesome", "<3 <3", "🥰", "we love you", "thank YOU"]),
    ]
    comments = []
    t = 0.0
    while t < DURATION:
        t += rng.expovariate(0.6)
        comments.append((t, rng.choice(users), rng.choice(calm)))
    for a, b, rate, msgs in spikes:
        t = a
        while t < b:
            t += rng.expovariate(rate)
            comments.append((t, rng.choice(users), rng.choice(msgs)))
    comments.sort()
    return {"video": {"title": "ClipHunter demo stream", "length": DURATION},
            "comments": [{"content_offset_seconds": round(t, 3), "commenter": {"display_name": u}, "message": {"body": m}}
                         for t, u, m in comments if t < DURATION]}


def build_video(audio_wav: Path, out: Path) -> None:
    font = next((f for f in FONT_CANDIDATES if Path(f).exists()), None)
    inputs, filters = [], []
    for i, (a, b, src, hue) in enumerate(SCENES):
        d = b - a
        if src == "testsrc2":
            spec = f"testsrc2=s=1280x720:r=30:d={d}"
        elif src == "mandelbrot":
            spec = f"mandelbrot=s=1280x720:r=30:end_scale=0.0001:maxiter=200"
        elif src == "life":
            spec = "life=s=320x180:r=30:mold=10:ratio=0.35:death_color=#101030:life_color=#ff8040,scale=1280:720:flags=neighbor"
        else:
            spec = "cellauto=s=320x180:r=30:rule=110,scale=1280:720:flags=neighbor"
        inputs += ["-f", "lavfi", "-t", str(d), "-i", spec]
        fl = f"[{i}:v]trim=duration={d},setpts=PTS-STARTPTS,fps=30,scale=1280:720,format=yuv420p"
        if hue:
            fl += f",hue=h={hue}"
        if src == "mandelbrot":
            fl += ",hue=h=t*180:s=2"
        filters.append(fl + f"[v{i}]")
    concat = "".join(f"[v{i}]" for i in range(len(SCENES))) + f"concat=n={len(SCENES)}:v=1:a=0[base]"
    over = "[base]drawbox=x=24:y=24:w=300:h=200:color=0x1a1a2e@1:t=fill,drawbox=x=24:y=24:w=300:h=200:color=0xa78bfa@1:t=4"
    if font:
        over += (f",drawtext=fontfile={font}:text='FACECAM':x=24+150-tw/2:y=24+100-th/2:fontsize=34:fontcolor=white"
                 f",drawtext=fontfile={font}:text='● LIVE  %{{pts\\:hms}}':x=w-tw-30:y=30:fontsize=30:fontcolor=white:box=1:boxcolor=0xe11d48@0.85:boxborderw=10")
    over += "[vout]"
    graph = ";".join(filters + [concat, over])
    cmd = ["ffmpeg", "-y", "-v", "error", *inputs, "-i", str(audio_wav), "-filter_complex", graph, "-map", "[vout]",
           "-map", f"{len(SCENES)}:a", "-c:v", "libx264", "-preset", "veryfast", "-crf", "30", "-c:a", "aac", "-b:a", "128k",
           "-t", str(DURATION), "-movflags", "+faststart", str(out)]
    subprocess.run(cmd, check=True)


def make_sample(out_dir: Path, seed: int = 7) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    if shutil.which("espeak-ng") is None:
        raise RuntimeError("espeak-ng is required to synthesize the demo stream")
    np_rng = np.random.default_rng(seed)
    py_rng = random.Random(seed)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        audio, segments = build_audio(tmp, np_rng)
        wav = tmp / "audio.wav"
        sf.write(str(wav), audio, SR)
        video = out_dir / "demo_stream.mp4"
        build_video(wav, video)
    chat = build_chat(py_rng)
    (out_dir / "demo_chat.json").write_text(json.dumps(chat, ensure_ascii=False))
    (out_dir / "demo_transcript.json").write_text(json.dumps({"language": "en", "segments": segments}, ensure_ascii=False))
    return {"video": str(video), "chat": str(out_dir / "demo_chat.json"), "transcript": str(out_dir / "demo_transcript.json")}


if __name__ == "__main__":
    print(json.dumps(make_sample(Path(sys.argv[1] if len(sys.argv) > 1 else "sample")), indent=2))
