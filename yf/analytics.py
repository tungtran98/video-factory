"""Performance feedback: per-video retention and channel progress toward the Partner Program."""
from __future__ import annotations

import datetime as dt

from . import youtube_api as ya
from .env import DATA, read_json, write_json

METRICS = "views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,subscribersGained"


def link_ids(yt, history: list[dict]) -> int:
    """Fill youtube_id for videos published by a scheduler (Upload-Post) by matching titles on the channel."""
    pending = [h for h in history if not h.get("youtube_id")]
    if not pending:
        return 0
    ch = yt.channels().list(part="contentDetails", mine=True).execute()["items"][0]
    uploads = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    by_title, token = {}, None
    for _ in range(4):
        page = yt.playlistItems().list(part="snippet", playlistId=uploads, maxResults=50, pageToken=token).execute()
        for it in page.get("items", []):
            sn = it["snippet"]
            by_title.setdefault(sn["title"].strip(), sn["resourceId"]["videoId"])
        token = page.get("nextPageToken")
        if not token:
            break
    n = 0
    for h in pending:
        vid = by_title.get(h["title"][:100].strip())
        if vid:
            h["youtube_id"] = vid
            n += 1
    return n


def collect(history: list[dict], log=print) -> dict:
    yt = ya.upload_client()
    yta = ya.analytics_client()
    if link_ids(yt, history):
        write_json(DATA / "history.json", history)
    uploaded = [h for h in history if h.get("youtube_id")]
    by_id = {h["youtube_id"]: h for h in uploaded}
    rows = {}
    ids = list(by_id)
    for part in ya.chunks(ids, 50):
        for v in yt.videos().list(part="statistics", id=",".join(part)).execute().get("items", []):
            st = v.get("statistics", {})
            rows[v["id"]] = {"views": int(st.get("viewCount", 0)), "likes": int(st.get("likeCount", 0)),
                             "comments": int(st.get("commentCount", 0))}
    end = dt.date.today().isoformat()
    for part in ya.chunks(ids, 200):
        rep = yta.reports().query(ids="channel==MINE", startDate="2020-01-01", endDate=end, metrics=METRICS,
                                  dimensions="video", filters="video==" + ",".join(part)).execute()
        cols = [c["name"] for c in rep.get("columnHeaders", [])]
        for r in rep.get("rows", []):
            d = dict(zip(cols, r))
            rows.setdefault(d["video"], {}).update(
                minutes=d["estimatedMinutesWatched"], avg_view_seconds=d["averageViewDuration"],
                avg_view_pct=d["averageViewPercentage"], subs_gained=d["subscribersGained"])
    perf = [{"title": by_id[i]["title"], "kind": by_id[i]["kind"], "date": by_id[i]["date"], **rows.get(i, {})}
            for i in ids]

    ch = yt.channels().list(part="statistics", mine=True).execute()["items"][0]["statistics"]
    start = (dt.date.today() - dt.timedelta(days=365)).isoformat()
    tot = yta.reports().query(ids="channel==MINE", startDate=start, endDate=end,
                              metrics="estimatedMinutesWatched").execute().get("rows", [[0]])
    long_minutes = sum(p.get("minutes", 0) for p in perf if p["kind"] == "long")
    summary = {"updated": dt.datetime.now().isoformat(timespec="seconds"),
               "subscribers": int(ch.get("subscriberCount", 0)),
               "watch_hours_365d_all": round(tot[0][0] / 60, 1) if tot and tot[0] else 0,
               "watch_hours_long_tracked": round(long_minutes / 60, 1),
               "videos": perf}
    write_json(DATA / "performance.json", summary)
    log(f"subs {summary['subscribers']}, long-form hours (tracked) {summary['watch_hours_long_tracked']}")
    return summary


def feedback_rows() -> list[dict]:
    """Compact rows for the idea prompt: what retained viewers and what did not."""
    perf = read_json(DATA / "performance.json", {}).get("videos", [])
    return [{k: p.get(k) for k in ("title", "kind", "views", "avg_view_pct", "subs_gained")} for p in perf]
