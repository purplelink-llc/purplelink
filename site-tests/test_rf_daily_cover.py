"""video/rf-daily: clips lead with cover breaking, and only when the game's own log says so."""
import importlib.util
import json
import subprocess
import sys
import unittest
from pathlib import Path

DAILY = Path(__file__).resolve().parents[1] / "video" / "rf-daily"
sys.path.insert(0, str(DAILY))
if importlib.util.find_spec("PIL") is None:      # one CI job has neither Pillow nor pytest
    raise unittest.SkipTest("Pillow is not installed")
mc = importlib.import_module("make_clip")
pick = importlib.import_module("pick_design")

MISS = "LOG Your Bazooka fires at the enemy Infantry (68%): miss. It fires back (40%) and misses."
HIT = "LOG Your Tank fires at the enemy Infantry (73%): hit for 7, destroyed."
DOWN = "LOG The walls at row 3, column 6 are reduced to rubble."
CHIPPED = "LOG The walls at row 3, column 6 are damaged."


def shots(tmp_path, *lines, gen=True):
    f = tmp_path / "log"
    f.write_text("\n".join(lines))
    return mc.parse_log(f, gen)[0]


def test_miss_that_breaks_cover_leads_the_hook(tmp_path):
    s = shots(tmp_path, MISS, DOWN, HIT)
    assert s[0]["broke"] == "wall" and s[1]["broke"] is None
    assert mc.make_hook(s, 0)[0] == "A miss can still break their cover."
    assert mc.make_hook(s, 1)[0] == "Missed the Infantry. Took the wall."
    assert mc.make_hook(s, 2)[0] == "The first shot missed. It still mattered."


def test_damaged_cover_makes_no_claim(tmp_path):
    s = shots(tmp_path, MISS, CHIPPED, HIT)
    assert not any(x["broke"] for x in s)
    assert not any("cover" in h[0].lower() or "wall" in h[0] for h in mc.hook_options(s))


def test_staged_scene_does_not_claim_cover_after_return_fire(tmp_path):
    assert shots(tmp_path, MISS, DOWN, gen=False)[0]["broke"] is None
    assert shots(tmp_path, HIT, DOWN, gen=False)[0]["broke"] == "wall"


def test_every_cover_line_passes_the_lint(tmp_path):
    for log in ((MISS, DOWN, HIT), (HIT, DOWN), (HIT, MISS, DOWN, HIT)):
        s = shots(tmp_path, *log)
        texts = [t for h in mc.hook_options(s) for t in h]
        assert not [t for t in texts if mc.lint(t)]


def test_no_result_words_are_drawn_on_the_video():
    """The game shows the hit, the miss and the falling wall; the overlay only shows the odds."""
    src = (DAILY / "make_clip.py").read_text()
    for word in ("COVER GONE", "MISS\"", "DESTROYED", "CRITICAL HIT", ": missed", "% HIT", "% KILL"):
        assert word not in src, word


def cand(v, biome, *sh, ok=True):
    return {"v": v, "ok": ok, "plan": {"biome": biome, "shape": "line"},
            "shots": [{"foe": f, "hit": h, "broke": b} for f, h, b in sh]}


def test_picker_prefers_the_miss_that_pays_off():
    plain = cand(1, "snow", ("e1", True, False))
    by_hit = cand(2, "snow", ("e1", True, True))
    by_miss = cand(3, "snow", ("e1", False, True), ("e2", True, False))
    paid_off = cand(4, "snow", ("e1", False, True), ("e1", True, False))
    unusable = cand(5, "snow", ("e1", False, True), ok=False)
    assert [pick.story(c) for c in (plain, by_hit, by_miss, paid_off)] == [0, 1, 2, 3]
    assert pick.choose([plain, unusable, by_hit, by_miss, paid_off], {})["v"] == 4
    assert pick.choose([unusable], {}) is None


def test_picker_avoids_yesterday_among_equals():
    a, b = cand(1, "snow", ("e1", True, True)), cand(2, "ruins", ("e1", True, True))
    assert pick.choose([a, b], {"biome": "snow", "shape": "line"})["v"] == 2
