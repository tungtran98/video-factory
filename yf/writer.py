"""Channel profile, idea selection and script writing with a critic loop."""
from __future__ import annotations

import json
import re

from . import llm
from pathlib import Path

from .env import DATA, read_json, write_json

WRITER_SYSTEM = """You are the head writer of a fast-growing faceless YouTube channel for an English-speaking \
audience (US/UK/CA/AU). You write for retention: every line must earn the next one. You never pad, \
never say "welcome back", "in this video", "smash that like button" or similar filler.

Accuracy rules (hard):
- Use only facts that are widely established and verifiable. Never invent statistics, quotes, names, dates, \
studies or events.
- If you are not sure of an exact number, phrase it qualitatively instead of guessing.
- No medical, legal or financial advice; explain and tell stories instead of instructing.
- No defamation, no claims about living private individuals."""

VI_SYSTEM_HEAD = """You are the head writer of a fast-growing faceless Vietnamese TikTok channel (vertical videos, \
1.5-3 minutes) for viewers in Vietnam. Write everything the audience hears or reads (narration, titles, \
headlines, labels, stamps, descriptions, hashtags) in natural, punchy, conversational Vietnamese with full \
diacritics, like a smart friend explaining. Image search queries stay in English. You write for retention: \
every line must earn the next one. Never pad, never say "xin chào các bạn", "hãy like và follow" or similar."""


def system_prompt(cfg: dict) -> str:
    if cfg["channel"].get("language") == "vi":
        return VI_SYSTEM_HEAD + WRITER_SYSTEM[WRITER_SYSTEM.index("\n\nAccuracy rules"):]
    return WRITER_SYSTEM


CRITIC_SYSTEM = """You are a YouTube retention editor and fact checker for popular animated explainer \
channels. You score scripts the way the audience behaves: people leave in the first 30 seconds unless the hook \
pays off the title, and leave mid-video when nothing new or surprising happens for 60 seconds.
Calibrate against successful channels in the same niche, not against academic history:
5 = would lose most viewers, 6 = weak, 7 = solid and publishable, 8 = top 10% of the niche, 9-10 = exceptional.
Fact severity: "likely_false" ONLY for claims that are clearly wrong, a known myth stated as fact, or \
misattributed. Simplifications, nuance and debatable framing are "unverifiable_detail", never "likely_false"."""

SCORE_KEYS = ["hook", "curiosity_loops", "pacing", "clarity", "specificity", "payoff",
              "title_thumbnail", "originality"]


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower())) - {"the", "a", "an", "of", "to", "in", "and", "is",
                                                          "you", "your", "why", "how", "what", "this"}


def similar(a: str, b: str) -> float:
    wa, wb = _words(a), _words(b)
    return len(wa & wb) / max(1, len(wa | wb))


def channel_profile(cfg: dict, niche: str, outliers: list[dict]) -> dict:
    platform = cfg["channel"].get("platform", "YouTube")
    lang = {"vi": "Vietnamese"}.get(cfg["channel"].get("language"), "English")
    prompt = f"""Design a new {lang}-language faceless {platform} channel in the niche "{niche}".
These videos from SMALL channels recently got far more views than their subscriber count (proven demand):
{json.dumps([{k: o[k] for k in ("title", "views", "subs", "ratio")} for o in outliers[:25]], indent=1)}

Return JSON:
{{"channel_name_options": [5 short brandable names],
 "positioning": "one sentence: what this channel gives viewers that others don't",
 "audience": "who watches and why",
 "tone": "narration voice/tone in one line",
 "formats": [3-4 repeatable episode formats that fit the outlier patterns, each with a one-line description],
 "search_queries": [6 YouTube search queries to monitor competitors in this niche daily],
 "avoid": [topics to avoid for advertiser-friendliness or accuracy risk],
 "description": "channel About text, 2-3 sentences, no links"}}"""
    return llm.complete_json(prompt, system_prompt(cfg), cfg["llm"].get("model"), cfg["llm"]["timeout"])


def pick_idea(cfg: dict, profile: dict, outliers: list[dict], history: list[dict],
              performance: list[dict]) -> dict:
    done = [h["title"] for h in history][-200:]
    prompt = f"""Channel profile:
{json.dumps(profile, indent=1)}

Outlier videos in our niche right now (views far above subscriber count):
{json.dumps([{k: o[k] for k in ("title", "views", "subs", "ratio")} for o in outliers[:30]], indent=1)}

Our own recent videos with performance (learn from what worked and what did not):
{json.dumps(performance[-20:], indent=1) if performance else "none yet"}

Titles we already made (do not repeat these topics):
{json.dumps(done, indent=1) if done else "none yet"}

Propose 12 video ideas for a {cfg['production']['target_minutes']}-minute video. Each must reuse a PROVEN \
pattern from the outliers (topic type, title structure, emotional trigger) but with a fresh angle so it is \
not a copy. Title: max 60 characters, curiosity gap, concrete, no clickbait the video cannot pay off. \
Thumbnail text: max 4 words, complements (not repeats) the title.

Return JSON: {{"ideas": [{{"title": "...", "thumbnail_text": "...", "thumbnail_visual": "what the thumbnail \
image shows, as a stock photo search query", "premise": "2 sentences", "based_on": "outlier title it borrows \
from", "fresh_angle": "...", "format": "one of the profile formats", "curiosity": 1-10, "fit": 1-10, \
"accuracy_risk": "low|medium|high"}}]}}"""
    data = llm.complete_json(prompt, system_prompt(cfg), cfg["llm"].get("model"), cfg["llm"]["timeout"])
    ideas = [i for i in data.get("ideas", []) if i.get("accuracy_risk") == "low"] or \
        [i for i in data.get("ideas", []) if i.get("accuracy_risk") != "high"]
    ideas = [i for i in ideas if all(similar(i["title"], t) < 0.6 for t in done)]
    if not ideas:
        raise llm.LLMError("no usable idea (all high-risk or duplicates)")
    return max(ideas, key=lambda i: (int(i.get("curiosity", 0)) + int(i.get("fit", 0))))


STOCK_RULES = """Split the narration into scenes of 40-80 words. Each scene gets a stock-footage search query (2-4 \
concrete English words describing what is VISIBLE, e.g. "stock market screens", "ancient roman ruins", never \
abstract). Mark the first scene of each section with a short chapter title (first scene chapter must be "Intro").

Also write {n} YouTube Shorts (standalone, 110-135 words each): each starts with a scroll-stopping first line, \
delivers one surprising idea from the video, and ends with a line that makes people want the full video. \
Shorts scenes are 20-40 words.

Return JSON:
{{"title": "...", "thumbnail_text": "...", "thumbnail_query": "stock photo search query",
 "description": "2-3 sentences, first line is a hook; no links, no hashtags spam",
 "tags": [10-15 tags],
 "scenes": [{{"chapter": "Intro or null", "narration": "...", "broll": "..."}}],
 "shorts": [{{"title": "max 60 chars", "scenes": [{{"narration": "...", "broll": "..."}}]}}],
 "claims": [{{"claim": "each factual claim made", "confidence": "high|medium|low"}}]}}"""

ANIMATED_RULES = """This is an ANIMATED explainer: every scene is shown as one cartoon illustration with slow camera \
movement, or as a stylised historical map. Narration tone: witty storyteller, playful but accurate.

Split the narration into scenes of 25-45 words (a new picture every 10-15 seconds). Each scene has a "visual":
- {{"kind": "art", "prompt": "English description of ONE cartoon scene: who (era-appropriate clothing, \
expression), doing what, where. Concrete and visual. No text, no logos, no real brand marks, no likeness of \
living people."}}
- or, when the story is about territory, expansion, trade routes or where something happened: \
{{"kind": "map", "year": integer (negative for BC), "highlight": ["polity names as on a historical world map, \
e.g. Ottoman Empire, Joseon, Qing"], "center": [longitude, latitude], "span": degrees of longitude to show \
(10-120), "label": "max 5 words"}}. Use maps for at most 1 scene in 4.
Mark the first scene of each section with a short chapter title (first scene chapter must be "Intro").

Thumbnail: a before/after split, e.g. left "1892" and right "2026", each half a cartoon illustration, and a \
caption of max 4 words that teases the twist.

Also write {n} YouTube Shorts (standalone, 110-135 words each): each starts with a scroll-stopping first line, \
delivers one surprising moment from the story, and ends with a line that makes people want the full video. \
Shorts scenes are 20-35 words, same visual format.

Return JSON:
{{"title": "...", "thumbnail_text": "the caption",
 "thumbnail": {{"left_label": "...", "right_label": "...", "left_prompt": "...", "right_prompt": "..."}},
 "description": "2-3 sentences, first line is a hook; no links, no hashtags spam",
 "tags": [10-15 tags],
 "scenes": [{{"chapter": "Intro or null", "narration": "...", "visual": {{...}}}}],
 "shorts": [{{"title": "max 60 chars", "scenes": [{{"narration": "...", "visual": {{...}}}}]}}],
 "claims": [{{"claim": "each factual claim made", "confidence": "high|medium|low"}}]}}"""


DOC_RULES = """This is a DOCUMENTARY explainer built from real historical images (engravings, paintings, \
portraits, old photographs, newspapers, share certificates, banknotes) with slow camera movement, plus maps \
and bold title cards. Narration tone: witty storyteller, playful but accurate.

Split the narration into scenes of 25-45 words (a new picture every 10-15 seconds). Each scene has a "visual":
- {{"kind": "archive", "queries": ["2-3 Wikimedia Commons search phrases, most specific first, e.g. \
'John Law portrait', 'Mississippi Company 1720 engraving', 'Paris 18th century street'"], \
"card": "max 5 words shown instead if no image is found"}}. Start each phrase with the exact name as \
Wikipedia writes it, then a disambiguator (e.g. 'John Law economist', 'Isaac Newton Kneller portrait'). Name \
real people, places, buildings, events, objects and years; old public-domain material exists for most things before 1950. Never ask for modern \
logos or living people.
- or {{"kind": "card", "text": "max 5 words: a striking number, date or phrase", "sub": "optional max 8 words"}} \
for the big moments (at most 1 scene in 5).
- or, when the story is about territory, expansion, trade routes or where something happened: \
{{"kind": "map", "year": integer (negative for BC), "highlight": ["polity names as on a historical world map, \
e.g. Ottoman Empire, Joseon, Qing"], "center": [longitude, latitude], "span": degrees of longitude to show \
(10-120), "label": "max 5 words"}}. Use maps for at most 1 scene in 6.
Mark the first scene of each section with a short chapter title (first scene chapter must be "Intro").

Thumbnail: a before/after split, e.g. left "1892" and right "2026", each half a real historical image, and a \
caption of max 4 words that teases the twist.

Also write {n} YouTube Shorts (standalone, 110-135 words each): each starts with a scroll-stopping first line, \
delivers one surprising moment from the story, and ends with a line that makes people want the full video. \
Shorts scenes are 20-35 words, same visual format.

Return JSON:
{{"title": "...", "thumbnail_text": "the caption",
 "thumbnail": {{"left_label": "...", "right_label": "...", "left_queries": ["..."], "right_queries": ["..."]}},
 "description": "2-3 sentences, first line is a hook; no links, no hashtags spam",
 "tags": [10-15 tags],
 "scenes": [{{"chapter": "Intro or null", "narration": "...", "visual": {{...}}}}],
 "shorts": [{{"title": "max 60 chars", "scenes": [{{"narration": "...", "visual": {{...}}}}]}}],
 "claims": [{{"claim": "each factual claim made", "confidence": "high|medium|low"}}]}}"""


MOTION_RULES = """This is an ANIMATED MOTION-GRAPHICS explainer (like the best viral explainer channels): every scene \
is a moving composition: a background picture with camera motion, a big question headline at the top, and \
animated elements that pop in on cue (labels pointing at things, numbers counting up, charts drawing, stamps, \
photo cards, routes on maps). The viewer must see something NEW move every 2-4 seconds. Narration tone: \
witty storyteller, playful but accurate; ask a question, make the viewer wait one beat, then answer it.

Split the narration into scenes of 15-35 words (5-12 seconds each). Each scene has "visual":
{{"bg": {{"queries": ["2-3 Wikimedia Commons search phrases: exact Wikipedia name + disambiguator, e.g. \
'John Law economist portrait', 'Thu Thiem Tunnel'"], "motion": "zoom-in|zoom-out|pan-left|pan-right|pan-up", \
"fit": true if it is a portrait/painting that must not be cropped}} or {{"color": ["#hex", "#hex"]}} for a plain \
dark backdrop, or {{"map": {{"year": int, "highlight": ["polities"], "center": [lon, lat], "span": 10-120, \
"label": "max 4 words"}}}},
 "elements": [ 1-4 of:
  {{"type": "headline", "lines": ["WHITE LINE", "YELLOW QUESTION?"], "at": 0.1}}  (max 3 words per line, ALL CAPS;
     use in most scenes; it is the curiosity hook the scene answers),
  {{"type": "callout", "text": "MAX 3 WORDS", "sub": "max 4 words", "x": 0-1, "y": 0-1, "target": [x, y] or null,
     "at": seconds}}  (a label pointing at something in the picture),
  {{"type": "counter", "from": n, "to": n, "prefix": "$", "suffix": "", "compact": true, "decimals": 0-1,
     "label": "MAX 3 WORDS", "y": 0.3-0.5, "at": s, "dur": 1.5-3}},
  {{"type": "chart", "points": [5-10 numbers], "labels": ["same length, mostly empty strings"], "color": "#FFC928"
     or "#e3262f" for crashes, "y": 0.3, "at": s, "dur": 2-5}},
  {{"type": "stamp", "text": "MAX 3 WORDS", "y": 0.5, "at": s}}  (verdict moments: BANKRUPT, SOLD OUT, FRAUD),
  {{"type": "polaroid", "queries": ["Commons search phrases"], "caption": "place, year", "y": 0.45, "at": s}},
  {{"type": "route", "points": [[x, y], ...], "at": s, "dur": 2}}  (only on map backgrounds),
  {{"type": "text", "text": "max 6 words", "y": 0-1, "yellow": true|false, "at": s}} ]}}
Coordinates are fractions of the frame (x 0 left .. 1 right, y 0 top .. 1 bottom). Keep the band y 0.68-0.80 \
free (captions) and y 0-0.22 for the headline. "at" is seconds after the scene starts; time each element to \
the moment the narration mentions it (about 2.6 words per second). Numbers must match the narration exactly.
Mark the first scene of each section with a short chapter title (first scene chapter must be "Intro").

Thumbnail: a before/after split, e.g. left "1892" and right "2026", each half a real historical image, and a \
caption of max 4 words that teases the twist.

Also write {n} YouTube Shorts (standalone, 110-135 words each): each starts with a scroll-stopping first line, \
delivers one surprising moment from the story, and ends with a line that makes people want the full video. \
Shorts scenes are 12-30 words, same visual format.

Return JSON:
{{"title": "...", "thumbnail_text": "the caption",
 "thumbnail": {{"left_label": "...", "right_label": "...", "left_queries": ["..."], "right_queries": ["..."]}},
 "description": "2-3 sentences, first line is a hook; no links, no hashtags spam",
 "tags": [10-15 tags],
 "scenes": [{{"chapter": "Intro or null", "narration": "...", "visual": {{"bg": {{...}}, "elements": [...]}}}}],
 "shorts": [{{"title": "max 60 chars", "scenes": [{{"narration": "...", "visual": {{...}}}}]}}],
 "claims": [{{"claim": "each factual claim made", "confidence": "high|medium|low"}}]}}"""


def _visual_rules(cfg: dict, n_shorts: int) -> str:
    kind = cfg["style"]["kind"]
    rules = {"animated": ANIMATED_RULES, "documentary": DOC_RULES, "motion": MOTION_RULES}.get(kind, STOCK_RULES)
    return rules.format(n=n_shorts)


TIKTOK_STRUCTURE = """Structure for a viral vertical video:
- Second 0-2: the on-screen headline and first spoken line ask the burning question (about something viewers \
see in daily life or have heard of), e.g. "Hầm Thủ Thiêm nằm dưới đáy sông: người ta ghép nó kiểu gì?".
- Then: why it is hard (stakes), the clever solution step by step, one surprising number, a twist.
- A new question or reveal every 10-15 seconds; each scene's headline asks what that scene answers.
- End with a one-line payoff and a question that invites comments. No greeting, no "follow".
- Length: about {words} words of narration."""


def _script_prompt(cfg: dict, profile: dict, idea: dict) -> str:
    p = cfg["production"]
    if p["shorts_per_long"] == 0:
        words = int(p["target_minutes"] * p["words_per_minute"])
        return f"""Channel profile:
{json.dumps(profile, indent=1, ensure_ascii=False)}

Write the full narration for this vertical video:
{json.dumps(idea, indent=1, ensure_ascii=False)}

{TIKTOK_STRUCTURE.format(words=words)}

{_visual_rules(cfg, 0)}"""
    words = int(p["target_minutes"] * p["words_per_minute"])
    n_shorts = p["shorts_per_long"]
    return f"""Channel profile:
{json.dumps(profile, indent=1)}

Write the full narration for this video:
{json.dumps(idea, indent=1)}

Structure for retention:
- First 15 seconds: immediately deliver on the title's promise with the most intriguing element, raise the \
stakes, open a loop that is only closed near the end. No greeting, no channel intro.
- Every 60-90 seconds: a new reveal, twist or open question (re-hook).
- Concrete examples, vivid images, short spoken sentences, second person where natural.
- End: pay off every open loop, then one line pointing to a related topic the viewer will want next. \
No begging for likes.
- Length: about {words} words of narration in total.

{_visual_rules(cfg, n_shorts)}"""


def write_script(cfg: dict, profile: dict, idea: dict) -> dict:
    return llm.complete_json(_script_prompt(cfg, profile, idea), system_prompt(cfg),
                             cfg["llm"].get("model"), cfg["llm"]["timeout"])


def critique(cfg: dict, script: dict) -> dict:
    prompt = f"""Score this YouTube script (JSON below) from 1-10 on: {", ".join(SCORE_KEYS)}.
Also check facts. For each doubtful claim give a severity: "likely_false" (you believe it is wrong, a \
myth, or misattributed) or "unverifiable_detail" (plausible but the exact number, date or quote is not \
something you can confirm). Then list the most important concrete fixes (quote the weak line and say what \
to do).

Script:
{json.dumps(script, indent=1)}

Return JSON: {{"scores": {{{", ".join(f'"{k}": n' for k in SCORE_KEYS)}}},
 "factual_risks": [{{"claim": "...", "severity": "likely_false|unverifiable_detail", "fix": "..."}}],
 "fixes": ["..."]}}"""
    return llm.complete_json(prompt, CRITIC_SYSTEM, cfg["llm"].get("model"), cfg["llm"]["timeout"])


def likely_false(review: dict) -> int:
    return sum(1 for r in review.get("factual_risks", [])
               if isinstance(r, dict) and r.get("severity") == "likely_false")


def _scores(review: dict) -> list[float]:
    return [float(review.get("scores", {}).get(k, 0)) for k in SCORE_KEYS]


def passes(review: dict, q: dict, floor: bool = False) -> bool:
    """Target gate, or the lower floor used to accept the best draft after the last rewrite."""
    scores = _scores(review)
    each, avg = (q["floor_each"], q["floor_average"]) if floor else (q["min_each"], q["min_average"])
    return min(scores) >= each and sum(scores) / len(scores) >= avg and likely_false(review) == 0


def fact_patch(cfg: dict, script: dict, review: dict) -> dict:
    """Minimal edit pass: fix only the flagged claims, keep everything else word for word."""
    flagged = [r for r in review.get("factual_risks", []) if isinstance(r, dict)]
    prompt = f"""Edit this YouTube script JSON. Change ONLY the sentences that contain the flagged claims below:
- "likely_false": remove the claim or replace it with the accurate version given in "fix".
- "unverifiable_detail": drop the exact figure/quote or hedge it ("reportedly", "roughly", "by some accounts").
Keep every other sentence, the scene count, visuals, titles and the JSON structure exactly as they are.

Flagged claims:
{json.dumps(flagged, indent=1)}

Script:
{json.dumps(script, indent=1)}

Return the full edited script JSON."""
    return llm.complete_json(prompt, system_prompt(cfg), cfg["llm"].get("model"), cfg["llm"]["timeout"])


def rewrite(cfg: dict, profile: dict, idea: dict, script: dict, review: dict) -> dict:
    prompt = (_script_prompt(cfg, profile, idea) + f"""

A previous draft and the editor's review follow. Rewrite the whole script fixing every point. Remove every \
"likely_false" claim. For "unverifiable_detail" claims drop the exact figure or quote and say it \
qualitatively (e.g. "a fortune worth millions today", "reportedly").

Previous draft:
{json.dumps(script, indent=1)}

Review:
{json.dumps(review, indent=1)}""")
    return llm.complete_json(prompt, system_prompt(cfg), cfg["llm"].get("model"), cfg["llm"]["timeout"])


def _scene_errors(sc: dict, where: str, animated: bool) -> list[str]:
    if not sc.get("narration"):
        return [f"{where} missing narration"]
    if not animated:
        return [] if sc.get("broll") else [f"{where} missing broll"]
    v = sc.get("visual") or {}
    if v.get("kind") == "art" and v.get("prompt"):
        return []
    if v.get("kind") == "archive" and isinstance(v.get("queries"), list) and v["queries"]:
        return []
    if v.get("kind") == "card" and v.get("text"):
        return []
    if isinstance(v.get("bg"), dict) and isinstance(v.get("elements"), list):
        return []
    if v.get("kind") == "map" and isinstance(v.get("year"), int) and len(v.get("center") or []) == 2:
        return []
    return [f"{where} has an invalid visual"]


def validate_script(s: dict, animated: bool = False, need_shorts: bool = True) -> list[str]:
    errors = []
    for key in ("title", "thumbnail_text", "description", "scenes") + (("shorts",) if need_shorts else ()):
        if not s.get(key):
            errors.append(f"missing {key}")
    for i, sc in enumerate(s.get("scenes", [])):
        errors += _scene_errors(sc, f"scene {i}", animated)
    for i, sh in enumerate(s.get("shorts", [])):
        if not sh.get("title") or not sh.get("scenes"):
            errors.append(f"short {i} incomplete")
        for j, sc in enumerate(sh.get("scenes", [])):
            errors += _scene_errors(sc, f"short {i} scene {j}", animated)
    if len(s.get("title", "")) > 100:
        errors.append("title over 100 chars")
    return errors


def produce_script(cfg: dict, profile: dict, idea: dict, log=print,
                   draft_dir: Path | None = None) -> tuple[dict, list[dict]]:
    """Write, review, rewrite. Returns the first draft that meets the target gate, else the best draft
    that meets the floor gate; raises when no draft reaches the floor."""
    q = cfg["quality"]
    animated = cfg["style"]["kind"] in ("animated", "documentary", "motion")
    saved = [read_json(draft_dir / f"draft{i}.json", None) for i in range(q["max_rewrites"] + 1)] \
        if draft_dir else []
    saved = [d for d in saved if d]
    script = saved[0]["script"] if saved else write_script(cfg, profile, idea)
    reviews, drafts = [], []
    for round_no in range(q["max_rewrites"] + 1):
        if round_no < len(saved):  # resume: reuse a draft and review from an interrupted run
            script, review, errors = saved[round_no]["script"], saved[round_no]["review"], saved[round_no]["errors"]
            reviews.append(review)
            drafts.append((script, review, errors))
            if not errors and passes(review, q):
                return script, reviews
            if round_no + 1 >= len(saved) and round_no < q["max_rewrites"]:
                script = rewrite(cfg, profile, idea, script, review)
            continue
        errors = validate_script(script, animated, cfg.get("production", {}).get("shorts_per_long", 1) > 0)
        review = critique(cfg, script) if not errors else {"scores": {}, "fixes": errors, "factual_risks": []}
        reviews.append(review)
        drafts.append((script, review, errors))
        if draft_dir:
            write_json(draft_dir / f"draft{round_no}.json", {"script": script, "review": review, "errors": errors})
        sc = _scores(review)
        log(f"  review {round_no}: avg={sum(sc) / len(sc):.1f} min={min(sc):.0f} "
            f"likely_false={likely_false(review)} risks={len(review.get('factual_risks', []))}")
        if not errors and passes(review, q):
            return script, reviews
        if round_no < q["max_rewrites"]:
            script = rewrite(cfg, profile, idea, script, review)
    ok = [(sum(_scores(r)), s) for s, r, e in drafts if not e and passes(r, q, floor=True)]
    if ok:
        log("  target gate not met; using the best draft that meets the floor gate")
        return max(ok, key=lambda x: x[0])[1], reviews
    # Good enough on craft but carries flagged claims: patch only those claims, then validate structure.
    craft = [(sum(_scores(r)), s, r) for s, r, e in drafts
             if not e and passes({**r, "factual_risks": []}, q, floor=True)]
    if craft:
        _, best, review = max(craft, key=lambda x: x[0])
        patched = fact_patch(cfg, best, review)
        if not validate_script(patched, animated, cfg.get("production", {}).get("shorts_per_long", 1) > 0):
            log(f"  fact patch applied to {likely_false(review)} likely-false and "
                f"{len(review.get('factual_risks', [])) - likely_false(review)} soft claims")
            if draft_dir:
                write_json(draft_dir / "patched.json", patched)
            return patched, reviews + [{"fact_patch": True}]
    raise llm.LLMError(f"script failed quality gate after {q['max_rewrites']} rewrites: {reviews[-1]}")


def load_profile() -> dict | None:
    return read_json(DATA / "channel.json", None)


def save_profile(profile: dict) -> None:
    write_json(DATA / "channel.json", profile)
