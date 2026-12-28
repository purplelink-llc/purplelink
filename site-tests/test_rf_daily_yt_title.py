"""video/rf-daily/post_daily.py: a day's YouTube title never repeats a recent day's (2026-12-17 incident).

yt_guard returns, instead of uploading, a video whose title matches one from the last 24 h. On 2026-12-08 and
2026-12-17 the hook opener repeated, so the clip was never uploaded and the ledger said "posted". No test uploads."""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video" / "rf-daily"))
spec = importlib.util.spec_from_file_location("rf_post_daily", ROOT / "video" / "rf-daily" / "post_daily.py")
pd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pd)

T = "Every roll is real. | RubbleFront turn-based tactics"


def day(tmp, name, title, captions=("Tank at Infantry: 66%",), hook=("Every roll is real.", "66%")):
    d = tmp / name
    d.mkdir()
    meta = {"hook": list(hook), "captions": list(captions), "post": {"yt_title": title}}
    (d / "meta.json").write_text(json.dumps(meta))
    return d, meta


def test_fresh_title_is_kept(tmp_path):
    day(tmp_path, "2026-12-16", "One shot. Real odds. | RubbleFront turn-based tactics")
    d, meta = day(tmp_path, "2026-12-17", T)
    assert pd.youtube_title(d, meta) == T


def test_repeated_title_gets_the_shot_caption(tmp_path):
    day(tmp_path, "2026-12-16", T)
    d, meta = day(tmp_path, "2026-12-17", T)
    assert pd.youtube_title(d, meta) == "Every roll is real. Tank at Infantry: 66% | RubbleFront turn-based tactics"


def test_no_free_title_blocks_instead_of_reusing(tmp_path):
    day(tmp_path, "2026-12-16", T)
    d, meta = day(tmp_path, "2026-12-17", T, captions=())
    assert pd.youtube_title(d, meta) is None


def test_older_days_do_not_count(tmp_path):
    day(tmp_path, "2026-12-14", T)
    d, meta = day(tmp_path, "2026-12-17", T)
    assert pd.youtube_title(d, meta) == T


def test_make_clip_title_carries_the_odds():
    src = (ROOT / "video" / "rf-daily" / "make_clip.py").read_text()
    assert '"yt_title": f"{hook[0]} {hook[1]} | RubbleFront turn-based tactics"' in src
