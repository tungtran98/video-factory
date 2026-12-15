"""Font files: Windows system fonts when present, bundled OFL fonts (yf/fonts/) on Linux/cloud runners."""
from __future__ import annotations

from pathlib import Path

HERE = Path(__file__).resolve().parent / "fonts"
WIN = Path("C:/Windows/Fonts")
MAP = {
    "impact": ("impact.ttf", "Anton-Regular.ttf"),
    "arialbd": ("arialbd.ttf", "BeVietnamPro-Bold.ttf"),
    "georgiai": ("georgiai.ttf", "Lora-Italic-VF.ttf"),
    "seguibl": ("seguibl.ttf", "BeVietnamPro-Black.ttf"),
}


def path(name: str) -> str:
    system, bundled = MAP[name]
    p = WIN / system
    return str(p if p.exists() else HERE / bundled)
