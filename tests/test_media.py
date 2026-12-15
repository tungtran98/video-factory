"""Render smoke test with ffmpeg-generated inputs (no network)."""
from pathlib import Path

from yf import media, render


def _tone(path: Path, seconds: float):
    media.run(["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-ac", "1", "-ar", "48000",
               str(path)])


def _clip(path: Path, seconds: float):
    media.run(["-f", "lavfi", "-i", f"testsrc2=size=1280x720:rate=30:duration={seconds}",
               "-c:v", "libx264", "-preset", "ultrafast", str(path)])


def test_render_long_and_short(tmp_path):
    a1, a2, clip = tmp_path / "a1.wav", tmp_path / "a2.wav", tmp_path / "c.mp4"
    _tone(a1, 2.0)
    _tone(a2, 1.5)
    _clip(clip, 6.0)
    words = [{"w": "hello", "s": 0.1, "e": 0.5}, {"w": "world", "s": 0.6, "e": 1.0}]
    scenes = [{"wav": a1, "words": words, "duration": 2.0, "clips": [{"path": clip, "seconds": 6.0}]},
              {"wav": a2, "words": words, "duration": 1.5, "clips": []}]
    out = tmp_path / "long.mp4"
    render.render(scenes, out, tmp_path / "w1", portrait=False, cut_seconds=1.0, caption_words=3, log=lambda m: None)
    info = media.probe(out)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    assert (v["width"], v["height"]) == (1920, 1080)
    assert abs(float(info["format"]["duration"]) - 4.0) < 0.3  # 2.0 + 1.5 + 2 gaps of 0.25
    import subprocess
    vol = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(out), "-af", "ebur128", "-vn", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    integrated = float(vol.rsplit("I:", 1)[1].split("LUFS")[0])
    assert -17 < integrated < -11  # loudness normalised near -14 LUFS

    short = tmp_path / "short.mp4"
    render.render(scenes, short, tmp_path / "w2", portrait=True, cut_seconds=1.0, caption_words=2, log=lambda m: None)
    v = next(s for s in media.probe(short)["streams"] if s["codec_type"] == "video")
    assert (v["width"], v["height"]) == (1080, 1920)


def test_thumbnail(tmp_path):
    from PIL import Image
    out = render.thumbnail("The Collapse Nobody Saw", tmp_path / "t.jpg")
    img = Image.open(out)
    assert img.size == (1280, 720) and out.stat().st_size < 2_000_000
