"""Text generation through the Claude Code CLI in headless mode (no tools, no session)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess


class LLMError(RuntimeError):
    pass


def extract_json(text: str):
    """Return the first top-level JSON object or array found in `text`."""
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text[text.find("\n") + 1:] if "\n" in text else text
    starts = [i for i in (text.find("{"), text.find("[")) if i >= 0]
    if not starts:
        raise LLMError(f"no JSON in model output: {text[:300]}")
    start = min(starts)
    closer = "}" if text[start] == "{" else "]"
    end = text.rfind(closer)
    if end <= start:
        raise LLMError(f"unterminated JSON in model output: {text[:300]}")
    try:
        return json.loads(text[start:end + 1])
    except json.JSONDecodeError as e:
        raise LLMError(f"invalid JSON from model ({e}): {text[start:start + 300]}") from e


def _exe() -> str:
    exe = os.environ.get("CLAUDE_EXE") or shutil.which("claude")
    if not exe:
        raise LLMError("claude CLI not found; install Claude Code or set CLAUDE_EXE")
    return exe


def complete(prompt: str, system: str, model: str | None = None, timeout: int = 900) -> str:
    cmd = [_exe(), "-p", "--tools", "", "--no-session-persistence",
           "--system-prompt", system, "--output-format", "text"]
    if model:
        cmd += ["--model", model]
    p = subprocess.run(cmd, input=prompt, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    if p.returncode != 0:
        raise LLMError(f"claude -p failed ({p.returncode}): {(p.stderr or p.stdout).strip()[-500:]}")
    return p.stdout


def complete_json(prompt: str, system: str, model: str | None = None,
                  timeout: int = 900, attempts: int = 2):
    last: Exception | None = None
    for _ in range(attempts):
        try:
            return extract_json(complete(prompt, system + "\nReply with valid JSON only.",
                                         model, timeout))
        except (LLMError, subprocess.TimeoutExpired) as e:
            last = e
    raise LLMError(str(last))
