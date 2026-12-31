"""The RubbleFront daily clip asks the TikTok uploader for both labels: AI voice and our own brand."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

# By path: other pipelines have a post_daily.py too, and a bare import can return theirs.
ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("rf_post_daily_tiktok", ROOT / "video" / "rf-daily" / "post_daily.py")
P = importlib.util.module_from_spec(spec)
spec.loader.exec_module(P)


class TikTokLabels(unittest.TestCase):
    def test_the_queue_carries_both_labels(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            day = tmp / "2026-12-31"
            day.mkdir()
            (day / "clip.mp4").write_bytes(b"x")
            profile = tmp / "chrome-profile-rubblefront"
            profile.mkdir()
            with mock.patch.object(P, "TT_PROFILE", profile), \
                    mock.patch.object(P, "TT_ROOT", tmp / "root"), \
                    mock.patch.object(P.subprocess, "run", return_value=SimpleNamespace(returncode=0)):
                self.assertEqual(P.post_tiktok(day, {"post": {"yt_title": "t", "tiktok": "d"}}, True), 0)
            clip = json.loads((tmp / "root" / "output" / "post_queue.json").read_text())["candidates"][0]
            self.assertIs(clip["synthetic_media"], True)
            self.assertIs(clip["own_brand"], True)


if __name__ == "__main__":
    unittest.main()
