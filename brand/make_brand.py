"""Draws the channel logo (800x800) and banner (2560x1440, text inside the 1546x423 safe area)."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT = Path(__file__).resolve().parent
NAVY, NAVY2 = (14, 27, 51), (27, 48, 87)
GOLD, GOLD_DARK = (240, 189, 64), (176, 128, 22)
FONT = "C:/Windows/Fonts/impact.ttf"
FONT2 = "C:/Windows/Fonts/segoeuib.ttf"


def gradient(w, h, top, bottom):
    img = Image.new("RGB", (w, h), top)
    d = ImageDraw.Draw(img)
    for y in range(h):
        t = y / max(1, h - 1)
        d.line([(0, y), (w, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bottom)))
    return img


def temple(d, cx, cy, size, fill):
    """Classical temple icon: pediment, four columns, base steps."""
    s = size
    d.polygon([(cx - 0.62 * s, cy - 0.28 * s), (cx, cy - 0.66 * s), (cx + 0.62 * s, cy - 0.28 * s)], fill=fill)
    d.rectangle([cx - 0.58 * s, cy - 0.24 * s, cx + 0.58 * s, cy - 0.16 * s], fill=fill)
    for k in range(4):
        x = cx - 0.45 * s + k * 0.3 * s
        d.rectangle([x - 0.07 * s, cy - 0.12 * s, x + 0.07 * s, cy + 0.36 * s], fill=fill)
    d.rectangle([cx - 0.62 * s, cy + 0.40 * s, cx + 0.62 * s, cy + 0.48 * s], fill=fill)
    d.rectangle([cx - 0.70 * s, cy + 0.52 * s, cx + 0.70 * s, cy + 0.62 * s], fill=fill)


def coin(img, cx, cy, r):
    glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse([cx - r - 30, cy - r - 30, cx + r + 30, cy + r + 30], fill=(240, 189, 64, 90))
    img.paste(glow.filter(ImageFilter.GaussianBlur(30)), (0, 0), glow.filter(ImageFilter.GaussianBlur(30)))
    d = ImageDraw.Draw(img)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=GOLD)
    d.ellipse([cx - r * 0.88, cy - r * 0.88, cx + r * 0.88, cy + r * 0.88], outline=GOLD_DARK, width=max(4, r // 28))
    temple(d, cx, cy + r * 0.04, r * 0.95, NAVY)


def logo():
    S = 2
    img = gradient(800 * S, 800 * S, NAVY2, NAVY).convert("RGBA")
    coin(img, 400 * S, 400 * S, 290 * S)
    img = img.convert("RGB").resize((800, 800), Image.LANCZOS)
    img.save(OUT / "logo-800.png")


def banner():
    W, H = 2560, 1440
    SAFE_W = 1546  # YouTube shows this centred 1546x423 area on every device
    img = gradient(W, H, NAVY2, NAVY).convert("RGBA")
    lines = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ld = ImageDraw.Draw(lines)
    for x in range(-H, W, 90):  # faint diagonal ledger lines
        ld.line([(x, H), (x + H, 0)], fill=(255, 255, 255, 14), width=2)
    img = Image.alpha_composite(img, lines)
    title = ImageFont.truetype(FONT, 140)
    sub = ImageFont.truetype(FONT2, 42)
    d = ImageDraw.Draw(img)
    tagline = "How fortunes are made and lost, animated"
    text_w = max(d.textlength("PAPER EMPIRES", font=title), d.textlength(tagline, font=sub))
    r, gap = 120, 50
    group = 2 * r + gap + text_w
    assert group <= SAFE_W - 80, group
    x0 = (W - group) / 2
    coin(img, int(x0 + r), 720, r)
    d = ImageDraw.Draw(img)
    tx = x0 + 2 * r + gap
    d.text((tx, 690), "PAPER EMPIRES", font=title, fill=(255, 255, 255), anchor="lb")
    d.text((tx + 4, 770), tagline, font=sub, fill=GOLD, anchor="lb")
    img.convert("RGB").save(OUT / "banner-2560x1440.png")


if __name__ == "__main__":
    logo()
    banner()
    print("ok")
