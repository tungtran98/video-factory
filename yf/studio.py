"""Studio: the owner's local page for posting the channel's videos to TikTok (Content Posting API UX).

Shows the connected creator, a preview of each produced video, an editable caption, a privacy choice with
no default, interaction and commercial-content settings, and TikTok's declarations. It also stores the
owner's consent for scheduled posting of new daily videos with the chosen settings.

    set YF_PROFILE=tiktok-vi && python -m yf.studio      (opens http://127.0.0.1:8765)
"""
from __future__ import annotations

import json
import re
import secrets as pysecrets
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import tiktok
from .env import DATA, load_config, load_env, save_config

PORT = 8765
HTML = (Path(__file__).resolve().parent / "studio_assets" / "studio.html")
_states: set[str] = set()


def _videos() -> list[dict]:
    out = []
    for run in sorted((DATA / "runs").glob("????-??-??"), reverse=True)[:10]:
        st = json.loads((run / "run.json").read_text(encoding="utf-8")) if (run / "run.json").exists() else {}
        step = (st.get("steps") or {}).get("long") or {}
        if not step or not Path(step.get("file", "")).exists():
            continue
        from .pipeline import _tiktok_caption
        out.append({"run": run.name, "title": st["script"]["title"], "caption": _tiktok_caption(st["script"]),
                    "seconds": step.get("seconds"), "posted": bool(step.get("tiktok"))})
    return out


def _settings() -> dict:
    return load_config()["upload"].get("post_settings") or {}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # quiet console
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _redirect(self, url):
        self.send_response(302)
        self.send_header("Location", url)
        self.end_headers()

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        if u.path == "/":
            body = HTML.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif u.path == "/connect":
            state = "studio-" + pysecrets.token_urlsafe(12)
            _states.add(state)
            self._redirect(tiktok.auth_url(state))
        elif u.path == "/callback":
            state = q.get("state", [""])[0]
            if state not in _states or "code" not in q:
                return self._json({"error": q.get("error_description", ["sign-in cancelled"])[0]}, 400)
            _states.discard(state)
            tiktok.exchange(q["code"][0])
            self._redirect("/")
        elif u.path == "/api/state":
            data = {"connected": tiktok.TOKEN.exists(), "videos": _videos(), "settings": _settings()}
            if data["connected"]:
                try:
                    data["creator"] = tiktok.creator_info()
                except Exception as e:  # expired token etc.: ask to reconnect
                    data["connected"], data["error"] = False, str(e)[:200]
            self._json(data)
        elif u.path == "/api/status":
            self._json(tiktok.status(q["id"][0]))
        elif u.path.startswith("/video/") and re.fullmatch(r"/video/\d{4}-\d{2}-\d{2}", u.path):
            self._video(DATA / "runs" / u.path.split("/")[-1] / "long.mp4")
        else:
            self._json({"error": "not found"}, 404)

    def _video(self, f: Path):
        if not f.exists():
            return self._json({"error": "no video"}, 404)
        size = f.stat().st_size
        start, end = 0, size - 1
        m = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
        if m:
            start = int(m.group(1) or 0)
            end = min(int(m.group(2)) if m.group(2) else size - 1, size - 1)
        self.send_response(206 if m else 200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if m:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        with f.open("rb") as fh:
            fh.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = fh.read(min(1 << 20, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        b = self._body()
        try:
            if u.path == "/api/post":
                run = DATA / "runs" / b["run"]
                st = json.loads((run / "run.json").read_text(encoding="utf-8"))
                res = tiktok.direct_post(run / "long.mp4", b["caption"], settings=b)
                st["steps"]["long"]["tiktok"] = res
                (run / "run.json").write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
                self._json(res)
            elif u.path == "/api/settings":
                cfg = load_config()
                keep = {k: b.get(k) for k in ("auto", "privacy", "allow_comment", "allow_duet", "allow_stitch",
                                              "brand_content", "brand_organic")}
                cfg["upload"]["post_settings"] = keep
                cfg["upload"]["mode"] = "direct" if keep["auto"] else "draft"
                save_config(cfg)
                self._json({"saved": True, "mode": cfg["upload"]["mode"]})
            else:
                self._json({"error": "not found"}, 404)
        except Exception as e:
            self._json({"error": str(e)[:300]}, 400)


def main() -> None:
    load_env()
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    url = f"http://127.0.0.1:{PORT}/"
    print(f"Studio: {url}  (dong cua so nay de tat)")
    threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    srv.serve_forever()


if __name__ == "__main__":
    main()
