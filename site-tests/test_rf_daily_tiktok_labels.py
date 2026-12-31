"""The RubbleFront daily clip asks the TikTok uploader for both labels: AI voice and our own brand."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "video" / "rf-daily"))
import post_daily as P  # noqa: E402


def test_the_queue_carries_both_labels(tmp_path, monkeypatch):
    day = tmp_path / "2026-12-31"
    day.mkdir()
    (day / "clip.mp4").write_bytes(b"x")
    profile = tmp_path / "chrome-profile-rubblefront"
    profile.mkdir()
    monkeypatch.setattr(P, "TT_PROFILE", profile)
    monkeypatch.setattr(P, "TT_ROOT", tmp_path / "root")
    monkeypatch.setattr(P.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0))
    assert P.post_tiktok(day, {"post": {"yt_title": "t", "tiktok": "d"}}, True) == 0
    clip = json.loads((tmp_path / "root" / "output" / "post_queue.json").read_text())["candidates"][0]
    assert clip["synthetic_media"] is True and clip["own_brand"] is True
