"""Stock footage and photos from the Pexels API (free licence, attribution recorded)."""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

import requests

from .env import DATA

API = "https://api.pexels.com"
CACHE = DATA / "cache" / "pexels"
SEARCH_TTL = 7 * 86400


class StockError(RuntimeError):
    pass


def available() -> bool:
    return bool(os.environ.get("PEXELS_API_KEY"))


def _get(path: str, params: dict) -> dict:
    key = os.environ.get("PEXELS_API_KEY")
    if not key:
        raise StockError("PEXELS_API_KEY not set")
    CACHE.mkdir(parents=True, exist_ok=True)
    tag = hashlib.sha1(f"{path}|{sorted(params.items())}".encode()).hexdigest()[:16]
    cached = CACHE / f"search-{tag}.json"
    if cached.exists() and time.time() - cached.stat().st_mtime < SEARCH_TTL:
        return json.loads(cached.read_text(encoding="utf-8"))
    for attempt in range(4):
        r = requests.get(API + path, params=params, headers={"Authorization": key}, timeout=30)
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(5 * (attempt + 1))
            continue
        if r.status_code != 200:
            raise StockError(f"Pexels {path} -> HTTP {r.status_code}")
        cached.write_text(r.text, encoding="utf-8")
        return r.json()
    raise StockError(f"Pexels {path} kept failing (rate limit or server error)")


def pick_file(video: dict, portrait: bool) -> dict | None:
    """Smallest MP4 rendition that still covers 1080p in the needed orientation, else the largest."""
    need = 1920 if not portrait else 1080
    files = [f for f in video.get("video_files", []) if f.get("file_type") == "video/mp4"
             and f.get("width") and f.get("height")]
    if not files:
        return None
    big = [f for f in files if f["width"] >= need]
    return min(big, key=lambda f: f["width"] * f["height"]) if big else \
        max(files, key=lambda f: f["width"] * f["height"])


def _download(url: str, dst: Path) -> Path:
    if dst.exists() and dst.stat().st_size > 0:
        return dst
    tmp = dst.with_suffix(".part")
    with requests.get(url, stream=True, timeout=120) as r:
        r.raise_for_status()
        with tmp.open("wb") as f:
            for block in r.iter_content(1 << 20):
                f.write(block)
    tmp.replace(dst)
    return dst


def videos(query: str, count: int, portrait: bool, used: set[int], min_seconds: float = 4.0) -> list[dict]:
    """Download up to `count` distinct clips for `query`; returns [{path, id, author, url, seconds}]."""
    data = _get("/videos/search", {"query": query, "per_page": 30,
                                   "orientation": "portrait" if portrait else "landscape"})
    out = []
    for v in data.get("videos", []):
        if v["id"] in used or v.get("duration", 0) < min_seconds:
            continue
        f = pick_file(v, portrait)
        if not f:
            continue
        path = _download(f["link"], CACHE / f"v{v['id']}-{f['width']}x{f['height']}.mp4")
        used.add(v["id"])
        out.append({"path": path, "id": v["id"], "author": v.get("user", {}).get("name", ""),
                    "url": v.get("url", ""), "seconds": float(v.get("duration", 0))})
        if len(out) >= count:
            break
    return out


def photo(query: str) -> dict | None:
    data = _get("/v1/search", {"query": query, "per_page": 10, "orientation": "landscape"})
    for p in data.get("photos", []):
        src = p.get("src", {}).get("large2x") or p.get("src", {}).get("original")
        if src:
            path = _download(src, CACHE / f"p{p['id']}.jpg")
            return {"path": path, "id": p["id"], "author": p.get("photographer", ""), "url": p.get("url", "")}
    return None
