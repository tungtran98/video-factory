import datetime as dt
import random

import pytest

from yf import llm, niche, render, stock, upload, writer
from yf.youtube_api import iso_duration_seconds


def test_extract_json_object_with_prose_and_fence():
    assert llm.extract_json('Sure!\n```json\n{"a": [1, 2]}\n```') == {"a": [1, 2]}
    assert llm.extract_json('[{"x": 1}] trailing') == [{"x": 1}]
    with pytest.raises(llm.LLMError):
        llm.extract_json("no json here")


def test_iso_duration():
    assert iso_duration_seconds("PT1H2M3S") == 3723
    assert iso_duration_seconds("PT9M") == 540
    assert iso_duration_seconds("P1DT1S") == 86401
    assert iso_duration_seconds("") == 0


def _video(vid, ch, views):
    return {"id": vid, "snippet": {"title": vid, "channelId": ch, "channelTitle": ch,
                                   "publishedAt": "2026-11-01T00:00:00Z"},
            "statistics": {"viewCount": str(views)}, "contentDetails": {"duration": "PT10M"}}


def test_outlier_scoring_counts_distinct_small_channels():
    channels = {"small": {"statistics": {"subscriberCount": "5000"}},
                "small2": {"statistics": {"subscriberCount": "20000"}},
                "big": {"statistics": {"subscriberCount": "2000000"}},
                "hidden": {"statistics": {"hiddenSubscriberCount": True}}}
    videos = [_video("a", "small", 200_000), _video("b", "small", 90_000), _video("c", "small2", 100_000),
              _video("d", "big", 5_000_000), _video("e", "hidden", 1_000_000), _video("f", "small2", 30_000)]
    rows = niche.video_rows(videos, channels)
    assert {r["id"] for r in rows} == {"a", "b", "c", "d", "f"}  # hidden subscriber counts skipped
    res = niche.score_niche(rows, 2.0)
    assert res["outliers"] == 3            # a, b (x18), c (x5); d is a big channel, f below min views
    assert res["outlier_channels"] == 2
    assert res["score"] == 4.0
    assert res["top_outliers"][0]["id"] == "a"


def test_caption_chunks_break_on_count_and_pause():
    words = [{"w": "one", "s": 0.0, "e": 0.2}, {"w": "two", "s": 0.25, "e": 0.4},
             {"w": "three", "s": 0.45, "e": 0.6}, {"w": "four", "s": 1.5, "e": 1.7},
             {"w": "five", "s": 1.75, "e": 1.9}]
    chunks = render.caption_chunks(words, max_words=2)
    assert [c["text"] for c in chunks] == ["one two", "three", "four five"]
    assert chunks[2]["s"] == 1.5


def test_ass_time_and_offsets():
    assert render.ass_time(3725.456) == "1:02:05.46"
    assert render.scene_offsets([2.0, 3.0, 1.0], gap=0.5) == [0.0, 2.5, 6.0]


def test_build_ass_escapes_braces_and_uppercases_shorts():
    out = render.build_ass([{"text": "a {b}", "s": 0, "e": 1}], 1080, 1920, portrait=True)
    assert "A (B)" in out and "PlayResY: 1920" in out


def test_plan_cuts_cover_scene_length():
    clips = [{"path": "x.mp4", "seconds": 10.0}, {"path": "y.mp4", "seconds": 2.0}]
    plan = render.plan_cuts(9.0, clips, 4.5, random.Random(1))
    assert len(plan) == 2 and abs(sum(c["len"] for c in plan) - 9.0) < 0.01
    assert plan[1]["loop"] is True  # 2 s clip stretched over a 4.5 s cut must loop
    assert render.plan_cuts(3.0, [], 4.5, random.Random(1))[0]["path"] is None


def test_pick_file_prefers_smallest_full_hd():
    v = {"video_files": [
        {"file_type": "video/mp4", "width": 3840, "height": 2160, "link": "4k"},
        {"file_type": "video/mp4", "width": 1920, "height": 1080, "link": "hd"},
        {"file_type": "video/mp4", "width": 1280, "height": 720, "link": "sd"}]}
    assert stock.pick_file(v, portrait=False)["link"] == "hd"
    v2 = {"video_files": [{"file_type": "video/mp4", "width": 640, "height": 360, "link": "low"}]}
    assert stock.pick_file(v2, portrait=False)["link"] == "low"


def test_quality_gate():
    q = {"min_each": 7, "min_average": 8, "floor_each": 6, "floor_average": 7}
    good = {"scores": {k: 8 for k in writer.SCORE_KEYS}, "factual_risks": []}
    assert writer.passes(good, q)
    weak = {"scores": {**good["scores"], "hook": 6}, "factual_risks": []}
    assert not writer.passes(weak, q) and writer.passes(weak, q, floor=True)
    vague = {**good, "factual_risks": [{"claim": "x", "severity": "unverifiable_detail"}] * 5}
    assert writer.passes(vague, q)  # soft risks are rewritten, not blocking
    wrong = {**good, "factual_risks": [{"claim": "x", "severity": "likely_false"}]}
    assert not writer.passes(wrong, q) and not writer.passes(wrong, q, floor=True)


def test_produce_script_falls_back_to_best_floor_draft(monkeypatch):
    cfg = {"quality": {"min_each": 7, "min_average": 8, "floor_each": 6, "floor_average": 7, "max_rewrites": 1},
           "style": {"kind": "stock"}}
    draft = {"title": "t", "thumbnail_text": "x", "description": "d",
             "scenes": [{"narration": "n", "broll": "b"}], "shorts": [{"title": "s", "scenes": [{"narration": "n", "broll": "b"}]}]}
    monkeypatch.setattr(writer, "write_script", lambda *a: draft)
    monkeypatch.setattr(writer, "rewrite", lambda *a: dict(draft, title="t2"))
    reviews = iter([{"scores": {k: 7 for k in writer.SCORE_KEYS}}, {"scores": {k: 6 for k in writer.SCORE_KEYS}}])
    monkeypatch.setattr(writer, "critique", lambda *a: next(reviews))
    script, revs = writer.produce_script(cfg, {}, {}, log=lambda m: None)
    assert script["title"] == "t" and len(revs) == 2


def test_validate_script_reports_missing_parts():
    errs = writer.validate_script({"title": "t", "scenes": [{"narration": "n"}], "shorts": []})
    assert "missing thumbnail_text" in errs and "scene 0 missing broll" in errs
    art = {"narration": "n", "visual": {"kind": "art", "prompt": "p"}}
    mp = {"narration": "n", "visual": {"kind": "map", "year": -200, "center": [120, 35]}}
    bad = {"narration": "n", "visual": {"kind": "map", "year": "1400"}}
    errs = writer.validate_script({"title": "t", "thumbnail_text": "x", "description": "d",
                                   "scenes": [art, mp, bad], "shorts": [{"title": "s", "scenes": [art]}]}, True)
    assert errs == ["scene 2 has an invalid visual"]


def test_similar_titles_detected():
    assert writer.similar("Why Kodak Collapsed Overnight", "Why Kodak Really Collapsed Overnight") >= 0.6
    assert writer.similar("Why Kodak Collapsed", "The Secret Life of Octopuses") < 0.2


def test_publish_slots_new_york():
    utc = dt.timezone.utc
    # 08:40 in Vietnam on 11 Dec 2026 = 01:40 UTC = 20:40 on 10 Dec in New York (EST, UTC-5)
    now = dt.datetime(2026, 12, 11, 1, 40, tzinfo=utc)
    slots = upload.publish_slots(["11:00", "09:00", "14:00", "18:00"], "America/New_York", now)
    assert slots == ["2026-12-11T16:00:00Z", "2026-12-11T14:00:00Z", "2026-12-11T19:00:00Z", "2026-12-11T23:00:00Z"]
    # Run late (after 08:30 New York): everything moves to the next day, order kept
    late = dt.datetime(2026, 12, 11, 13, 45, tzinfo=utc)
    assert upload.publish_slots(["09:00"], "America/New_York", late) == ["2026-12-12T14:00:00Z"]
    # Summer time (EDT, UTC-4)
    july = dt.datetime(2027, 7, 1, 1, 40, tzinfo=utc)
    assert upload.publish_slots(["11:00"], "America/New_York", july) == ["2027-07-01T15:00:00Z"]


def test_build_body():
    t = "2026-12-11T16:00:00Z"
    cfg = {"made_for_kids": False, "contains_synthetic_media": False, "privacy": "public", "category_id": 27}
    body = upload.build_body({"title": "x" * 150, "description": "d"}, cfg, t)
    assert body["status"]["privacyStatus"] == "private" and body["status"]["publishAt"] == t
    assert len(body["snippet"]["title"]) == 100
    assert upload.build_body({"title": "x", "description": "d"}, cfg, None)["status"]["privacyStatus"] == "public"


def test_publish_slots_not_before_and_queue():
    import datetime as dt
    from yf.upload import next_free_day, publish_slots
    now = dt.datetime(2026, 12, 15, 1, 0, tzinfo=dt.timezone.utc)  # 20:00 New York, 14 Dec
    hist = [{"publish_day": "2026-12-16"}, {"publish_day": "2026-12-17"}, {"title": "x"}]
    assert next_free_day(hist) == dt.date(2026, 12, 18)
    assert next_free_day([]) is None
    slots = publish_slots(["11:00", "09:00"], "America/New_York", now=now, not_before=next_free_day(hist))
    assert slots == ["2026-12-18T16:00:00Z", "2026-12-18T14:00:00Z"]


def test_upload_post_form():
    from yf.upload_post import build_form
    up = {"upload_post_user": "PaperEmpires", "category_id": 27, "privacy": "public",
          "made_for_kids": False, "contains_synthetic_media": False}
    form = build_form({"title": "T" * 120, "description": "d", "tags": ["a", "b"]}, up, "2026-12-18T16:00:00Z")
    d = dict(form)
    assert d["platform[]"] == "youtube" and d["user"] == "PaperEmpires" and len(d["title"]) == 100
    assert d["scheduled_date"] == "2026-12-18T16:00:00Z" and d["privacyStatus"] == "public"
    assert [v for k, v in form if k == "tags[]"] == ["a", "b"]
    assert "youtube_publish_at" not in d  # would force private


def test_tiktok_chunks_and_caption():
    from yf.pipeline import _tiktok_caption
    from yf.tiktok import source_info
    assert source_info(30_000_000) == {"source": "FILE_UPLOAD", "video_size": 30_000_000,
                                       "chunk_size": 30_000_000, "total_chunk_count": 1}
    big = source_info(150_000_123)
    assert big["chunk_size"] == 10_000_000 and big["total_chunk_count"] == 15
    cap = _tiktok_caption({"title": "Hầm Thủ Thiêm", "description": "Ghép 4 đốt hầm.", "tags": ["kiến thức", "tp hcm"]})
    assert cap.endswith("#kiếnthức #tphcm") and cap.startswith("Hầm Thủ Thiêm")
