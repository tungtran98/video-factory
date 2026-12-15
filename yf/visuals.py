"""Generated visuals: cartoon illustrations (fal.ai FLUX) and historical maps (historical-basemaps)."""
from __future__ import annotations

import hashlib
import json
import math
import os
import time

from . import fonts
from pathlib import Path

import requests

from .env import DATA

FAL_RUN = "https://fal.run/"
DEFAULT_MODEL = "fal-ai/flux/schnell"
ART_CACHE = DATA / "cache" / "art"
MAP_CACHE = DATA / "cache" / "maps"
BASEMAPS = "https://raw.githubusercontent.com/aourednik/historical-basemaps/master/geojson/world_{}.geojson"
MAP_CREDIT = "Maps: historical-basemaps by A. Ourednik (GPL-3.0), borders approximate"

# Years with a world map file in historical-basemaps (negative = BC).
MAP_YEARS = [-123000, -10000, -5000, -4000, -3000, -2000, -1500, -1000, -700, -500, -400, -323, -300,
             -200, -100, -1, 100, 200, 300, 400, 500, 600, 700, 800, 900, 1000, 1100, 1200, 1279, 1300,
             1400, 1492, 1500, 1530, 1600, 1650, 1700, 1715, 1783, 1800, 1815, 1880, 1900, 1914, 1920,
             1930, 1938, 1945, 1960, 1994, 2000, 2010]


class VisualError(RuntimeError):
    pass


def art_available() -> bool:
    return bool(os.environ.get("FAL_KEY"))


def model_body(model: str, prompt: str, portrait: bool, seed: int) -> dict:
    """Request body per model family (their input schemas differ)."""
    if "nano-banana" in model:
        return {"prompt": prompt, "aspect_ratio": "9:16" if portrait else "16:9", "resolution": "1K",
                "num_images": 1, "seed": seed, "output_format": "jpeg"}
    body = {"prompt": prompt, "num_images": 1, "seed": seed, "output_format": "jpeg",
            "enable_safety_checker": True,
            "image_size": "portrait_16_9" if portrait else "landscape_16_9"}
    if model.endswith("flux/schnell"):
        body.update(image_size={"width": 864, "height": 1536} if portrait else {"width": 1536, "height": 864},
                    num_inference_steps=4)
    return body


def art(prompt: str, style: str, portrait: bool, seed: int, model: str = DEFAULT_MODEL) -> Path:
    key = os.environ.get("FAL_KEY")
    if not key:
        raise VisualError("FAL_KEY not set")
    body = model_body(model, f"{style} {prompt}", portrait, seed)
    tag = hashlib.sha1(json.dumps([model, body], sort_keys=True).encode("utf-8")).hexdigest()[:16]
    ART_CACHE.mkdir(parents=True, exist_ok=True)
    out = ART_CACHE / f"{tag}.jpg"
    if out.exists() and out.stat().st_size > 0:
        return out
    last = ""
    for attempt in range(4):
        try:
            r = requests.post(FAL_RUN + model, json=body, headers={"Authorization": f"Key {key}"}, timeout=300)
        except requests.RequestException as e:  # slow model or dropped connection: retry
            last = f"{type(e).__name__}"
            time.sleep(5 * (attempt + 1))
            continue
        if r.status_code == 200:
            url = r.json()["images"][0]["url"]
            img = requests.get(url, timeout=120)
            img.raise_for_status()
            out.write_bytes(img.content)
            return out
        last = f"HTTP {r.status_code}: {r.text[:200]}"
        if r.status_code not in (429, 500, 502, 503, 504):
            break
        time.sleep(5 * (attempt + 1))
    raise VisualError(f"fal.ai image failed on {model} ({last})")


def nearest_map_year(year: int) -> int:
    return min(MAP_YEARS, key=lambda y: (abs(y - year), y > year))


def _map_name(year: int) -> str:
    return f"bc{-year}" if year < 0 else str(year)


def load_basemap(year: int) -> dict:
    MAP_CACHE.mkdir(parents=True, exist_ok=True)
    y = nearest_map_year(year)
    path = MAP_CACHE / f"world_{_map_name(y)}.geojson"
    if not path.exists():
        r = requests.get(BASEMAPS.format(_map_name(y)), timeout=120)
        r.raise_for_status()
        path.write_bytes(r.content)
    return json.loads(path.read_text(encoding="utf-8"))


def _norm(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return "".join(ch for ch in s if ch.isalnum() or ch == " ").strip()


def match_features(features: list[dict], names: list[str]) -> list[dict]:
    wanted = [_norm(n) for n in names if n]
    out = []
    for f in features:
        props = f.get("properties", {})
        cand = _norm(props.get("NAME") or "")
        if cand and any(w and (w == cand or w in cand or cand in w) for w in wanted):
            out.append(f)
    return out


def _rings(geom: dict):
    if geom["type"] == "Polygon":
        yield geom["coordinates"][0]
    elif geom["type"] == "MultiPolygon":
        for poly in geom["coordinates"]:
            yield poly[0]


def history_map(year: int, highlight: list[str], center: tuple[float, float], span: float, label: str,
                portrait: bool) -> Path:
    """Render a stylised regional map for `year`, highlighting the named polities."""
    from PIL import Image, ImageDraw, ImageFont
    W, H = (1080, 1920) if portrait else (1920, 1080)
    S = 2  # supersampling for smooth edges
    lon0, lat0 = center
    k = math.cos(math.radians(max(-70.0, min(70.0, lat0))))
    scale = W * S / (span * k)

    def px(lon, lat):
        return ((lon - lon0) * k * scale + W * S / 2, (lat0 - lat) * scale + H * S / 2)

    tag = hashlib.sha1(json.dumps([year, highlight, center, span, label, portrait]).encode()).hexdigest()[:16]
    out = MAP_CACHE / f"map-{tag}.png"
    if out.exists():
        return out
    data = load_basemap(year)
    hi = match_features(data["features"], highlight)
    hi_ids = {id(f) for f in hi}
    img = Image.new("RGB", (W * S, H * S), (164, 204, 222))
    d = ImageDraw.Draw(img)
    palette = [(214, 69, 65), (242, 159, 5), (60, 145, 80), (125, 88, 180)]
    base = [f for f in data["features"] if id(f) not in hi_ids]
    for f in base + hi:  # highlighted polities last so overlapping base shapes never hide them
        for ring in _rings(f["geometry"]):
            pts = [px(lon, lat) for lon, lat in ring]
            if len(pts) < 3:
                continue
            fill = (236, 224, 196)
            if id(f) in hi_ids:
                fill = palette[[i for i, h in enumerate(hi) if h is f][0] % len(palette)]
            d.polygon(pts, fill=fill, outline=(120, 100, 80), width=2 * S)
    img = img.resize((W, H), Image.LANCZOS)
    d = ImageDraw.Draw(img)
    font_big = ImageFont.truetype(fonts.path("impact"), 120 if not portrait else 140)
    font_lbl = ImageFont.truetype(fonts.path("arialbd"), 54)
    year_txt = f"{-year} BC" if year < 0 else str(year)
    d.rectangle([40, 40, 80 + d.textlength(year_txt, font=font_big), 190], fill=(20, 20, 20))
    d.text((60, 45), year_txt, font=font_big, fill=(255, 255, 255))
    banner_top = 50 if not portrait else 230
    for f in hi:
        pts = [px(lon, lat) for ring in _rings(f["geometry"]) for lon, lat in ring]
        if not pts:
            continue
        cx = sum(p[0] for p in pts) / len(pts) / S
        cy = sum(p[1] for p in pts) / len(pts) / S
        if 0 < cx < W and 220 < cy < H - 160:
            name = f["properties"].get("NAME", "")
            d.text((cx, cy), name, font=font_lbl, fill=(255, 255, 255), anchor="mm",
                   stroke_width=5, stroke_fill=(0, 0, 0))
    if label:
        tw = d.textlength(label, font=font_lbl)
        cx0 = W / 2 + (120 if not portrait else 0)  # clear of the year box on wide frames
        d.rounded_rectangle([cx0 - tw / 2 - 30, banner_top, cx0 + tw / 2 + 30, banner_top + 90],
                            radius=18, fill=(20, 20, 20))
        d.text((cx0, banner_top + 45), label, font=font_lbl, fill=(255, 255, 255), anchor="mm")
    MAP_CACHE.mkdir(parents=True, exist_ok=True)
    img.save(out)
    return out


# ---------------------------------------------------------------------------------------------------------
# Free visuals: archival images from Wikimedia Commons (public domain / CC) and generated title cards.

COMMONS_API = "https://commons.wikimedia.org/w/api.php"
COMMONS_UA = {"User-Agent": "PaperEmpiresFactory/1.0 (personal video project)"}
ARCHIVE_CACHE = DATA / "cache" / "archive"
FREE_LICENSES = ("public domain", "pd", "cc0", "cc by", "cc-by", "no restrictions")
_CARD_COLORS = [((20, 33, 61), (252, 163, 17)), ((40, 26, 20), (230, 200, 140)), ((14, 47, 47), (240, 220, 160)),
                ((52, 16, 24), (245, 215, 120))]


def _plain(html: str) -> str:
    import re
    text = re.sub(r"<span[^>]*display:\s*none[^>]*>.*?</span>", "", html or "", flags=re.S)
    return " ".join(re.sub(r"<[^>]+>", " ", text).split())[:80]


GENERIC_WORDS = {"portrait", "engraving", "painting", "photo", "photograph", "century", "illustration", "the",
                 "and", "of", "in", "old", "historic", "historical", "image", "picture", "drawing", "print",
                 "18th", "19th", "17th", "20th", "cartoon", "view", "scene", "with", "from"}


def relevant(query: str, title: str) -> bool:
    """Commons full-text search is loose: keep a hit only if its file name names most of the query's subject."""
    import re
    tokens = [t for t in re.findall(r"[a-z0-9]+", query.lower()) if len(t) >= 3 and t not in GENERIC_WORDS]
    if not tokens:
        return False
    words = re.findall(r"[a-z0-9]+", title.lower())
    qwords = re.findall(r"[a-z0-9]+", query.lower())
    if len(tokens) == 1 and len(qwords) > 1:  # "Geoffrey the" must not match any Geoffrey: need the whole phrase
        return f" {' '.join(qwords)} " in f" {' '.join(words)} "
    if len(tokens) >= 2 and f" {tokens[0]} {tokens[1]} " not in f" {' '.join(words)} ":
        return False  # the subject (usually a name) must appear as written
    return sum(t in set(words) for t in tokens) >= math.ceil(len(tokens) * 0.6)


SENSITIVE = ("relocation", "internment", "holocaust", "nazi", "swastika", "massacre", "genocide", "corpse",
             "dead body", "funeral", "execution", "lynching", "victim", "atrocity", "concentration camp",
             "propaganda", "refugee", "prisoner", "nude", "naked", "injured", "wounded", "crash site")


def sensitive(query: str, title: str) -> bool:
    """Tragedy, war or private-person images must never stand in as generic b-roll."""
    q, t = query.lower(), title.lower()
    return any(w in t and w not in q for w in SENSITIVE)


_last_call = [0.0]
MIN_GAP = 1.0  # seconds between Wikimedia requests: bursts get 429 and long back-offs


def _commons_get(url: str, **kw) -> requests.Response:
    """GET with polite pacing and backoff: Wikimedia answers 429 when requests come too fast."""
    for attempt in range(5):
        wait = _last_call[0] + MIN_GAP - time.time()
        if wait > 0:
            time.sleep(wait)
        _last_call[0] = time.time()
        r = requests.get(url, headers=COMMONS_UA, timeout=60, **kw)
        if r.status_code not in (429, 500, 502, 503, 504):
            r.raise_for_status()
            return r
        wait = float(r.headers.get("Retry-After") or 0) or 5 * 2 ** attempt
        if wait > 60:  # a 10-minute block on one file: give up on it, the caller tries the next image
            break
        time.sleep(wait)
    r.raise_for_status()
    return r


def commons_search(query: str, limit: int = 12) -> list[dict]:
    """Free-licensed, large enough, relevant hits. Raw results are cached for 30 days so re-renders and
    retries do not hammer the API (it answers 429 and we back off)."""
    ARCHIVE_CACHE.mkdir(parents=True, exist_ok=True)
    cached = ARCHIVE_CACHE / f"raw-{hashlib.sha1(f'{query}|{limit}'.encode()).hexdigest()[:16]}.json"
    if cached.exists() and time.time() - cached.stat().st_mtime < 30 * 86400:
        raw = json.loads(cached.read_text(encoding="utf-8"))
    else:
        raw = _commons_raw(query, limit)
        cached.write_text(json.dumps(raw), encoding="utf-8")
    out = []
    for h in raw:
        if h["mime"] not in ("image/jpeg", "image/png") or not h["license"].lower().startswith(FREE_LICENSES):
            continue
        if min(h["width"], h["height"]) < 500 or not relevant(query, h["title"]) or sensitive(query, h["title"]):
            continue
        out.append({**{k: h[k] for k in ("title", "license", "author", "page")}, "url": _scaled_url(h),
                    "orig_url": h["url"]})
    return out


THUMB_STEPS = (1920, 1280, 960, 500)  # the only widths Wikimedia serves for non-browser clients


def _scaled_url(h: dict) -> str:
    """Wikimedia rate-limits original files hard (429 with a 10-minute wait) but serves standard thumbnail
    sizes freely: ask for the largest standard width below the original."""
    url = h["url"].split("?")[0]
    if "/thumb/" in url or "upload.wikimedia.org/wikipedia/commons/" not in url:
        return h["url"]
    width = next((w for w in THUMB_STEPS if w < h.get("width", 0)), None)
    if not width:
        return h["url"]
    head, name = url.rsplit("/", 1)
    head = head.replace("/wikipedia/commons/", "/wikipedia/commons/thumb/", 1)
    return f"{head}/{name}/{width}px-{name}"


def _commons_raw(query: str, limit: int) -> list[dict]:
    r = _commons_get(COMMONS_API, params=dict(
        action="query", format="json", generator="search", gsrsearch=f"{query} filetype:bitmap", gsrnamespace=6,
        gsrlimit=limit, prop="imageinfo", iiprop="url|size|extmetadata|mime", iiurlwidth=1920))
    pages = sorted((r.json().get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 99))
    out = []
    for p in pages:
        ii = (p.get("imageinfo") or [{}])[0]
        meta = ii.get("extmetadata") or {}
        if not ii.get("url"):
            continue
        out.append({"title": p["title"], "url": ii.get("thumburl") or ii["url"], "mime": ii.get("mime", ""),
                    "width": ii.get("width", 0), "height": ii.get("height", 0),
                    "license": (meta.get("LicenseShortName") or {}).get("value", ""),
                    "author": _plain((meta.get("Artist") or {}).get("value", "")),
                    "page": ii.get("descriptionurl", "")})
    return out


def _framed(src: Path, portrait: bool, out: Path) -> Path:
    """Fit an image of any shape into the video frame: blurred, darkened copy behind, full image on top."""
    from PIL import Image, ImageEnhance, ImageFilter, ImageOps
    from .render import _cover
    W, H = (1080, 1920) if portrait else (1920, 1080)
    img = ImageOps.exif_transpose(Image.open(src)).convert("RGB")
    bg = ImageEnhance.Brightness(_cover(img, W, H).filter(ImageFilter.GaussianBlur(40))).enhance(0.45)
    scale = min(W * 0.94 / img.width, H * 0.94 / img.height)
    fg = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))), Image.LANCZOS)
    bg.paste(fg, ((W - fg.width) // 2, (H - fg.height) // 2))
    bg.save(out, "JPEG", quality=92)
    return out


def archive(queries: list[str], portrait: bool, avoid: set[str]) -> tuple[Path, dict]:
    """First free-licensed Commons image for the queries that is not already used in this video."""
    ARCHIVE_CACHE.mkdir(parents=True, exist_ok=True)
    for q in [q for q in queries if q]:
        try:
            hits = commons_search(q)
        except requests.RequestException:
            continue
        for h in hits:
            if h["title"] in avoid:
                continue
            key = hashlib.sha1(h["url"].encode()).hexdigest()[:16]
            raw = ARCHIVE_CACHE / f"{key}.img"
            if not raw.exists():
                try:
                    resp = _commons_get(h["url"])
                except requests.RequestException:
                    continue
                raw.write_bytes(resp.content)
            out = ARCHIVE_CACHE / f"{key}-{'p' if portrait else 'l'}.jpg"
            try:
                if not out.exists():
                    _framed(raw, portrait, out)
            except Exception:  # unreadable or exotic image file
                continue
            avoid.add(h["title"])
            return out, h
    raise VisualError(f"no free archive image for {queries}")


def archive_raw(queries: list[str], avoid: set[str]) -> tuple[Path, dict]:
    """Original (unframed) free-licensed Commons image for the motion engine."""
    ARCHIVE_CACHE.mkdir(parents=True, exist_ok=True)
    for q in [q for q in queries if q]:
        try:
            hits = commons_search(q)
        except requests.RequestException:
            continue
        for h in hits:
            if h["title"] in avoid:
                continue
            ext = ".png" if h["url"].split("?")[0].lower().endswith(".png") else ".jpg"
            out = ARCHIVE_CACHE / (hashlib.sha1(h["url"].encode()).hexdigest()[:16] + ext)
            older = ARCHIVE_CACHE / (hashlib.sha1(h.get("orig_url", h["url"]).encode()).hexdigest()[:16] + ext)
            if not out.exists() and older.exists():
                out = older  # downloaded before under its original URL
            if not out.exists():
                try:
                    out.write_bytes(_commons_get(h["url"]).content)
                except requests.RequestException:
                    continue
            avoid.add(h["title"])
            return out, h
    raise VisualError(f"no free archive image for {queries}")


def card(text: str, portrait: bool, sub: str = "", seed: int = 0) -> Path:
    """Title card: big words on a paper-toned background (for numbers, dates and key phrases)."""
    from PIL import Image, ImageDraw, ImageFont
    W, H = (1080, 1920) if portrait else (1920, 1080)
    bgc, fgc = _CARD_COLORS[seed % len(_CARD_COLORS)]
    key = hashlib.sha1(f"{text}|{sub}|{portrait}|{seed}".encode()).hexdigest()[:16]
    out = ARCHIVE_CACHE / f"card-{key}.jpg"
    if out.exists():
        return out
    ARCHIVE_CACHE.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (W, H), bgc)
    d = ImageDraw.Draw(img)
    for y in range(0, H, 6):  # faint print lines
        d.line([(0, y), (W, y)], fill=tuple(min(255, c + 6) for c in bgc))
    words, lines, size = text.upper().split(), [], 190 if not portrait else 150
    while size > 50:
        font = ImageFont.truetype(fonts.path("impact"), size)
        lines, cur = [], ""
        for w in words:
            t = (cur + " " + w).strip()
            if d.textlength(t, font=font) <= W * 0.86:
                cur = t
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)
        if len(lines) * size * 1.1 <= H * 0.6:
            break
        size -= 10
    y = (H - len(lines) * size * 1.1) / 2 - (40 if sub else 0)
    for ln in lines:
        d.text((W / 2, y), ln, font=font, fill=fgc, anchor="ma")
        y += size * 1.1
    if sub:
        f2 = ImageFont.truetype(fonts.path("georgiai"), 56)
        d.text((W / 2, y + 30), sub, font=f2, fill=(235, 235, 235), anchor="ma")
    d.rectangle([40, 40, W - 40, H - 40], outline=fgc, width=6)
    img.save(out, "JPEG", quality=92)
    return out


def commons_credit(items: list[dict]) -> str:
    seen, parts = set(), []
    for h in items:
        if h["title"] in seen:
            continue
        seen.add(h["title"])
        name = h["title"].removeprefix("File:").rsplit(".", 1)[0][:60]
        parts.append(f"{name} ({h['author'] or 'unknown'}, {h['license']})")
    return "Images: Wikimedia Commons: " + "; ".join(parts) if parts else ""
