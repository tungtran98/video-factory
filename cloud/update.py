"""Push code changes to the cloud repo (run by the owner via CAP-NHAT-CLOUD.bat). Refuses to push secrets."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    sys.path.insert(0, str(ROOT))
    from cloud.setup import read_env, sh
    env = read_env()
    sh("git", "add", "-A")
    staged = sh("git", "diff", "--cached", "--name-only", capture=True).splitlines()
    if not staged:
        print("Khong co thay doi nao de cap nhat.")
        return
    secrets = [v for k, v in env.items() if v and len(v) >= 12 and k != "TIKTOK_REDIRECT_URI"]
    for name in staged:
        f = ROOT / name
        if name == ".env" or name.startswith(("secrets/", "data")):
            raise SystemExit(f"[LOI] {name} khong duoc day len; dung lai.")
        if f.is_file() and f.stat().st_size < 5_000_000:
            if any(s in f.read_text(encoding="utf-8", errors="ignore") for s in secrets):
                raise SystemExit(f"[LOI] File {name} chua thong tin bi mat; dung lai, khong day len.")
    sh("git", "commit", "-q", "-m", "Update video factory")
    sh("git", "push", "-q", "origin", "main")
    print(f"Da cap nhat {len(staged)} file len cloud.")


if __name__ == "__main__":
    main()
