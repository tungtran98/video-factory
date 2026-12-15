"""Encrypted run state for the cloud runner (GitHub Actions).

Each profile's small state (history, channel profile, run.json files, OAuth tokens) is packed into one
Fernet-encrypted file so it can live on a public repo's `state` branch. Videos are not kept: they are
uploaded in the same job. Key: env STATE_KEY (Fernet key, urlsafe base64 of 32 bytes).

    python -m yf.cloudstate pack <out.bin>      # uses YF_PROFILE
    python -m yf.cloudstate unpack <in.bin>
    python -m yf.cloudstate newkey
"""
from __future__ import annotations

import datetime as dt
import io
import os
import sys
import tarfile
from pathlib import Path

from .env import DATA, PROFILE, ROOT, SECRETS

KEEP_RUN_DAYS = 21


def _secret_files() -> list[Path]:
    names = ["tiktok_token.json"] if PROFILE.startswith("tiktok") else ["token.json", "client_secret.json"]
    return [SECRETS / n for n in names if (SECRETS / n).exists()]


def _state_files() -> list[Path]:
    files = [p for p in DATA.glob("*.json")]
    cutoff = dt.date.today() - dt.timedelta(days=KEEP_RUN_DAYS)
    for run in sorted((DATA / "runs").glob("????-??-??")):
        try:
            if dt.date.fromisoformat(run.name) < cutoff:
                continue
        except ValueError:
            continue
        files += [p for p in run.glob("*.json")]
    search = DATA / "cache" / "archive"
    files += list(search.glob("search-*.json")) if search.exists() else []
    return files + _secret_files()


def _fernet():
    from cryptography.fernet import Fernet
    key = os.environ.get("STATE_KEY", "").strip()
    if not key:
        raise SystemExit("STATE_KEY is not set")
    return Fernet(key.encode())


def pack(out: Path) -> int:
    buf = io.BytesIO()
    files = _state_files()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for f in files:
            tar.add(f, arcname=f.relative_to(ROOT).as_posix())
    out.write_bytes(_fernet().encrypt(buf.getvalue()))
    return len(files)


def unpack(src: Path) -> int:
    data = _fernet().decrypt(src.read_bytes())
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        members = [m for m in tar.getmembers() if m.isfile() and not m.name.startswith(("/", ".."))
                   and ".." not in Path(m.name).parts]
        tar.extractall(ROOT, members=members, filter="data")
    return len(members)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "newkey":
        from cryptography.fernet import Fernet
        print(Fernet.generate_key().decode())
    elif cmd == "pack":
        print(f"packed {pack(Path(sys.argv[2]))} files")
    elif cmd == "unpack":
        print(f"restored {unpack(Path(sys.argv[2]))} files")
    else:
        raise SystemExit(__doc__)
