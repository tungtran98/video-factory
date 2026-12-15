"""YouTube uploads through the Data API (resumable), with scheduled publishing and thumbnails."""
from __future__ import annotations

import datetime as dt
import time
from pathlib import Path

from . import youtube_api as ya

RETRY_STATUS = {500, 502, 503, 504}


def publish_slots(times: list[str], tz: str, now: dt.datetime | None = None, margin_minutes: int = 30,
                  not_before: dt.date | None = None) -> list[str]:
    """RFC 3339 UTC publish times for local "HH:MM" slots in `tz`, all on the same local day: the first
    day (not before `not_before`) whose earliest slot is still at least `margin_minutes` away."""
    from zoneinfo import ZoneInfo
    zone = ZoneInfo(tz)
    local_now = (now or dt.datetime.now(dt.timezone.utc)).astimezone(zone)

    def at(day: dt.date, hhmm: str) -> dt.datetime:
        h, m = (int(x) for x in hhmm.split(":"))
        return dt.datetime(day.year, day.month, day.day, h, m, tzinfo=zone)

    day = local_now.date()
    if at(day, min(times)) < local_now + dt.timedelta(minutes=margin_minutes):
        day += dt.timedelta(days=1)
    if not_before and day < not_before:
        day = not_before
    return [at(day, t).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") for t in times]


def next_free_day(history: list[dict]) -> dt.date | None:
    """Day after the last day that already has scheduled videos (keeps one set of videos per day)."""
    days = [h["publish_day"] for h in history if h.get("publish_day")]
    return dt.date.fromisoformat(max(days)) + dt.timedelta(days=1) if days else None


def build_body(meta: dict, cfg_up: dict, publish_at: str | None) -> dict:
    status = {"selfDeclaredMadeForKids": bool(cfg_up["made_for_kids"]),
              "containsSyntheticMedia": bool(cfg_up["contains_synthetic_media"]),
              "embeddable": True, "license": "youtube"}
    if publish_at:
        status.update(privacyStatus="private", publishAt=publish_at)
    else:
        status["privacyStatus"] = cfg_up["privacy"]
    return {"snippet": {"title": meta["title"][:100], "description": meta["description"][:4900],
                        "tags": meta.get("tags", [])[:30], "categoryId": str(cfg_up["category_id"]),
                        "defaultLanguage": "en", "defaultAudioLanguage": "en"},
            "status": status}


def upload_video(path: Path, meta: dict, cfg_up: dict, publish_at: str | None,
                 thumb: Path | None = None, log=print) -> dict:
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload
    yt = ya.upload_client()
    req = yt.videos().insert(part="snippet,status", body=build_body(meta, cfg_up, publish_at),
                             media_body=MediaFileUpload(str(path), chunksize=16 << 20, resumable=True,
                                                        mimetype="video/mp4"))
    response, tries = None, 0
    while response is None:
        try:
            status, response = req.next_chunk()
            if status:
                log(f"  upload {int(status.progress() * 100)}%")
        except HttpError as e:
            if e.resp.status not in RETRY_STATUS or tries >= 6:
                raise
            tries += 1
            time.sleep(2 ** tries)
    vid = response["id"]
    result = {"id": vid, "url": f"https://youtu.be/{vid}", "publish_at": publish_at,
              "privacy": response.get("status", {}).get("privacyStatus")}
    if thumb and thumb.exists():
        try:
            yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(thumb))).execute()
            result["thumbnail"] = "set"
        except HttpError as e:  # 403 until the channel is phone-verified
            result["thumbnail"] = f"failed: HTTP {e.resp.status}"
            log(f"  thumbnail not set (HTTP {e.resp.status}); verify the channel by phone")
    return result
