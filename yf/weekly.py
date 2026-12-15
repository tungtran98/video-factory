"""Weekly TikTok batch: each day's finished video is added to a GitHub Release for the week it should be posted.

Each run folder is named after its posting day. `plan` lists the posting days still to produce: every day from
today to today + LEAD_DAYS without a finished video, at most MAX_PER_DAY per job, so the queue catches up
quickly and then holds one week of lead. `publish` adds finished videos to the GitHub Release of their posting
week; the owner downloads them and schedules them in TikTok Studio (TikTok's own scheduler).
Runs on the cloud runner with GH_TOKEN set (gh CLI).

    python -m yf.weekly plan     # YF_PROFILE=tiktok-vi; prints dates, one per line
    python -m yf.weekly          # publish finished videos
"""
from __future__ import annotations

import datetime as dt
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from .env import DATA, PROFILE, ROOT, load_config, read_json, write_json

LEAD_DAYS = 7
MAX_PER_DAY = 3


def _gh(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["gh", *args], text=True, capture_output=True, check=check)


def week_of(day: dt.date) -> tuple[dt.date, dt.date]:
    monday = day - dt.timedelta(days=day.weekday())
    return monday, monday + dt.timedelta(days=6)


def asset_names(post_day: dt.date, time_hhmm: str) -> tuple[str, str]:
    stem = f"{post_day.isoformat()}_{time_hhmm.replace(':', 'h')}"
    return f"{stem}.mp4", f"{stem}_mo-ta.txt"


def release_for(post_day: dt.date) -> tuple[str, str]:
    mon, sun = week_of(post_day)
    return f"tiktok-{mon.isoformat()}", f"TikTok: lich dang {mon:%d/%m} - {sun:%d/%m/%Y}"


NOTES = """Huong dan (5-10 phut):
1. Tai tat ca file trong muc Assets ben duoi.
2. Mo https://www.tiktok.com/tiktokstudio/upload tren may tinh (tai khoan giaimacongtrinh.vn).
3. Voi moi video: keo file .mp4 vao, dan noi dung file _mo-ta.txt cung ten vao o mo ta,
   bat "Len lich" (Schedule) va chon dung ngay gio ghi trong ten file, roi bam Len lich.
"""


def redo(log=print) -> int:
    """Re-render runs listed in cloud/redo-<profile>.txt ("YYYY-MM-DD token" per line), each token once:
    the script is kept, the video is rebuilt and replaces the old file in its weekly release."""
    f = ROOT / "cloud" / f"redo-{PROFILE or 'youtube'}.txt"
    n = 0
    for line in (f.read_text(encoding="utf-8").splitlines() if f.exists() else []):
        parts = line.split()
        if len(parts) < 2 or line.startswith("#"):
            continue
        path = DATA / "runs" / parts[0] / "run.json"
        state = read_json(path, {})
        if not state.get("script") or state.get("redo_token") == parts[1]:
            continue
        release = (state.get("steps") or {}).get("long", {}).get("release")
        state["steps"], state["status"], state["redo_token"] = {}, "running", parts[1]
        if release:
            state["prev_release"] = release
        write_json(path, state)
        log(f"redo: {parts[0]} will be rebuilt")
        n += 1
    return n


def plan(today: dt.date | None = None) -> list[dt.date]:
    today = today or dt.date.today()
    out = []
    for i in range(LEAD_DAYS + 1):
        day = today + dt.timedelta(days=i)
        if read_json(DATA / "runs" / day.isoformat() / "run.json", {}).get("status") != "done":
            out.append(day)
    return out[:MAX_PER_DAY]


def publish(log=print) -> int:
    from .pipeline import _tiktok_caption
    cfg = load_config()
    time_hhmm = cfg["upload"].get("long_time", "19:00")
    done = 0
    for run_dir in sorted((DATA / "runs").glob("????-??-??")):
        state_path = run_dir / "run.json"
        state = read_json(state_path, {})
        step = (state.get("steps") or {}).get("long")
        if state.get("status") != "done" or not step or step.get("release"):
            continue
        video = Path(step["file"])
        if not video.exists():
            continue
        post_day = dt.date.fromisoformat(run_dir.name)
        tag, title = release_for(post_day)
        if _gh("release", "view", tag, check=False).returncode:
            _gh("release", "create", tag, "--title", title, "--notes", NOTES, "--latest=false")
        mp4_name, txt_name = asset_names(post_day, time_hhmm)
        tmp = Path(tempfile.mkdtemp())
        shutil.copy(video, tmp / mp4_name)
        (tmp / txt_name).write_text(_tiktok_caption(state["script"]), encoding="utf-8")
        _gh("release", "upload", tag, str(tmp / mp4_name), str(tmp / txt_name), "--clobber")
        shutil.rmtree(tmp, ignore_errors=True)
        assets = json.loads(_gh("release", "view", tag, "--json", "assets").stdout)["assets"]
        n = sum(1 for a in assets if a["name"].endswith(".mp4"))
        _gh("release", "edit", tag, "--title", f"{title} ({n}/7 video)")
        step["release"] = {"tag": tag, "post_day": post_day.isoformat(), "file": mp4_name}
        write_json(state_path, state)
        log(f"weekly: added {mp4_name} to {tag} ({n}/7)")
        done += 1
    return done


if __name__ == "__main__":
    import sys
    from .env import load_env
    load_env()
    if sys.argv[1:] == ["plan"]:
        redo(log=lambda m: print(m, file=sys.stderr))
        print("\n".join(d.isoformat() for d in plan()))
    else:
        print(f"added {publish()} video(s)")
