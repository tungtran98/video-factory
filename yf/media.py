"""Thin ffmpeg/ffprobe wrappers."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path


class MediaError(RuntimeError):
    pass


def run(args: list[str], timeout: int = 3600, cwd: Path | None = None) -> None:
    p = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                       cwd=str(cwd) if cwd else None)
    if p.returncode != 0:
        raise MediaError(f"ffmpeg failed: {p.stderr.strip()[-800:]}")


def probe(path: Path) -> dict:
    p = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
                        str(path)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        raise MediaError(f"ffprobe failed on {path}: {p.stderr.strip()[-300:]}")
    return json.loads(p.stdout)


def duration(path: Path) -> float:
    return round(float(probe(path)["format"]["duration"]), 3)


def to_wav(src: Path, dst: Path, rate: int = 48000) -> None:
    run(["-i", str(src), "-ac", "1", "-ar", str(rate), "-c:a", "pcm_s16le", str(dst)])


def concat_audio(parts: list[Path], dst: Path, gap: float = 0.0) -> None:
    """Concatenate WAV files, optionally with `gap` seconds of silence after each."""
    inputs, filters = [], []
    for i, p in enumerate(parts):
        inputs += ["-i", str(p)]
        filters.append(f"[{i}:a]apad=pad_dur={gap}[a{i}]" if gap else f"[{i}:a]anull[a{i}]")
    chain = "".join(f"[a{i}]" for i in range(len(parts)))
    filters.append(f"{chain}concat=n={len(parts)}:v=0:a=1[out]")
    run([*inputs, "-filter_complex", ";".join(filters), "-map", "[out]", "-ac", "1", "-ar", "48000",
         "-c:a", "pcm_s16le", str(dst)])
