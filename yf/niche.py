"""Niche scanner: finds topics where small channels get outsized views (proven demand)."""
from __future__ import annotations

import datetime as dt
import statistics

from . import youtube_api as ya
from .env import DATA, write_json

OUTLIER_MIN_VIEWS = 50_000
OUTLIER_MIN_RATIO = 3.0       # views / subscribers
SMALL_CHANNEL_MAX_SUBS = 100_000


def video_rows(videos: list[dict], channels: dict[str, dict]) -> list[dict]:
    rows = []
    for v in videos:
        ch = channels.get(v["snippet"]["channelId"], {})
        st = ch.get("statistics", {})
        if st.get("hiddenSubscriberCount"):
            continue
        subs = int(st.get("subscriberCount", 0))
        views = int(v.get("statistics", {}).get("viewCount", 0))
        rows.append({
            "id": v["id"],
            "title": v["snippet"]["title"],
            "channel": v["snippet"]["channelTitle"],
            "channel_id": v["snippet"]["channelId"],
            "published": v["snippet"]["publishedAt"],
            "seconds": ya.iso_duration_seconds(v.get("contentDetails", {}).get("duration", "")),
            "views": views,
            "subs": subs,
            "ratio": round(views / max(subs, 100), 2),
        })
    return rows


def is_outlier(r: dict) -> bool:
    return (r["views"] >= OUTLIER_MIN_VIEWS and r["ratio"] >= OUTLIER_MIN_RATIO
            and r["subs"] <= SMALL_CHANNEL_MAX_SUBS)


def score_niche(rows: list[dict], rpm_weight: float) -> dict:
    """Demand signal = distinct small channels with outlier videos, weighted by ad-value tier."""
    outliers = sorted((r for r in rows if is_outlier(r)), key=lambda r: r["ratio"], reverse=True)
    outlier_channels = {r["channel_id"] for r in outliers}
    top_views = sorted((r["views"] for r in rows), reverse=True)[:20]
    return {
        "videos": len(rows),
        "outliers": len(outliers),
        "outlier_channels": len(outlier_channels),
        "median_top20_views": int(statistics.median(top_views)) if top_views else 0,
        "rpm_weight": rpm_weight,
        "score": round(len(outlier_channels) * rpm_weight, 2),
        "top_outliers": outliers[:15],
    }


def search_ids(yt, query: str, days: int, region: str, lang: str, duration: str = "medium") -> list[str]:
    after = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    res = yt.search().list(part="id", q=query, type="video", order="viewCount", publishedAfter=after,
                           regionCode=region, relevanceLanguage=lang, videoDuration=duration,
                           maxResults=50).execute()
    return [i["id"]["videoId"] for i in res.get("items", []) if i["id"].get("videoId")]


def fetch_rows(yt, queries: list[str], days: int, region: str, lang: str) -> list[dict]:
    ids: list[str] = []
    for q in queries:
        ids.extend(search_ids(yt, q, days, region, lang))
    ids = list(dict.fromkeys(ids))
    videos = ya.video_details(yt, ids)
    channels = ya.channel_stats(yt, [v["snippet"]["channelId"] for v in videos])
    return video_rows(videos, channels)


def scan(cfg: dict, log=print) -> dict:
    yt = ya.data_client()
    ch = cfg["channel"]
    days = cfg["niche_scan"]["days"]
    weights = cfg["niche_scan"]["rpm_weight_assumption"]
    results = {}
    for niche in cfg["niche_scan"]["seeds"]:
        log(f"scan: {niche['name']}")
        rows = fetch_rows(yt, niche["queries"], days, ch["region"], ch["language"])
        results[niche["name"]] = score_niche(rows, float(weights.get(niche.get("rpm_tier", "mid"), 1.0)))
    ranked = sorted(results.items(), key=lambda kv: kv[1]["score"], reverse=True)
    report = {"scanned_at": dt.datetime.now().isoformat(timespec="seconds"), "days": days,
              "ranking": [{"niche": k, **{x: v[x] for x in v if x != "top_outliers"}} for k, v in ranked],
              "details": results}
    stamp = dt.date.today().strftime("%Y%m%d")
    write_json(DATA / "niches" / f"scan-{stamp}.json", report)
    write_json(DATA / "niches" / "latest.json", report)
    (DATA / "niches" / f"scan-{stamp}.md").write_text(render_report(report), encoding="utf-8")
    return report


def render_report(report: dict) -> str:
    lines = [f"# Niche scan {report['scanned_at']} (last {report['days']} days)", "",
             "| # | Niche | Score | Small channels with outliers | Outlier videos | Median views top 20 |",
             "|---|---|---|---|---|---|"]
    for i, r in enumerate(report["ranking"], 1):
        lines.append(f"| {i} | {r['niche']} | {r['score']} | {r['outlier_channels']} | {r['outliers']} | "
                     f"{r['median_top20_views']:,} |")
    for name, d in report["details"].items():
        lines += ["", f"## {name}", ""]
        for o in d["top_outliers"][:10]:
            lines.append(f"- {o['views']:,} views / {o['subs']:,} subs (x{o['ratio']}) — {o['title']} "
                         f"(https://youtu.be/{o['id']})")
    return "\n".join(lines) + "\n"


def refresh_outliers(cfg: dict, queries: list[str], log=print) -> list[dict]:
    """Daily refresh of outlier videos for the chosen niche (fuel for idea generation)."""
    yt = ya.data_client()
    ch = cfg["channel"]
    rows = fetch_rows(yt, queries, cfg["niche_scan"]["days"], ch["region"], ch["language"])
    outliers = sorted((r for r in rows if is_outlier(r)), key=lambda r: r["ratio"], reverse=True)
    if len(outliers) < 10:  # widen to strong performers when few strict outliers exist
        extra = sorted((r for r in rows if r not in outliers and r["ratio"] >= 1.0),
                       key=lambda r: r["ratio"], reverse=True)
        outliers += extra[:10 - len(outliers)]
    write_json(DATA / "outliers.json", {"refreshed_at": dt.datetime.now().isoformat(timespec="seconds"),
                                         "videos": outliers[:40]})
    log(f"outliers: {len(outliers)}")
    return outliers[:40]
