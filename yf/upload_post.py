"""YouTube publishing through the Upload-Post API (https://docs.upload-post.com).

Used while our own Google project is unaudited (its API uploads are locked private). Upload-Post holds
the file and publishes it at `scheduled_date`, so the video goes live as public at the slot time.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

import requests

API = "https://api.upload-post.com/api"
RETRY_STATUS = {429, 500, 502, 503, 504}


class UploadPostError(RuntimeError):
    pass


def _headers(idempotency_key: str | None = None) -> dict:
    key = os.environ.get("UPLOAD_POST_API_KEY", "").strip()
    if not key:
        raise UploadPostError("UPLOAD_POST_API_KEY is missing in .env")
    h = {"Authorization": f"Apikey {key}"}
    if idempotency_key:
        h["Idempotency-Key"] = idempotency_key
    return h


def build_form(meta: dict, cfg_up: dict, publish_at: str | None) -> list[tuple[str, str]]:
    form = [("user", cfg_up["upload_post_user"]), ("platform[]", "youtube"),
            ("title", meta["title"][:100]), ("description", meta["description"][:4900]),
            ("categoryId", str(cfg_up["category_id"])), ("privacyStatus", cfg_up["privacy"]),
            ("selfDeclaredMadeForKids", str(bool(cfg_up["made_for_kids"])).lower()),
            ("containsSyntheticMedia", str(bool(cfg_up["contains_synthetic_media"])).lower()),
            ("defaultLanguage", "en"), ("defaultAudioLanguage", "en"), ("embeddable", "true")]
    form += [("tags[]", t) for t in meta.get("tags", [])[:30]]
    if publish_at:
        form += [("scheduled_date", publish_at), ("timezone", "UTC")]
    return form


def upload_video(path: Path, meta: dict, cfg_up: dict, publish_at: str | None,
                 thumb: Path | None = None, log=print, idempotency_key: str | None = None) -> dict:
    form = build_form(meta, cfg_up, publish_at)
    last = None
    for attempt in range(5):
        files = {"video": (path.name, open(path, "rb"), "video/mp4")}
        if thumb and thumb.exists():
            files["thumbnail"] = (thumb.name, open(thumb, "rb"), "image/jpeg")
        try:
            r = requests.post(f"{API}/upload", headers=_headers(idempotency_key), data=form, files=files,
                              timeout=1800)
        except requests.RequestException as e:
            last = str(e)
        else:
            if r.status_code < 300:
                body = r.json() if r.content else {}
                yt = (body.get("results") or {}).get("youtube") or {}
                url = yt.get("url") or ""
                vid = yt.get("video_id") or yt.get("id") or (url.split("v=")[-1].split("&")[0] if "v=" in url else None)
                return {"provider": "upload-post", "status_code": r.status_code, "publish_at": publish_at,
                        "job_id": body.get("job_id"), "request_id": body.get("request_id"),
                        "url": url or None, "id": vid}
            last = f"HTTP {r.status_code}: {r.text[:300]}"
            if r.status_code not in RETRY_STATUS or "monthly limit" in r.text:
                break
        finally:
            for f in files.values():
                f[1].close()
        time.sleep(10 * 2 ** attempt)
        log(f"  upload-post retry {attempt + 1}: {last}")
    raise UploadPostError(f"Upload-Post upload failed: {last}")

