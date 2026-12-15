"""Animated motion-graphics scenes rendered locally (free): an HTML engine driven frame by frame in headless
Edge via Playwright, piped into ffmpeg. Scene specs are plain JSON written by the script writer."""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ENGINE = Path(__file__).parent / "motion_assets" / "engine.html"


def _file_urls(spec: dict) -> dict:
    """Turn local image paths into file:// URLs the page can load."""
    def fix(v):
        if isinstance(v, dict):
            return {k: fix(x) for k, x in v.items()}
        if isinstance(v, list):
            return [fix(x) for x in v]
        if isinstance(v, str) and re.match(r"^[A-Za-z]:[\\/]", v):
            return Path(v).resolve().as_uri()
        return v
    return fix(spec)


def render(spec: dict, audio: Path | None, out: Path, fps: int = 30, log=print) -> Path:
    from playwright.sync_api import sync_playwright
    w, h = spec["w"], spec["h"]
    duration = spec["duration"]
    n = int(duration * fps)
    cmd = ["ffmpeg", "-loglevel", "error", "-y", "-f", "image2pipe", "-framerate", str(fps), "-c:v", "mjpeg",
           "-i", "-"]
    if audio:
        cmd += ["-i", str(audio), "-c:a", "aac", "-b:a", "192k", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
                "-shortest"]
    cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(fps),
            "-movflags", "+faststart", str(out)]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="msedge" if sys.platform == "win32" else None, headless=True,
                                        args=["--allow-file-access-from-files", "--disable-web-security"])
            page = browser.new_page(viewport={"width": w, "height": h}, device_scale_factor=1)
            page.goto(ENGINE.as_uri())
            page.evaluate("spec => init(spec)", _file_urls(spec))
            stage = page.locator("#stage")
            for i in range(n):
                page.evaluate(f"renderAt({i / fps})")
                ff.stdin.write(stage.screenshot(type="jpeg", quality=92, animations="disabled"))
                if i and i % (fps * 10) == 0:
                    log(f"  motion {i // fps}s / {int(duration)}s")
            browser.close()
    finally:
        ff.stdin.close()
        ff.wait()
    if ff.returncode:
        raise RuntimeError(f"ffmpeg failed ({ff.returncode}) for {out}")
    return out


if __name__ == "__main__":
    import sys
    s = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    render(s, Path(sys.argv[2]) if len(sys.argv) > 3 else None, Path(sys.argv[-1]))
