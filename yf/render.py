"""Assemble narration, stock cuts and burned captions into a finished MP4; draw thumbnails."""
from __future__ import annotations

import json
import re

import random
from pathlib import Path

from . import media
from . import fonts

GAP = 0.25          # silence after each scene, seconds
FPS = 30


def scene_offsets(durations: list[float], gap: float = GAP) -> list[float]:
    out, t = [], 0.0
    for d in durations:
        out.append(round(t, 3))
        t += d + gap
    return out


def caption_chunks(words: list[dict], max_words: int, pause: float = 0.3) -> list[dict]:
    """Group word timings into caption lines; break on max_words or a pause in speech."""
    chunks, cur = [], []
    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        if len(cur) >= max_words or nxt is None or nxt["s"] - w["e"] > pause:
            chunks.append({"text": " ".join(x["w"] for x in cur), "s": cur[0]["s"], "e": cur[-1]["e"]})
            cur = []
    return chunks


def ass_time(t: float) -> str:
    t = max(0.0, t)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def build_ass(lines: list[dict], width: int, height: int, portrait: bool) -> str:
    size = 88 if portrait else 58
    margin_v = int(height * 0.30) if portrait else 70
    outline = 6 if portrait else 4
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, \
Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, \
MarginR, MarginV, Encoding
Style: Cap,Arial Black,{size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,\
{outline},2,2,60,60,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    body = []
    for ln in lines:
        text = ln["text"].upper() if portrait else ln["text"]
        text = text.replace("{", "(").replace("}", ")").replace("\n", " ")
        body.append(f"Dialogue: 0,{ass_time(ln['s'])},{ass_time(ln['e'] + 0.05)},Cap,,0,0,0,,{text}")
    return head + "\n".join(body) + "\n"


def plan_cuts(scene_len: float, clips: list[dict], cut: float, rng: random.Random) -> list[dict]:
    """Split a scene into cuts of ~`cut` seconds, cycling through its clips with varied start points."""
    n = max(1, round(scene_len / cut))
    each = scene_len / n
    plan = []
    for k in range(n):
        if clips:
            c = clips[k % len(clips)]
            room = max(0.0, c["seconds"] - each - 0.1)
            start = round(rng.uniform(0, room), 2) if room > 0 else 0.0
            plan.append({"path": c["path"], "start": start, "len": round(each, 3), "loop": c["seconds"] < each})
        else:
            plan.append({"path": None, "start": 0.0, "len": round(each, 3), "loop": False})
    return plan


MOTIONS = ["in", "out", "pan_right", "pan_left"]


def zoompan_filter(w: int, h: int, seconds: float, motion: str) -> str:
    """Ken Burns move over a still image (pre-scaled 1.5x so the zoom stays sharp)."""
    frames = max(1, round(seconds * FPS))
    bw, bh = int(w * 1.5) // 2 * 2, int(h * 1.5) // 2 * 2
    center = "x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
    move = {
        "in": f"z='1+0.15*on/{frames}':{center}",
        "out": f"z='1.15-0.15*on/{frames}':{center}",
        "pan_right": f"z='1.12':x='(iw-iw/zoom)*on/{frames}':y='ih/2-(ih/zoom/2)'",
        "pan_left": f"z='1.12':x='(iw-iw/zoom)*(1-on/{frames})':y='ih/2-(ih/zoom/2)'",
    }[motion]
    return (f"scale={bw}:{bh}:force_original_aspect_ratio=increase,crop={bw}:{bh},"
            f"zoompan={move}:d={frames}:s={w}x{h}:fps={FPS},setsar=1,format=yuv420p")


def _encode_cut(c: dict, dst: Path, w: int, h: int) -> None:
    vf = (f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps={FPS},setsar=1,"
          f"format=yuv420p")
    if c.get("still"):
        media.run(["-i", str(c["path"]), "-vf", zoompan_filter(w, h, c["len"], c["motion"]), "-t", str(c["len"]),
                   "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-r", str(FPS), str(dst)])
        return
    if c["path"] is None:
        src = ["-f", "lavfi", "-i", f"color=c=0x14213d:s={w}x{h}:r={FPS}"]
    elif c["loop"]:
        src = ["-stream_loop", "-1", "-i", str(c["path"])]
    else:
        src = ["-ss", str(c["start"]), "-i", str(c["path"])]
    media.run([*src, "-t", str(c["len"]), "-vf", vf, "-an", "-c:v", "libx264", "-preset", "veryfast",
               "-crf", "18", "-r", str(FPS), str(dst)])


BRAND = "Paper Empires"  # set per channel by the pipeline
CAPTION_WORDS = 0  # words per caption chunk in motion videos; 0 = engine default (3 portrait, 5 landscape)


def _norm(t: str) -> str:
    return re.sub(r"[^\w]", "", t.lower())


def punctuate(words: list[dict], narration: str) -> list[dict]:
    """edge-tts word boundaries drop punctuation; put sentence/clause marks back from the script text
    so captions break at the end of a sentence instead of running into the next one."""
    tokens = [(t, _norm(t)) for t in narration.split()]
    tokens = [t for t in tokens if t[1]]
    out, ti, buf = [], 0, ""
    for w in words:
        item, nw = dict(w), _norm(w["w"])
        out.append(item)
        if not nw or ti >= len(tokens):
            continue
        joined, k = "", ti
        while k < len(tokens) and len(joined) < len(buf + nw):
            joined += tokens[k][1]
            k += 1
        if k - ti > 1 and joined == buf + nw:  # one voice word spoke several tokens ("March 2018.")
            mark = re.search(r"([.,!?;:])[\"'\u201d\u2019)\]]*$", tokens[k - 1][0])
            if mark:
                item["w"] = w["w"] + mark.group(1)
            ti, buf = k, ""
            continue
        if not tokens[ti][1].startswith(buf + nw):
            # resync: the voice may read "$50M" as several words, or skip a symbol token
            ahead = next((k for k in range(ti, min(ti + 4, len(tokens))) if tokens[k][1].startswith(nw)), None)
            if ahead is None:
                continue
            ti, buf = ahead, ""
        buf += nw
        raw, target = tokens[ti]
        if buf == target:
            mark = re.search(r"([.,!?;:])[\"'\u201d\u2019)\]]*$", raw)
            if mark:
                item["w"] = w["w"] + mark.group(1)
            ti, buf = ti + 1, ""
    return out


def render_motion(scenes: list[dict], out: Path, work: Path, portrait: bool, log=print) -> Path:
    """Motion-graphics scenes (see yf/motion.py): one HTML timeline for the whole video."""
    from . import motion
    work.mkdir(parents=True, exist_ok=True)
    offsets = scene_offsets([s["duration"] for s in scenes])
    narration = work / "narration.wav"
    media.concat_audio([s["wav"] for s in scenes], narration, GAP)
    spec_scenes, words = [], []
    for s, off in zip(scenes, offsets):
        spec_scenes.append({"start": round(off, 3), "end": round(off + s["duration"] + GAP, 3), "elements": s["motion"]})
        words += [{"w": w["w"], "s": round(w["s"] + off, 3), "e": round(w["e"] + off, 3)}
                  for w in punctuate(s["words"], s.get("narration", ""))]
    w, h = (1080, 1920) if portrait else (1920, 1080)
    total = round(offsets[-1] + scenes[-1]["duration"] + GAP, 2)
    spec = {"w": w, "h": h, "duration": total, "brand": BRAND, "scenes": spec_scenes, "words": words}
    if CAPTION_WORDS:
        spec["capWords"] = CAPTION_WORDS
    (work / "motion.json").write_text(json.dumps(spec), encoding="utf-8")
    return motion.render(spec, narration, out, fps=30, log=log)


def render(scenes: list[dict], out: Path, work: Path, portrait: bool, cut_seconds: float,
           caption_words: int, music: Path | None = None, seed: int = 0, log=print) -> Path:
    """scenes: [{wav, words, duration, clips:[{path, seconds}] | still: image path}] -> MP4 at `out`."""
    if scenes and all("motion" in s for s in scenes):
        return render_motion(scenes, out, work, portrait, log)
    w, h = (1080, 1920) if portrait else (1920, 1080)
    work.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    offsets = scene_offsets([s["duration"] for s in scenes])

    narration = work / "narration.wav"
    media.concat_audio([s["wav"] for s in scenes], narration, GAP)
    total = media.duration(narration)

    lines = []
    for s, off in zip(scenes, offsets):
        for ch in caption_chunks(s["words"], caption_words):
            lines.append({"text": ch["text"], "s": ch["s"] + off, "e": ch["e"] + off})
    (work / "captions.ass").write_text(build_ass(lines, w, h, portrait), encoding="utf-8")

    cuts_dir = work / "cuts"
    cuts_dir.mkdir(exist_ok=True)
    listing = []
    n = 0
    for si, s in enumerate(scenes):
        if s.get("still"):
            cuts = [{"path": s["still"], "still": True, "len": round(s["duration"] + GAP, 3),
                     "motion": MOTIONS[si % len(MOTIONS)]}]
        else:
            cuts = plan_cuts(s["duration"] + GAP, s["clips"], cut_seconds, rng)
        for c in cuts:
            dst = cuts_dir / f"cut{n:04d}.mp4"
            _encode_cut(c, dst, w, h)
            listing.append(f"file 'cuts/{dst.name}'")
            n += 1
    (work / "cuts.txt").write_text("\n".join(listing) + "\n", encoding="utf-8")
    log(f"  {n} cuts, {total:.1f}s")

    args = ["-f", "concat", "-safe", "0", "-i", "cuts.txt", "-i", "narration.wav"]
    # Loudness normalised to YouTube's playback target (-14 LUFS) so narration is not quieter than other videos.
    norm = "loudnorm=I=-14:TP=-1.5:LRA=11"
    if music and music.exists():
        args += ["-stream_loop", "-1", "-i", str(music.resolve()),
                 "-filter_complex",
                 f"[2:a]volume=0.07[m];[1:a][m]amix=inputs=2:duration=first:normalize=0,{norm}[a]",
                 "-map", "0:v", "-map", "[a]"]
    else:
        args += ["-filter_complex", f"[1:a]{norm}[a]", "-map", "0:v", "-map", "[a]"]
    args += ["-vf", "ass=captions.ass", "-c:v", "libx264", "-preset", "medium", "-crf", "21",
             "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-t", f"{total:.3f}",
             "-movflags", "+faststart", str(out.resolve())]
    media.run(args, cwd=work)
    return out


def thumbnail(text: str, out: Path, background: Path | None = None) -> Path:
    from PIL import Image, ImageDraw, ImageEnhance, ImageFont
    W, H = 1280, 720
    if background and background.exists():
        img = Image.open(background).convert("RGB")
        scale = max(W / img.width, H / img.height)
        img = img.resize((int(img.width * scale) + 1, int(img.height * scale) + 1))
        left, top = (img.width - W) // 2, (img.height - H) // 2
        img = img.crop((left, top, left + W, top + H))
        img = ImageEnhance.Contrast(ImageEnhance.Color(img).enhance(1.3)).enhance(1.15)
    else:
        img = Image.new("RGB", (W, H), (20, 33, 61))
    shade = Image.new("L", (W, H))
    ImageDraw.Draw(shade).rectangle([0, 0, W, H], fill=0)
    for x in range(W):  # dark gradient on the left half so text stays readable
        ImageDraw.Draw(shade).line([(x, 0), (x, H)], fill=int(170 * max(0.0, 1 - x / (W * 0.75))))
    img = Image.composite(Image.new("RGB", (W, H), (0, 0, 0)), img, shade)

    words = text.upper().split()
    lines = [" ".join(words[:2]), " ".join(words[2:])] if len(words) > 2 else [" ".join(words)]
    lines = [ln for ln in lines if ln]
    font_path = fonts.path("impact")
    size = 200
    draw = ImageDraw.Draw(img)
    while size > 60:
        font = ImageFont.truetype(font_path, size)
        widest = max(draw.textlength(ln, font=font) for ln in lines)
        if widest <= W * 0.62 and size * 1.05 * len(lines) <= H * 0.8:
            break
        size -= 6
    y = (H - int(size * 1.05 * len(lines))) // 2
    colors = [(255, 221, 0), (255, 255, 255)]
    for i, ln in enumerate(lines):
        draw.text((60, y), ln, font=font, fill=colors[i % 2], stroke_width=max(4, size // 18),
                  stroke_fill=(0, 0, 0))
        y += int(size * 1.05)
    img.save(out, "JPEG", quality=90)
    return out


def _cover(img, w: int, h: int):
    from PIL import Image
    scale = max(w / img.width, h / img.height)
    img = img.resize((int(img.width * scale) + 1, int(img.height * scale) + 1), Image.LANCZOS)
    left, top = (img.width - w) // 2, (img.height - h) // 2
    return img.crop((left, top, left + w, top + h))


def thumbnail_split(left: Path | None, right: Path | None, left_label: str, right_label: str, text: str,
                    out: Path) -> Path:
    """Before/after thumbnail: two illustrations, a year label on each, big caption at the bottom."""
    from PIL import Image, ImageDraw, ImageFont
    W, H = 1280, 720
    img = Image.new("RGB", (W, H), (20, 33, 61))
    for i, src in enumerate((left, right)):
        if src and Path(src).exists():
            img.paste(_cover(Image.open(src).convert("RGB"), W // 2, H), (i * W // 2, 0))
    d = ImageDraw.Draw(img)
    d.line([(W // 2, 0), (W // 2, H)], fill=(255, 255, 255), width=8)
    lab = ImageFont.truetype(fonts.path("impact"), 72)
    for i, t in enumerate((left_label, right_label)):
        if not t:
            continue
        tw = d.textlength(t, font=lab)
        x = i * W // 2 + (W // 2 - tw) / 2
        d.rectangle([x - 18, 22, x + tw + 18, 112], fill=(15, 15, 15))
        d.text((x, 24), t, font=lab, fill=(255, 255, 255))
    size = 132
    while size > 60:
        font = ImageFont.truetype(fonts.path("impact"), size)
        if d.textlength(text, font=font) <= W * 0.92:
            break
        size -= 6
    d.text((W / 2, H - 30), text, font=font, fill=(255, 255, 255), anchor="md",
           stroke_width=max(5, size // 14), stroke_fill=(0, 0, 0))
    img.save(out, "JPEG", quality=90)
    return out
