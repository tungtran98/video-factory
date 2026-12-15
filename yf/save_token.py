"""Store a Claude long-lived OAuth token in .env without echoing it."""
import getpass
import shutil
import os
import subprocess

from .env import ROOT

KEY = "CLAUDE_CODE_OAUTH_TOKEN"


def write_env(token: str) -> None:
    path = ROOT / ".env"
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    out, done = [], False
    for line in lines:
        if line.startswith(KEY + "="):
            out.append(f"{KEY}={token}")
            done = True
        else:
            out.append(line)
    if not done:
        out.append(f"{KEY}={token}")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


def verify(token: str) -> bool:
    env = dict(os.environ, **{KEY: token})
    try:
        r = subprocess.run(
            [shutil.which("claude") or "claude", "-p", "--tools", "", "--no-session-persistence", "Reply with exactly: OK"],
            env=env, capture_output=True, text=True, encoding="utf-8", timeout=180, shell=os.name == "nt",
        )
    except subprocess.TimeoutExpired:
        return False
    return "OK" in (r.stdout or "")


def main() -> int:
    print()
    print("Dan token (bat dau bang sk-ant-oat) roi bam Enter. Ky tu se KHONG hien tren man hinh:")
    token = getpass.getpass("> ").strip()
    if not token.startswith("sk-ant-"):
        print("Token khong dung dinh dang (phai bat dau bang sk-ant-). Chay lai file nay.")
        return 1
    write_env(token)
    print("Da luu token vao .env. Dang kiem tra token...")
    if verify(token):
        print("THANH CONG: token hoat dong. Ban co the dong cua so nay.")
        return 0
    print("Da luu nhung kiem tra chua qua. Bao lai Claude de xem.")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
