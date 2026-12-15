"""YouTube Data API / Analytics API clients (OAuth desktop flow, optional API key for reads)."""
from __future__ import annotations

import os
from pathlib import Path

from .env import SECRETS

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]
CLIENT_SECRET = SECRETS / "client_secret.json"
TOKEN = SECRETS / "token.json"


class AuthError(RuntimeError):
    pass


def credentials(interactive: bool = False):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    creds = None
    if TOKEN.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN), SCOPES)
    if creds and creds.valid:
        return creds
    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
            TOKEN.write_text(creds.to_json(), encoding="utf-8")
            return creds
        except Exception as e:  # refresh token revoked or expired
            if not interactive:
                raise AuthError(f"YouTube token refresh failed ({e}); run: python -m yf login") from e
    if not interactive:
        raise AuthError("not signed in to YouTube; run: python -m yf login")
    if not CLIENT_SECRET.exists():
        raise AuthError(f"missing {CLIENT_SECRET}; see HUONG-DAN-CAI-DAT.md step 2")
    from google_auth_oauthlib.flow import InstalledAppFlow
    flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRET), SCOPES)
    creds = flow.run_local_server(port=0, prompt="consent", access_type="offline")
    SECRETS.mkdir(parents=True, exist_ok=True)
    TOKEN.write_text(creds.to_json(), encoding="utf-8")
    return creds


def has_read_access() -> bool:
    return bool(os.environ.get("YOUTUBE_API_KEY")) or TOKEN.exists()


def data_client():
    """Data API client for reads: API key if present, else OAuth."""
    from googleapiclient.discovery import build
    key = os.environ.get("YOUTUBE_API_KEY")
    if key:
        return build("youtube", "v3", developerKey=key, cache_discovery=False)
    return build("youtube", "v3", credentials=credentials(), cache_discovery=False)


def upload_client():
    from googleapiclient.discovery import build
    return build("youtube", "v3", credentials=credentials(), cache_discovery=False)


def analytics_client():
    from googleapiclient.discovery import build
    return build("youtubeAnalytics", "v2", credentials=credentials(), cache_discovery=False)


def chunks(items: list, n: int = 50):
    for i in range(0, len(items), n):
        yield items[i:i + n]


def video_details(yt, ids: list[str]) -> list[dict]:
    out = []
    for part in chunks(ids):
        res = yt.videos().list(part="snippet,statistics,contentDetails", id=",".join(part),
                               maxResults=50).execute()
        out.extend(res.get("items", []))
    return out


def channel_stats(yt, ids: list[str]) -> dict[str, dict]:
    out = {}
    for part in chunks(sorted(set(ids))):
        res = yt.channels().list(part="snippet,statistics", id=",".join(part), maxResults=50).execute()
        for c in res.get("items", []):
            out[c["id"]] = c
    return out


def iso_duration_seconds(value: str) -> int:
    """Parse ISO-8601 durations such as PT1H2M3S."""
    import re
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", value or "")
    if not m:
        return 0
    d, h, mi, s = (int(x) if x else 0 for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


def token_path() -> Path:
    return TOKEN
