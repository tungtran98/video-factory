"""Side-by-side comparison of image models on the same scene prompts (python -m yf.compare)."""
from __future__ import annotations

import json
import sys
import time

from PIL import Image, ImageDraw, ImageFont

from . import visuals
from . import fonts
from .env import DATA, load_config, load_env, read_json

MODELS = ["fal-ai/flux/schnell", "fal-ai/flux-2/turbo", "bytedance/seedream/v5/flash/text-to-image",
          "google/nano-banana-2.1", "google/nano-banana-3"]


def pick_prompts(n: int = 3) -> list[str]:
    runs = sorted((DATA / "runs").glob("*/run.json"))
    script = read_json(runs[-1], {}).get("script", {}) if runs else {}
    arts = [s["visual"]["prompt"] for s in script.get("scenes", []) if s.get("visual", {}).get("kind") == "art"]
    step = max(1, len(arts) // n)
    return arts[::step][:n] or ["A 1720 London coffee house crowded with excited traders waving share certificates"]


def main() -> int:
    load_env()
    cfg = load_config()
    prompts = pick_prompts()
    models = sys.argv[1:] or MODELS
    W, H, PAD = 480, 270, 36
    grid = Image.new("RGB", (W * len(prompts) + 330, (H + PAD) * len(models) + PAD), (245, 245, 245))
    d = ImageDraw.Draw(grid)
    font = ImageFont.truetype(fonts.path("arialbd"), 16)
    report = []
    for r, model in enumerate(models):
        y = PAD + r * (H + PAD)
        times = []
        for c, prompt in enumerate(prompts):
            t = time.time()
            try:
                path = visuals.art(prompt, cfg["style"]["art_prompt"], False, seed=7 + c, model=model)
                grid.paste(Image.open(path).convert("RGB").resize((W, H)), (330 + c * W, y))
                times.append(round(time.time() - t, 1))
            except visuals.VisualError as e:
                d.text((330 + c * W + 10, y + 10), str(e)[:60], font=font, fill=(200, 0, 0))
        d.text((10, y + 10), model, font=font, fill=(0, 0, 0))
        d.text((10, y + 34), f"seconds/image: {times}", font=font, fill=(80, 80, 80))
        report.append({"model": model, "seconds": times})
        print(model, times, flush=True)
    for c, prompt in enumerate(prompts):
        d.text((330 + c * W + 4, 8), f"Scene {c + 1}", font=font, fill=(0, 0, 0))
    out = DATA / "compare"
    out.mkdir(parents=True, exist_ok=True)
    grid.save(out / "models.jpg", quality=90)
    (out / "models.json").write_text(json.dumps({"prompts": prompts, "results": report}, indent=2), encoding="utf-8")
    print(out / "models.jpg")
    return 0


if __name__ == "__main__":
    sys.exit(main())
