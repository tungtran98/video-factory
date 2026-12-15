from pathlib import Path

from PIL import Image

from yf import media, render, visuals

SQUARE = {"type": "MultiPolygon", "coordinates": [[[[10, 10], [20, 10], [20, 20], [10, 20], [10, 10]]]]}
FAR = {"type": "MultiPolygon", "coordinates": [[[[40, 40], [41, 40], [41, 41], [40, 40]]]]}
FAKE = {"features": [{"properties": {"NAME": "Ottoman Empire"}, "geometry": SQUARE},
                     {"properties": {"NAME": "Đại Việt"}, "geometry": SQUARE},
                     {"properties": {"NAME": None}, "geometry": FAR}]}


def test_nearest_map_year():
    assert visuals.nearest_map_year(1392) == 1400
    assert visuals.nearest_map_year(-221) == -200
    assert visuals.nearest_map_year(2026) == 2010
    assert visuals._map_name(-323) == "bc323" and visuals._map_name(1492) == "1492"


def test_match_features_ignores_accents_and_case():
    got = visuals.match_features(FAKE["features"], ["dai viet", "ottoman"])
    assert [f["properties"]["NAME"] for f in got] == ["Ottoman Empire", "Đại Việt"]
    assert visuals.match_features(FAKE["features"], ["Joseon"]) == []


def test_history_map_renders(tmp_path, monkeypatch):
    monkeypatch.setattr(visuals, "MAP_CACHE", tmp_path)
    monkeypatch.setattr(visuals, "load_basemap", lambda year: FAKE)
    out = visuals.history_map(-200, ["Ottoman Empire"], (15, 15), 30, "Test label", portrait=False)
    img = Image.open(out)
    assert img.size == (1920, 1080)
    centre = img.getpixel((960, 540))  # both highlighted polities share the centre square
    assert centre in [(214, 69, 65), (242, 159, 5)]


def test_still_scene_renders_with_motion(tmp_path):
    still = tmp_path / "s.png"
    Image.new("RGB", (800, 450), (200, 100, 50)).save(still)
    wav = tmp_path / "a.wav"
    media.run(["-f", "lavfi", "-i", "sine=duration=1.5", "-ac", "1", "-ar", "48000", str(wav)])
    scenes = [{"wav": wav, "words": [], "duration": 1.5, "clips": [], "still": still}]
    out = render.render(scenes, tmp_path / "o.mp4", tmp_path / "w", False, 4.5, 6, log=lambda m: None)
    assert abs(media.duration(out) - 1.75) < 0.2


def test_thumbnail_split(tmp_path):
    a = tmp_path / "a.jpg"
    Image.new("RGB", (1536, 864), (10, 120, 200)).save(a)
    out = render.thumbnail_split(a, None, "1892", "2026", "IT ALL COLLAPSED", tmp_path / "t.jpg")
    img = Image.open(out)
    assert img.size == (1280, 720)
    assert Path(out).stat().st_size < 2_000_000


def test_card_and_framed(tmp_path):
    from PIL import Image
    from yf import visuals
    c = visuals.card("$4.6 BILLION GONE", True, "in four months", seed=1)
    assert Image.open(c).size == (1080, 1920)
    src = tmp_path / "tall.png"
    Image.new("RGB", (300, 900), (200, 10, 10)).save(src)
    out = visuals._framed(src, False, tmp_path / "f.jpg")
    im = Image.open(out)
    assert im.size == (1920, 1080) and im.getpixel((960, 540))[0] > 150


def test_documentary_visual_validation():
    from yf.writer import _scene_errors
    assert _scene_errors({"narration": "x", "visual": {"kind": "archive", "queries": ["a"]}}, "s", True) == []
    assert _scene_errors({"narration": "x", "visual": {"kind": "card", "text": "1720"}}, "s", True) == []
    assert _scene_errors({"narration": "x", "visual": {"kind": "archive", "queries": []}}, "s", True)
