"""CLI: python -m yf <command>."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys

from .env import DATA, load_config, load_env, save_config


def _log_to_file():
    log_dir = DATA / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    path = log_dir / f"{dt.date.today().isoformat()}.log"

    def log(msg: str):
        line = f"{dt.datetime.now().strftime('%H:%M:%S')} {msg}"
        print(line, flush=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    return log


def _save_niche(cfg: dict) -> None:
    """Persist only the chosen niche; re-read the file so edits made during a long run are kept."""
    disk = load_config()
    if disk["channel"].get("niche") != cfg["channel"].get("niche"):
        disk["channel"]["niche"] = cfg["channel"]["niche"]
        save_config(disk)


def keep_awake(on: bool) -> None:
    """Stop Windows from sleeping while a production run is in progress (no-op elsewhere)."""
    if sys.platform != "win32":
        return
    import ctypes
    ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
    ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="yf")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check", help="show which setup steps are done")
    sub.add_parser("login", help="sign in to YouTube once (opens the browser)")
    sub.add_parser("scan", help="scan seed niches and rank them")
    sub.add_parser("profile", help="(re)create the channel profile for the chosen niche")
    d = sub.add_parser("daily", help="produce today's long video + shorts and upload them")
    d.add_argument("--no-upload", action="store_true")
    d.add_argument("--run-date", help="resume the run folder of another day (YYYY-MM-DD)")
    sub.add_parser("analytics", help="refresh performance data")
    sub.add_parser("publish", help="upload finished runs that were never uploaded")
    args = ap.parse_args(argv)

    load_env()
    cfg = load_config()
    log = _log_to_file()

    if args.cmd == "check":
        from .pipeline import preflight
        print(json.dumps(preflight(cfg), indent=2))
    elif args.cmd == "login":
        from . import youtube_api as ya
        ya.credentials(interactive=True)
        print("signed in; token saved to", ya.token_path())
    elif args.cmd == "scan":
        from . import niche
        report = niche.scan(cfg, log)
        for i, r in enumerate(report["ranking"], 1):
            print(f"{i:2}. {r['niche']:<40} score={r['score']:<6} outlier_channels={r['outlier_channels']}")
    elif args.cmd == "profile":
        from . import pipeline, writer
        (DATA / "channel.json").unlink(missing_ok=True)
        profile = pipeline.ensure_channel(cfg, log)
        _save_niche(cfg)
        print(json.dumps(profile, indent=2, ensure_ascii=False))
    elif args.cmd == "daily":
        from . import pipeline
        run_date = dt.date.fromisoformat(args.run_date) if args.run_date else None
        keep_awake(True)
        try:
            if not args.no_upload:
                try:
                    pipeline.publish_backlog(cfg, run_date or dt.date.today(), log)
                except Exception as e:  # a backlog problem must not stop today's production
                    log(f"backlog publish failed: {type(e).__name__}: {e}")
            state = pipeline.run_daily(cfg, upload_enabled=not args.no_upload, log=log, run_date=run_date)
        finally:
            keep_awake(False)
        _save_niche(cfg)
        log(f"daily run {state.get('status')}")
    elif args.cmd == "publish":
        from . import pipeline
        n = pipeline.publish_backlog(cfg, dt.date.today() + dt.timedelta(days=1), log)
        log(f"published {n} run(s)")
    elif args.cmd == "analytics":
        from . import analytics
        from .env import read_json
        analytics.collect(read_json(DATA / "history.json", []), log)
    return 0


if __name__ == "__main__":
    sys.exit(main())
