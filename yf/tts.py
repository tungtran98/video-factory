"""Narration with word timings via edge-tts (free Microsoft neural voices)."""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

from . import media

BACKOFF = [0, 3, 8, 15, 30, 60, 90]
SYNTH_TIMEOUT = 120  # seconds per scene, hard limit


class TTSError(RuntimeError):
    pass


def _synth_once(text: str, voice: str, rate: str, mp3: Path) -> list[dict]:
    """Synthesize in a child process with a hard timeout: edge-tts can hang forever on a dead socket."""
    import subprocess
    import sys
    words_file = mp3.with_suffix(".words.json")
    words_file.unlink(missing_ok=True)
    try:
        p = subprocess.run([sys.executable, "-X", "utf8", "-m", "yf.tts", voice, rate, str(mp3), str(words_file)],
                           input=text, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=SYNTH_TIMEOUT, cwd=str(Path(__file__).resolve().parent.parent))
    except subprocess.TimeoutExpired as e:
        raise TTSError(f"edge-tts timed out after {SYNTH_TIMEOUT}s") from e
    if p.returncode != 0 or not words_file.exists():
        raise TTSError(f"edge-tts worker failed: {(p.stderr or '').strip()[-300:]}")
    words = json.loads(words_file.read_text(encoding="utf-8"))
    words_file.unlink(missing_ok=True)
    return words


def _worker(voice: str, rate: str, mp3: Path, words_file: Path, text: str) -> None:
    import edge_tts
    words = []
    comm = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary",
                                connect_timeout=15, receive_timeout=45)
    with mp3.open("wb") as f:
        for chunk in comm.stream_sync():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start = chunk["offset"] / 10_000_000
                words.append({"w": chunk["text"], "s": round(start, 3),
                              "e": round(start + chunk["duration"] / 10_000_000, 3)})
    words_file.write_text(json.dumps(words), encoding="utf-8")


def synth(text: str, voice: str, rate: str, cache: Path) -> tuple[Path, list[dict], float]:
    """Return (wav path, word timings, duration seconds). Cached by text+voice+rate."""
    cache.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(f"{voice}|{rate}|{text}".encode("utf-8")).hexdigest()[:16]
    wav, meta = cache / f"{key}.wav", cache / f"{key}.json"
    if wav.exists() and meta.exists():
        m = json.loads(meta.read_text(encoding="utf-8"))
        return wav, m["words"], m["duration"]
    mp3 = cache / f"{key}.mp3"
    last: object = None
    for wait in BACKOFF:
        time.sleep(wait)
        try:
            words = _synth_once(text, voice, rate, mp3)
            if mp3.exists() and mp3.stat().st_size > 0 and words:
                break
        except Exception as e:  # edge-tts raises NoAudioReceived and network errors at random
            last = e
    else:
        parts = _sentences(text)
        if len(parts) < 2:
            raise TTSError(f"edge-tts gave no audio after {len(BACKOFF)} attempts: {last}")
        return _synth_split(parts, voice, rate, cache, wav, meta)
    media.to_wav(mp3, wav)
    mp3.unlink(missing_ok=True)
    duration = media.duration(wav)
    meta.write_text(json.dumps({"words": words, "duration": duration}), encoding="utf-8")
    return wav, words, duration


def _sentences(text: str) -> list[str]:
    import re
    return [p for p in re.split(r"(?<=[.!?])\s+", text.strip()) if p]


def _synth_split(parts: list[str], voice: str, rate: str, cache: Path, wav: Path, meta: Path):
    """The service sometimes drops long requests: voice each sentence on its own and join them."""
    wavs, words, offset = [], [], 0.0
    for part in parts:
        w, ws, d = synth(part, voice, rate, cache)
        wavs.append(w)
        words += [{"w": x["w"], "s": round(x["s"] + offset, 3), "e": round(x["e"] + offset, 3)} for x in ws]
        offset += d
    media.concat_audio(wavs, wav)
    duration = media.duration(wav)
    meta.write_text(json.dumps({"words": words, "duration": duration}), encoding="utf-8")
    return wav, words, duration


if __name__ == "__main__":  # worker entry: python -m yf.tts <voice> <rate> <mp3> <words.json>, text on stdin
    import sys
    _worker(sys.argv[1], sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4]), sys.stdin.read())
