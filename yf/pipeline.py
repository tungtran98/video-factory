"""Daily run: idea -> script (critic gate) -> voice -> footage -> render -> thumbnail -> upload.

Each run lives in data/runs/<date>/ with run.json; finished steps are skipped on re-run (resume)."""
from __future__ import annotations

import datetime as dt
import os
import random
import shutil
import traceback
from pathlib import Path

from . import analytics, niche, render, stock, tts, upload, upload_post, visuals, writer
from . import youtube_api as ya
from .env import DATA, ROOT, read_json, write_json

HISTORY = DATA / "history.json"


def preflight(cfg: dict) -> dict:
    import os
    return {
        "claude_cli": bool(os.environ.get("CLAUDE_EXE") or shutil.which("claude")),
        "ffmpeg": bool(shutil.which("ffmpeg") and shutil.which("ffprobe")),
        "youtube_read": ya.has_read_access(),
        "youtube_upload": ya.TOKEN.exists(),
        "pexels": stock.available(),
        "fal_images": visuals.art_available(),
        "niche": bool(cfg["channel"].get("niche")),
        "profile": (DATA / "channel.json").exists(),
    }


def ensure_channel(cfg: dict, log=print) -> dict:
    profile = writer.load_profile()
    if profile:
        return profile
    name = cfg["channel"].get("niche")
    outliers: list[dict] = []
    if not name:
        if not ya.has_read_access():
            name = cfg["channel"]["niche_fallback"]
            log(f"no YouTube access yet; using fallback niche: {name}")
        else:
            report = niche.scan(cfg, log)
            name = report["ranking"][0]["niche"]
            outliers = report["details"][name]["top_outliers"]
            log(f"chosen niche: {name}")
        cfg["channel"]["niche"] = name
    profile = writer.channel_profile(cfg, name, outliers)
    profile["niche"] = name
    writer.save_profile(profile)
    return profile


def _voice_scenes(scenes: list[dict], voice: dict, cache: Path, workers: int = 2) -> list[dict]:
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(lambda s: tts.synth(s["narration"], voice["name"], voice["rate"], cache), scenes))
    return [{**s, "wav": wav, "words": words, "duration": dur} for s, (wav, words, dur) in zip(scenes, results)]


def _attach_clips(scenes: list[dict], portrait: bool, cut: float, used: set[int], credits: list) -> None:
    for s in scenes:
        need = max(1, min(4, round((s["duration"] + render.GAP) / cut)))
        clips = []
        if stock.available():
            try:
                clips = stock.videos(s["broll"], need, portrait, used)
                if not clips and " " in s["broll"]:  # retry with a broader query
                    clips = stock.videos(s["broll"].split()[-1], need, portrait, used)
            except stock.StockError:
                clips = []
        credits.extend(c for c in clips if c["author"])
        s["clips"] = clips


def _attach_visuals(cfg: dict, scenes: list[dict], portrait: bool, cut: float, used: set[int],
                    credits: list, log=print) -> None:
    """Animated style: one illustration or map per scene; stock style: footage clips."""
    if cfg["style"]["kind"] == "motion":
        _attach_motion(scenes, portrait, credits, log)
        return
    if cfg["style"]["kind"] not in ("animated", "documentary"):
        _attach_clips(scenes, portrait, cut, used, credits)
        return
    if cfg["style"]["kind"] == "documentary":
        _attach_archive(scenes, portrait, credits, log)
        return

    def one(item):
        i, s = item
        v = s.get("visual") or {}
        s["clips"] = []
        try:
            if v.get("kind") == "map":
                s["still"] = visuals.history_map(int(v["year"]), v.get("highlight") or [],
                                                 tuple(v["center"]), float(v.get("span", 40)),
                                                 v.get("label", ""), portrait)
                return True
            if visuals.art_available():
                s["still"] = visuals.art(v.get("prompt", s["narration"]), cfg["style"]["art_prompt"], portrait,
                                         seed=cfg["style"]["seed"] + i,
                                         model=cfg["style"].get("scene_model", visuals.DEFAULT_MODEL))
        except Exception as e:  # one failed picture must not sink the video
            log(f"  visual {i} failed ({e}); using plain background")
            s.pop("still", None)
        return False

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=4) as pool:
        used_map = list(pool.map(one, enumerate(scenes)))
    if any(used_map):
        credits.append({"author": "", "map": True})


MOTION_TYPES = {"headline", "callout", "counter", "chart", "stamp", "polaroid", "route", "text"}
DARK_BG = [["#1d2b4f", "#0b1020"], ["#2a1d14", "#0d0907"], ["#14302c", "#061412"], ["#34121a", "#0e0507"]]


def _attach_motion(scenes: list[dict], portrait: bool, credits: list, log=print) -> None:
    """Motion style (free): resolve each scene's background and photo cards to local files."""
    avoid: set[str] = {c["commons"]["title"] for c in credits if c.get("commons")}
    for i, s in enumerate(scenes):
        v = s.get("visual") or {}
        bg = v.get("bg") or {}
        layer = {"type": "bg", "motion": bg.get("motion", "zoom-in"), "fit": bool(bg.get("fit"))}
        try:
            if bg.get("map"):
                m = bg["map"]
                layer["image"] = str(visuals.history_map(int(m["year"]), m.get("highlight") or [], tuple(m["center"]),
                                                         float(m.get("span", 40)), m.get("label", ""), portrait))
                layer["fit"] = False
                credits.append({"author": "", "map": True})
            elif bg.get("queries"):
                path, hit = visuals.archive_raw(bg["queries"], avoid)
                layer["image"] = str(path)
                credits.append({"author": "", "commons": hit})
        except Exception as e:  # missing picture: retry with the core subject, then reuse one from this video
            short_q = _core_queries(bg.get("queries") or [])
            try:
                if not short_q:
                    raise visuals.VisualError("no core query")
                path, hit = visuals.archive_raw(short_q, avoid)
                layer["image"] = str(path)
                credits.append({"author": "", "commons": hit})
            except Exception:
                log(f"  scene {i}: background not found ({str(e)[:80]})")
        if "image" not in layer:
            layer["color"] = bg.get("color") or DARK_BG[i % len(DARK_BG)]
        elements = []
        for el in v.get("elements") or []:
            if not isinstance(el, dict) or el.get("type") not in MOTION_TYPES:
                continue
            if el["type"] == "polaroid":
                try:
                    path, hit = visuals.archive_raw(el.get("queries") or [], avoid)
                except Exception:
                    continue
                el = {**el, "image": str(path), "x": el.get("x", 0.5)}
                credits.append({"author": "", "commons": hit})
            if el["type"] == "route" and not bg.get("map"):
                continue
            elements.append(el)
        _lead_early(elements)
        s["clips"] = []
        s["motion"] = [layer, *elements]
    _fill_backgrounds(scenes)


MOTIONS = ["zoom-in", "pan-right", "zoom-out", "pan-left"]


def _core_queries(queries: list[str]) -> list[str]:
    """Shorter search terms: drop years and trailing qualifiers ("Toys R Us store closing 2018" -> "Toys R Us")."""
    stop = {"the", "a", "an", "of", "in", "at", "on", "and", "for", "to", "with"}
    out = []
    for q in queries:
        words = [w for w in q.split() if not w.isdigit()]
        for n in (3, 2):
            if len(words) > n:
                cut = words[:n]
                while cut and cut[-1].lower() in stop:
                    cut = cut[:-1]
                meaningful = [w for w in cut if w.lower() not in stop]
                text = " ".join(cut)
                if len(meaningful) >= 2 and text not in out and text not in queries:
                    out.append(text)
    return out[:3]


def _lead_early(elements: list[dict]) -> None:
    """The first element under the headline must land fast: an empty frame for seconds loses viewers."""
    body = [e for e in elements if e.get("type") != "headline"]
    if body:
        first = min(body, key=lambda e: float(e.get("at", 0) or 0))
        if float(first.get("at", 0) or 0) > 1.2:
            first["at"] = 1.0


def _fill_backgrounds(scenes: list[dict]) -> None:
    """Scenes without a picture reuse one found elsewhere in the same video, never the neighbour's."""
    pool = []
    for s in scenes:
        for layer in s.get("motion") or []:
            img = layer.get("image")
            if img and img not in pool and (layer.get("type") in ("bg", "polaroid")):
                pool.append(img)
    if not pool:
        return
    uses = {img: 0 for img in pool}
    for i, s in enumerate(scenes):
        layer = (s.get("motion") or [{}])[0]
        if layer.get("type") != "bg" or layer.get("image"):
            continue
        near = {(scenes[j].get("motion") or [{}])[0].get("image") for j in (i - 1, i + 1) if 0 <= j < len(scenes)}
        choices = [img for img in pool if img not in near] or pool
        img = min(choices, key=lambda x: (uses[x], pool.index(x)))
        uses[img] += 1
        layer.pop("color", None)
        layer.update({"image": img, "motion": MOTIONS[(i + uses[img]) % len(MOTIONS)], "fit": False})


def _attach_archive(scenes: list[dict], portrait: bool, credits: list, log=print) -> None:
    """Documentary style (free): Commons archival image, title card or map per scene."""
    avoid: set[str] = {c["commons"]["title"] for c in credits if c.get("commons")}
    for i, s in enumerate(scenes):
        v = s.get("visual") or {}
        s["clips"] = []
        try:
            if v.get("kind") == "map":
                s["still"] = visuals.history_map(int(v["year"]), v.get("highlight") or [], tuple(v["center"]),
                                                 float(v.get("span", 40)), v.get("label", ""), portrait)
                credits.append({"author": "", "map": True})
                continue
            if v.get("kind") == "archive":
                try:
                    s["still"], hit = visuals.archive(v.get("queries") or [], portrait, avoid)
                    credits.append({"author": "", "commons": hit})
                    continue
                except visuals.VisualError:
                    log(f"  scene {i}: no archive image, using a title card")
            text = v.get("text") or v.get("card") or " ".join(s["narration"].split()[:4])
            s["still"] = visuals.card(text, portrait, v.get("sub", ""), seed=i)
        except Exception as e:  # one failed picture must not sink the video
            log(f"  visual {i} failed ({e}); using a title card")
            s["still"] = visuals.card(" ".join(s["narration"].split()[:4]), portrait, seed=i)


def _music(cfg: dict) -> Path | None:
    tracks = sorted((ROOT / "assets" / "music").glob("*.mp3"))
    return random.choice(tracks) if tracks and cfg["production"]["music"] else None


def _description(script: dict, chapters: list[tuple[float, str]], credits: list[dict]) -> str:
    parts = [script["description"].strip(), ""]
    if len(chapters) >= 3 and chapters[0][0] == 0:
        parts += [f"{int(t // 60)}:{int(t % 60):02d} {name}" for t, name in chapters] + [""]
    authors = [c["author"] for c in credits if c.get("author")]
    if authors:
        names = ", ".join(dict.fromkeys(authors))
        parts.append(f"Footage: Pexels ({names[:400]})")
    if any(c.get("map") for c in credits):
        parts.append(visuals.MAP_CREDIT)
    commons = visuals.commons_credit([c["commons"] for c in credits if c.get("commons")])
    if commons:
        parts.append(commons[:2500])
    return "\n".join(parts).strip()


def _make_thumbnail(cfg: dict, script: dict, idea: dict, out: Path, log=print) -> None:
    t = script.get("thumbnail") or {}
    if cfg["style"]["kind"] == "documentary" and t:
        imgs, avoid = [None, None], set()
        for k, side in enumerate(("left_queries", "right_queries")):
            try:
                imgs[k], _ = visuals.archive(t.get(side) or [], False, avoid)
            except visuals.VisualError as e:
                log(f"  thumbnail image missing: {e}")
        render.thumbnail_split(imgs[0], imgs[1], t.get("left_label", ""), t.get("right_label", ""),
                               script["thumbnail_text"].upper(), out)
        return
    if cfg["style"]["kind"] == "animated" and t:
        imgs = [None, None]
        if visuals.art_available():
            for k, side in enumerate(("left_prompt", "right_prompt")):
                try:
                    imgs[k] = visuals.art(t.get(side, ""), cfg["style"]["art_prompt"], False,
                                          seed=cfg["style"]["seed"] + 1000 + k,
                                          model=cfg["style"].get("thumbnail_model", visuals.DEFAULT_MODEL))
                except visuals.VisualError as e:
                    log(f"  thumbnail art failed: {e}")
        render.thumbnail_split(imgs[0], imgs[1], t.get("left_label", ""), t.get("right_label", ""),
                               script["thumbnail_text"].upper(), out)
        return
    bg = None
    if stock.available():
        ph = stock.photo(script.get("thumbnail_query") or idea.get("thumbnail_visual", ""))
        bg = ph["path"] if ph else None
    render.thumbnail(script["thumbnail_text"], out, bg)


def run_daily(cfg: dict, upload_enabled: bool = True, log=print, run_date: dt.date | None = None) -> dict:
    today = run_date or dt.date.today()
    run_dir = DATA / "runs" / today.isoformat()
    run_dir.mkdir(parents=True, exist_ok=True)
    state_path = run_dir / "run.json"
    state = read_json(state_path, {"date": today.isoformat(), "steps": {}})

    def save():
        write_json(state_path, state)

    render.BRAND = cfg["channel"].get("brand", render.BRAND)
    render.CAPTION_WORDS = 5 if cfg["channel"].get("language") == "vi" else 0  # Vietnamese words are syllables
    try:
        profile = ensure_channel(cfg, log)
        history = read_json(HISTORY, [])

        if "idea" not in state:
            outliers = []
            if ya.has_read_access():
                outliers = niche.refresh_outliers(cfg, profile.get("search_queries", [])[:4], log)
            else:
                outliers = read_json(DATA / "outliers.json", {}).get("videos", [])
            state["idea"] = writer.pick_idea(cfg, profile, outliers, history, analytics.feedback_rows())
            save()
            log(f"idea: {state['idea']['title']}")

        if "script" not in state:
            script, reviews = writer.produce_script(cfg, profile, state["idea"], log, run_dir / "drafts")
            state["script"], state["reviews"] = script, reviews
            save()
        script = state["script"]
        if not any(h["date"] == today.isoformat() and h["kind"] == "long" for h in history):
            history.append({"date": today.isoformat(), "kind": "long", "title": script["title"],
                            "youtube_id": None})
            write_json(HISTORY, history)
        p = cfg["production"]
        cache = DATA / "cache" / "tts"
        used: set[int] = set()

        long_mp4 = run_dir / "long.mp4"
        if "long" not in state["steps"]:
            credits: list[dict] = []
            scenes = _voice_scenes(script["scenes"], cfg["voice"], cache)
            vertical = p.get("format") == "vertical"
            _attach_visuals(cfg, scenes, vertical, p["cut_seconds_long"], used, credits, log)
            render.render(scenes, long_mp4, run_dir / "work-long", vertical, p["cut_seconds_long"],
                          p["caption_words_long"], _music(cfg), seed=today.toordinal(), log=log)
            offsets = render.scene_offsets([s["duration"] for s in scenes])
            chapters = [(o, s["chapter"]) for o, s in zip(offsets, scenes) if s.get("chapter")]
            _make_thumbnail(cfg, script, state["idea"], run_dir / "thumb.jpg", log)
            state["steps"]["long"] = {"file": str(long_mp4), "description": _description(script, chapters, credits),
                                      "seconds": round(sum(s["duration"] + render.GAP for s in scenes), 1)}
            save()
            shutil.rmtree(run_dir / "work-long", ignore_errors=True)

        for i, short in enumerate(script.get("shorts") or []):
            key = f"short{i + 1}"
            if key in state["steps"]:
                continue
            credits = []
            scenes = _voice_scenes(short["scenes"], cfg["voice"], cache)
            _attach_visuals(cfg, scenes, True, p["cut_seconds_short"], used, credits, log)
            out = run_dir / f"{key}.mp4"
            render.render(scenes, out, run_dir / f"work-{key}", True, p["cut_seconds_short"],
                          p["caption_words_short"], _music(cfg), seed=today.toordinal() + i, log=log)
            desc = f"{short['title']}\n\nFull video on the channel.\n#Shorts"
            state["steps"][key] = {"file": str(out), "title": short["title"], "description": desc}
            save()
            shutil.rmtree(run_dir / f"work-{key}", ignore_errors=True)

        if upload_enabled and cfg["upload"]["enabled"] and _can_upload(cfg):
            try:
                _upload_all(cfg, state, run_dir, today, history, save, log)
            except Exception as e:  # e.g. quota used up: keep the video, the backlog retries it later
                log(f"upload failed, will retry in a later run: {type(e).__name__}: {str(e)[:200]}")
                write_upload_kit(cfg, state, run_dir)
        else:
            kit = write_upload_kit(cfg, state, run_dir)
            log(f"upload skipped (disabled or not signed in); manual upload guide: {kit}")

        if ya.TOKEN.exists():
            try:
                analytics.collect(read_json(HISTORY, []), log)
            except Exception as e:  # analytics lag/permissions must not fail the run
                log(f"analytics skipped: {e}")
        state["status"] = "done"
        save()
    except Exception as e:
        state["status"] = "failed"
        state["error"] = f"{type(e).__name__}: {e}"
        state["trace"] = traceback.format_exc()[-3000:]
        save()
        raise
    return state


def write_upload_kit(cfg: dict, state: dict, run_dir: Path) -> Path:
    """Manual upload sheet for YouTube Studio (used while API uploads are disabled)."""
    import datetime as _dt
    from zoneinfo import ZoneInfo
    up, script = cfg["upload"], state["script"]
    n = min(len(script.get("shorts") or []), len(up["shorts_times"]))
    slots = upload.publish_slots([up["long_time"], *up["shorts_times"][:n]], up["timezone"])
    vn = ZoneInfo("Asia/Ho_Chi_Minh")

    def when(utc: str) -> str:
        t = _dt.datetime.strptime(utc, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=_dt.timezone.utc)
        return (f"{t.astimezone(vn):%d/%m/%Y %H:%M} giờ VN  (= {t.astimezone(ZoneInfo(up['timezone'])):%H:%M} "
                f"giờ New York)")

    tags = ", ".join(script.get("tags", []))
    rows = [("VIDEO DÀI", run_dir / "long.mp4", script["title"], state["steps"]["long"]["description"], tags,
             slots[0], run_dir / "thumb.jpg")]
    for i in range(n):
        st = state["steps"].get(f"short{i + 1}")
        if st:
            rows.append((f"SHORT {i + 1}", Path(st["file"]), st["title"], st["description"],
                         ", ".join(script.get("tags", [])[:10]), slots[i + 1], None))
    lines = ["ĐĂNG TAY TRÊN YOUTUBE STUDIO (studio.youtube.com -> Tạo -> Tải video lên)", ""]
    for name, f, title, desc, tg, slot, thumb in sorted(rows, key=lambda r: r[5]):
        lines += [f"===== {name} =====", f"File: {f}", f"Hẹn giờ: {when(slot)}", "", "Tiêu đề:", title, "",
                  "Mô tả:", desc, "", "Thẻ (Hiện thêm -> Thẻ):", tg]
        if thumb:
            lines += ["", f"Hình thu nhỏ: {thumb}"]
        lines += ["", "Dành cho trẻ em: Không. Nội dung thay đổi/tổng hợp: Không.", "", ""]
    kit = run_dir / "DANG-TAY.txt"
    kit.write_text(chr(10).join(lines), encoding="utf-8")
    return kit


def publish_backlog(cfg: dict, before: dt.date, log=print) -> int:
    """Upload finished runs from earlier days that were never uploaded, oldest first."""
    if not (cfg["upload"]["enabled"] and _can_upload(cfg)):
        return 0
    done = 0
    for run_dir in sorted((DATA / "runs").glob("????-??-??")):
        day = dt.date.fromisoformat(run_dir.name)
        state_path = run_dir / "run.json"
        state = read_json(state_path, {})
        if day >= before or state.get("status") != "done" or "long" not in state.get("steps", {}):
            continue
        keys = ["long", *[k for k in state["steps"] if k.startswith("short")]]
        done_key = "tiktok" if cfg["upload"].get("provider") == "tiktok" else "youtube"
        if all(state["steps"][k].get(done_key) for k in keys):
            continue
        missing = [k for k in keys if not state["steps"][k].get(done_key) and not Path(state["steps"][k]["file"]).exists()]
        if missing:  # cloud runners keep no videos: a run that failed to upload cannot be retried later
            log(f"backlog: run {run_dir.name} has no video files for {missing}; marking it lost")
            state["status"] = "lost"
            write_json(state_path, state)
            continue
        log(f"backlog: publishing run {run_dir.name}")
        history = read_json(HISTORY, [])
        _upload_all(cfg, state, run_dir, day, history, lambda: write_json(state_path, state), log)
        done += 1
    return done


def _can_upload(cfg: dict) -> bool:
    if cfg["upload"].get("provider") == "tiktok":
        from . import tiktok
        return tiktok.available()
    if cfg["upload"].get("provider") == "upload_post":
        return bool(os.environ.get("UPLOAD_POST_API_KEY")) and bool(cfg["upload"].get("upload_post_user"))
    return ya.TOKEN.exists()


def _tiktok_caption(script: dict) -> str:
    tags = " ".join("#" + "".join(t.split()) for t in (script.get("tags") or [])[:6])
    return f"{script['title']}\n\n{script.get('description', '').strip()}\n\n{tags}".strip()


def _upload_tiktok(cfg, state, today, history, save, log):
    from . import tiktok
    step = state["steps"]["long"]
    if step.get("tiktok"):
        return
    up = cfg["upload"]
    if up.get("mode") == "direct":
        settings = up.get("post_settings") or {}
        if not settings.get("auto"):
            raise RuntimeError("direct posting needs the creator's auto-post consent from the Studio page")
        res = tiktok.direct_post(Path(step["file"]), _tiktok_caption(state["script"]), settings=settings)
    else:
        res = tiktok.upload_draft(Path(step["file"]))
        (Path(step["file"]).parent / "TIKTOK-CAPTION.txt").write_text(_tiktok_caption(state["script"]), encoding="utf-8")
    step["tiktok"] = res
    for h in history:
        if h["date"] == today.isoformat() and h["kind"] == "long":
            h["upload_job"] = res["publish_id"]
            h["publish_day"] = dt.date.today().isoformat()
    write_json(HISTORY, history)
    save()
    log(f"  tiktok {res['mode']}: publish_id={res['publish_id']}")


def _upload_all(cfg, state, run_dir, today, history, save, log):
    up = cfg["upload"]
    if up.get("provider") == "tiktok":
        return _upload_tiktok(cfg, state, today, history, save, log)
    script = state["script"]
    n_shorts = min(len(script.get("shorts") or []), len(up["shorts_times"]))
    slots = state.get("slots")
    if not slots:  # fixed once per run so a resumed upload keeps the same day
        slots = upload.publish_slots([up["long_time"], *up["shorts_times"][:n_shorts]], up["timezone"],
                                     not_before=upload.next_free_day(history))
        state["slots"] = slots
        save()
    from zoneinfo import ZoneInfo
    publish_day = dt.datetime.strptime(slots[0], "%Y-%m-%dT%H:%M:%SZ").replace(
        tzinfo=dt.timezone.utc).astimezone(ZoneInfo(up["timezone"])).date().isoformat()
    items = [("long", {"title": script["title"], "description": state["steps"]["long"]["description"],
                       "tags": script.get("tags", [])}, slots[0], run_dir / "thumb.jpg")]
    for i in range(n_shorts):
        s = state["steps"].get(f"short{i + 1}")
        if s:
            items.append((f"short{i + 1}", {"title": s["title"], "description": s["description"],
                                             "tags": script.get("tags", [])[:10]}, slots[i + 1], None))
    for key, meta, publish_at, thumb in items:
        step = state["steps"][key]
        if step.get("youtube"):
            continue
        if up.get("provider") == "upload_post":
            res = upload_post.upload_video(Path(step["file"]), meta, up, publish_at, thumb, log,
                                           idempotency_key=f"{today.isoformat()}-{key}")
        else:
            res = upload.upload_video(Path(step["file"]), meta, up, publish_at, thumb, log)
        if res.get("publish_at") is None and up["privacy"] == "public" and res.get("privacy") == "private":
            log("  WARNING: video stayed private; the API project needs the YouTube audit (see guide)")
        step["youtube"] = res
        entry = next((h for h in history if h["date"] == today.isoformat() and h["kind"] == "long"
                      and key == "long"), None)
        if entry:
            entry["youtube_id"] = res.get("id")
            entry["upload_job"] = res.get("job_id") or res.get("request_id")
            entry["publish_day"] = publish_day
        else:
            history.append({"date": today.isoformat(), "kind": "long" if key == "long" else "short",
                            "title": meta["title"], "youtube_id": res.get("id"),
                            "upload_job": res.get("job_id") or res.get("request_id"),
                            "publish_day": publish_day})
        write_json(HISTORY, history)
        save()
        log(f"  uploaded {key}: {res.get('url') or res.get('job_id')} publish_at={res['publish_at']}")
