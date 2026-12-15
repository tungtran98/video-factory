"""TikTok Content Posting API: OAuth (Login Kit for Web), draft upload to the creator's inbox, direct post.

Until the app passes TikTok's Content Posting audit, direct posts only work for private accounts, so the
default mode is "draft": the video lands in the TikTok app inbox and the creator taps Post.
Docs: developers.tiktok.com/doc/content-posting-api-reference-upload-video (and -direct-post, -get-video-status).
"""
from __future__ import annotations

import json
import os
import secrets as pysecrets
import time
import urllib.parse
import webbrowser
from pathlib import Path

import requests

from .env import SECRETS

AUTH_URL = "https://www.tiktok.com/v2/auth/authorize/"
TOKEN_URL = "https://open.tiktokapis.com/v2/oauth/token/"
API = "https://open.tiktokapis.com/v2"
TOKEN = SECRETS / "tiktok_token.json"
SCOPES = "user.info.basic,video.upload,video.publish"
MAX_SINGLE = 64_000_000
CHUNK = 10_000_000


class TikTokError(RuntimeError):
    pass


def _client() -> tuple[str, str, str]:
    key, secret = os.environ.get("TIKTOK_CLIENT_KEY", ""), os.environ.get("TIKTOK_CLIENT_SECRET", "")
    redirect = os.environ.get("TIKTOK_REDIRECT_URI", "")
    if not (key and secret and redirect):
        raise TikTokError("TIKTOK_CLIENT_KEY / TIKTOK_CLIENT_SECRET / TIKTOK_REDIRECT_URI missing in .env")
    return key, secret, redirect


def available() -> bool:
    return TOKEN.exists() and all(os.environ.get(k) for k in ("TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET"))


def _save(tok: dict) -> dict:
    now = time.time()
    tok["expires_at"] = now + int(tok.get("expires_in", 7200)) - 120
    tok["refresh_expires_at"] = now + int(tok.get("refresh_expires_in", 0))
    TOKEN.write_text(json.dumps(tok, indent=1), encoding="utf-8")
    return tok


def auth_url(state: str) -> str:
    key, _, redirect = _client()
    return AUTH_URL + "?" + urllib.parse.urlencode({"client_key": key, "response_type": "code", "scope": SCOPES,
                                                   "redirect_uri": redirect, "state": state})


def exchange(code: str) -> dict:
    key, secret, redirect = _client()
    r = requests.post(TOKEN_URL, timeout=30, data={"client_key": key, "client_secret": secret,
                                                    "code": urllib.parse.unquote(code),
                                                    "grant_type": "authorization_code", "redirect_uri": redirect})
    tok = r.json()
    if "access_token" not in tok:
        raise TikTokError(f"token exchange failed: {str(tok)[:300]}")
    return _save(tok)


def login() -> dict:
    """Open the consent page; the redirect page shows a code which the user pastes here."""
    key, secret, redirect = _client()
    state = pysecrets.token_urlsafe(16)
    url = AUTH_URL + "?" + urllib.parse.urlencode({"client_key": key, "response_type": "code", "scope": SCOPES,
                                                   "redirect_uri": redirect, "state": state})
    print("Mo trinh duyet de dang nhap TikTok. Neu khong tu mo, dan link nay vao trinh duyet:\n" + url)
    webbrowser.open(url)
    raw = input("\nDan MA (hoac ca dia chi trang sau khi dang nhap) roi bam Enter:\n> ").strip()
    code = raw
    if "code=" in raw:
        q = urllib.parse.parse_qs(urllib.parse.urlparse(raw).query)
        code = q.get("code", [""])[0]
        if q.get("state", [state])[0] != state:
            raise TikTokError("state mismatch; run the login again")
    r = requests.post(TOKEN_URL, timeout=30, data={"client_key": key, "client_secret": secret,
                                                    "code": urllib.parse.unquote(code),
                                                    "grant_type": "authorization_code", "redirect_uri": redirect})
    tok = r.json()
    if "access_token" not in tok:
        raise TikTokError(f"token exchange failed: {str(tok)[:300]}")
    return _save(tok)


def access_token() -> str:
    if not TOKEN.exists():
        raise TikTokError("not signed in to TikTok (run LOGIN-TIKTOK.bat)")
    tok = json.loads(TOKEN.read_text(encoding="utf-8"))
    if time.time() < tok.get("expires_at", 0):
        return tok["access_token"]
    key, secret, _ = _client()
    r = requests.post(TOKEN_URL, timeout=30, data={"client_key": key, "client_secret": secret,
                                                    "grant_type": "refresh_token",
                                                    "refresh_token": tok["refresh_token"]})
    new = r.json()
    if "access_token" not in new:
        raise TikTokError(f"token refresh failed (sign in again): {str(new)[:300]}")
    return _save(new)["access_token"]


def _post(path: str, body: dict) -> dict:
    r = requests.post(f"{API}{path}", timeout=60, json=body,
                      headers={"Authorization": f"Bearer {access_token()}",
                               "Content-Type": "application/json; charset=UTF-8"})
    data = r.json()
    err = data.get("error") or {}
    if r.status_code >= 300 or err.get("code") not in (None, "ok"):
        raise TikTokError(f"{path}: HTTP {r.status_code} {err.get('code')} {err.get('message', '')[:200]}")
    return data.get("data") or {}


def source_info(size: int) -> dict:
    if size <= MAX_SINGLE:
        return {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": size, "total_chunk_count": 1}
    return {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": CHUNK, "total_chunk_count": size // CHUNK}


def _send(upload_url: str, path: Path, info: dict) -> None:
    size, chunk, n = info["video_size"], info["chunk_size"], info["total_chunk_count"]
    with open(path, "rb") as f:
        for i in range(n):
            start = i * chunk
            end = size - 1 if i == n - 1 else start + chunk - 1  # the last chunk takes the remainder
            f.seek(start)
            body = f.read(end - start + 1)
            for attempt in range(4):
                r = requests.put(upload_url, data=body, timeout=600, headers={
                    "Content-Type": "video/mp4", "Content-Length": str(len(body)),
                    "Content-Range": f"bytes {start}-{end}/{size}"})
                if r.status_code in (201, 206):
                    break
                if r.status_code < 500:
                    raise TikTokError(f"chunk {i + 1}/{n}: HTTP {r.status_code} {r.text[:200]}")
                time.sleep(5 * 2 ** attempt)
            else:
                raise TikTokError(f"chunk {i + 1}/{n} failed after retries")


def upload_draft(path: Path) -> dict:
    info = source_info(path.stat().st_size)
    data = _post("/post/publish/inbox/video/init/", {"source_info": info})
    _send(data["upload_url"], path, info)
    return {"provider": "tiktok", "mode": "draft", "publish_id": data["publish_id"]}


def creator_info() -> dict:
    """Nickname, avatar, allowed privacy levels and interaction limits of the signed-in creator."""
    return _post("/post/publish/creator_info/query/", {})


def direct_post(path: Path, caption: str, privacy: str = "PUBLIC_TO_EVERYONE", cover_ms: int = 1000,
                aigc: bool = True, settings: dict | None = None) -> dict:
    """settings: the creator's choices from the Studio page (privacy, interactions, commercial disclosure)."""
    st = settings or {}
    info = source_info(path.stat().st_size)
    post = {"title": caption[:2200], "privacy_level": st.get("privacy", privacy),
            "disable_comment": not st.get("allow_comment", True), "disable_duet": not st.get("allow_duet", True),
            "disable_stitch": not st.get("allow_stitch", True), "video_cover_timestamp_ms": cover_ms,
            "brand_content_toggle": bool(st.get("brand_content")), "brand_organic_toggle": bool(st.get("brand_organic")),
            "is_aigc": aigc}
    data = _post("/post/publish/video/init/", {"post_info": post, "source_info": info})
    _send(data["upload_url"], path, info)
    return {"provider": "tiktok", "mode": "direct", "publish_id": data["publish_id"]}


def status(publish_id: str) -> dict:
    return _post("/post/publish/status/fetch/", {"publish_id": publish_id})


if __name__ == "__main__":
    from .env import load_env
    load_env()
    t = login()
    print("Da dang nhap TikTok. Quyen:", t.get("scope"))
