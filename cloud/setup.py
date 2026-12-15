"""One-time move to the cloud (run by the owner via DUA-LEN-CLOUD.bat).

Steps: GitHub sign-in (gh), Claude token, state key, public repo + push, repo secrets, encrypted state
branch, then the local Windows schedule is switched off so nothing posts twice.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV = ROOT / ".env"
REPO = "video-factory"
SECRET_NAMES = ["STATE_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET",
                "TIKTOK_REDIRECT_URI"]
LOCAL_TASK = "YouTubeFactoryDaily"


def sh(*cmd, check=True, capture=False, env=None, cwd=ROOT) -> str:
    p = subprocess.run(list(cmd), cwd=cwd, env=env, text=True, encoding="utf-8", errors="replace",
                       capture_output=capture)
    if check and p.returncode:
        raise SystemExit(f"\n[LOI] Lenh that bai: {' '.join(cmd[:3])} ...\n{(p.stderr or '')[-800:]}")
    return (p.stdout or "").strip() if capture else ""


def read_env() -> dict:
    out = {}
    for line in ENV.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def set_env(key: str, value: str) -> None:
    lines = ENV.read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(lines):
        if line.startswith(key + "="):
            lines[i] = f"{key}={value}"
            break
    else:
        lines.append(f"{key}={value}")
    ENV.write_text("\n".join(lines) + "\n", encoding="utf-8")


def step(n: int, text: str) -> None:
    print(f"\n=== Buoc {n}: {text} ===")


def main() -> None:
    os.chdir(ROOT)
    step(1, "Dang nhap GitHub")
    if subprocess.run(["gh", "auth", "status"], capture_output=True).returncode:
        print("Trinh duyet se mo. Dang nhap tai khoan GitHub cua kenh, nhap ma hien tren man hinh nay.")
        sh("gh", "auth", "login", "--web", "--git-protocol", "https", "--hostname", "github.com")
    sh("gh", "auth", "setup-git")
    user = json.loads(sh("gh", "api", "user", capture=True))
    login, uid = user["login"], user["id"]
    print(f"Da dang nhap: {login}")

    step(2, "Ma Claude cho may chu")
    env = read_env()
    if not env.get("CLAUDE_CODE_OAUTH_TOKEN"):
        print("Trinh duyet se mo de cap quyen Claude. Xong, cua so nay hien mot ma dai bat dau bang sk-ant-oat.")
        sh(shutil.which("claude") or "claude", "setup-token", check=False)
        from yf.save_token import main as save_token
        save_token()
        env = read_env()
    if not env.get("CLAUDE_CODE_OAUTH_TOKEN"):
        raise SystemExit("[LOI] Chua co ma Claude. Chay lai file nay.")

    step(3, "Khoa ma hoa tien do")
    if not env.get("STATE_KEY"):
        from cryptography.fernet import Fernet
        set_env("STATE_KEY", Fernet.generate_key().decode())
        env = read_env()
    os.environ["STATE_KEY"] = env["STATE_KEY"]

    step(4, "Dua code len GitHub (kho cong khai, khong kem khoa bi mat)")
    if not (ROOT / ".git").exists():
        sh("git", "init", "-q", "-b", "main")
    sh("git", "config", "user.name", login)
    sh("git", "config", "user.email", f"{uid}+{login}@users.noreply.github.com")
    sh("git", "add", "-A")
    staged = sh("git", "diff", "--cached", "--name-only", capture=True).splitlines()
    secrets = [v for k, v in env.items() if v and len(v) >= 12 and k != "TIKTOK_REDIRECT_URI"]
    for name in staged:
        f = ROOT / name
        if f.is_file() and f.stat().st_size < 5_000_000:
            text = f.read_text(encoding="utf-8", errors="ignore")
            if any(s in text for s in secrets) or name.startswith(("secrets/", "data")) or name == ".env":
                raise SystemExit(f"[LOI] File {name} chua thong tin bi mat; dung lai, khong day len.")
    if staged:
        sh("git", "commit", "-q", "-m", "Daily video factory")
    if subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True).returncode:
        exists = subprocess.run(["gh", "repo", "view", f"{login}/{REPO}"], capture_output=True).returncode == 0
        if not exists:
            sh("gh", "repo", "create", REPO, "--public", "--description", "Daily video production")
        sh("git", "remote", "add", "origin", f"https://github.com/{login}/{REPO}.git")
    sh("git", "push", "-q", "-u", "origin", "main")

    step(5, "Cai khoa bi mat vao GitHub Secrets")
    for name in SECRET_NAMES:
        if env.get(name):
            subprocess.run(["gh", "secret", "set", name, "--repo", f"{login}/{REPO}"], input=env[name],
                           text=True, check=True, capture_output=True)
            print(f"  da cai {name}")

    step(6, "Chep tien do hien tai len cloud (da ma hoa)")
    tmp = Path(tempfile.mkdtemp())
    for profile in ("", "tiktok-vi"):
        name = profile or "youtube"
        penv = {**os.environ, "YF_PROFILE": profile}
        sh(sys.executable, "-m", "yf.cloudstate", "pack", str(tmp / f"state-{name}.bin"), env=penv)
    wt = tmp / "wt"
    has_state = subprocess.run(["git", "ls-remote", "--exit-code", "origin", "state"],
                               capture_output=True).returncode == 0
    if has_state:
        sh("git", "fetch", "-q", "origin", "state")
        sh("git", "worktree", "add", "-q", "--detach", str(wt), "origin/state")
    else:
        sh("git", "worktree", "add", "-q", "--orphan", "-b", "state", str(wt))
    for f in tmp.glob("state-*.bin"):
        shutil.copy(f, wt / f.name)
    sh("git", "add", "state-youtube.bin", "state-tiktok-vi.bin", cwd=wt)
    if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=wt).returncode:
        sh("git", "commit", "-q", "-m", "state: initial", cwd=wt)
    sh("git", "push", "-q", "origin", "HEAD:state", cwd=wt)
    sh("git", "worktree", "remove", "--force", str(wt))

    step(7, "Tat lich chay tren laptop (tranh dang trung)")
    if sys.platform == "win32":
        subprocess.run(["schtasks", "/Change", "/TN", LOCAL_TASK, "/DISABLE"], capture_output=True)
        print("  da tat lich tren laptop")

    print(f"\nXONG. Kho code: https://github.com/{login}/{REPO}")
    print("May chu GitHub se tu chay: YouTube 08:40, TikTok 16:00 (gio Viet Nam) moi ngay.")


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    main()
