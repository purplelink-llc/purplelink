"""The Long Diagonal TikTok poster: waits for YouTube, stages a copy, posts once per day, never touches the render."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video" / "longdiagonal"))
import tiktok_daily as td  # noqa: E402

TITLE = "White to move. Check and a fork. Can you find it? #chess #shorts"


def item(privacy="public", channel=td.pd.CHANNEL):
    return {"snippet": {"channelId": channel, "title": TITLE}, "status": {"privacyStatus": privacy}}


class Day(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)
        self.mp4 = self.dir / "render.mp4"
        self.mp4.write_bytes(b"video")
        self.root, self.ledger = self.dir / "q", self.dir / "ledger.json"
        self.calls = []
        old = td.TTP
        self.addCleanup(setattr, td, "TTP", old)
        td.TTP = self.dir          # exists

    def run_day(self, privacy="public", channel=td.pd.CHANNEL, posts=True, dry=False):
        def upload(d, root):
            self.calls.append(d)
            q = json.loads((root / "output" / "post_queue.json").read_text())
            if posts and not d:
                q["posted_ids"] = [q["candidates"][0]["id"]]
                (root / "output" / "post_queue.json").write_text(json.dumps(q))
                (root / "output" / q["candidates"][0]["split_screen"]).unlink()   # the uploader frees its copy
            return 0
        return td.do_day("2026-12-14", dry, find=lambda d: ("vid", self.mp4), yt=lambda v: item(privacy, channel),
                         upload=upload, root=self.root, ledger=self.ledger)

    def test_waits_until_youtube_is_public(self):
        self.assertEqual(self.run_day(privacy="private"), 0)
        self.assertEqual(self.calls, [])

    def test_blocks_a_video_from_another_channel(self):
        self.assertEqual(self.run_day(channel="UCother"), td.BLOCK)
        self.assertEqual(self.calls, [])

    def test_posts_once_with_ai_label_and_keeps_the_render(self):
        self.assertEqual(self.run_day(), 0)
        self.assertTrue(self.mp4.exists())
        q = json.loads((self.root / "output" / "post_queue.json").read_text())
        c = q["candidates"][0]
        self.assertTrue(c["synthetic_media"])
        self.assertTrue(c["description"].startswith("White to move. Check and a fork. Can you find it?\n\n"))
        self.assertIn("Amy", c["description"])
        self.assertNotIn("#shorts", c["description"])
        self.assertIn("2026-12-14", json.loads(self.ledger.read_text()))
        self.assertEqual(self.run_day(), 0)
        self.assertEqual(len(self.calls), 1)

    def test_a_draft_is_retried_on_the_next_wake(self):
        self.run_day(posts=False)
        self.assertFalse(self.ledger.exists())
        self.run_day()
        self.assertEqual(len(self.calls), 2)
        self.assertIn("2026-12-14", json.loads(self.ledger.read_text()))

    def test_dry_run_records_nothing(self):
        self.assertEqual(self.run_day(dry=True), 0)
        self.assertEqual(self.calls, [True])
        self.assertFalse(self.ledger.exists())


class Clips(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)
        self.root, self.ledger = self.dir / "q", self.dir / "ledger.json"
        old = td.TTP
        self.addCleanup(setattr, td, "TTP", old)
        td.TTP = self.dir
        (self.dir / "weekly").mkdir()
        led = {"clip-ep01-trap": {"video": "a", "publishAt": "2026-12-09T17:00:00Z"},
               "clip-ep01-mistakes": {"video": "b", "publishAt": "2026-12-11T17:00:00Z"},
               "clip-ep00-old": {"video": "z", "publishAt": "2026-12-01T17:00:00Z"},
               "clip-ep02-trap": {"video": "c", "publishAt": "2026-12-20T17:00:00Z"},
               "2026-12-14": {"video": "d", "publishAt": "2026-12-14T22:00:00Z"}}
        (self.dir / "weekly" / "ledger.json").write_text(json.dumps(led))
        for ep, k in [("ep01", "trap"), ("ep01", "mistakes")]:
            p = self.dir / "episodes" / ep / "clips" / k / "out"
            p.mkdir(parents=True)
            (p / "L2dLongTall.mp4").write_bytes(b"v")
        self.calls = []

    def upload(self, d, root):
        q = json.loads((root / "output" / "post_queue.json").read_text())
        self.calls.append(q["candidates"][0])
        q["posted_ids"] = [q["candidates"][0]["id"]]
        (root / "output" / "post_queue.json").write_text(json.dumps(q))
        return 0

    def test_due_clips_oldest_first_and_never_before_the_rebrand_or_the_future(self):
        keys = [k for k, _, _ in td.clip_jobs("2026-12-13", root=self.dir)]
        self.assertEqual(keys, ["clip-ep01-trap", "clip-ep01-mistakes"])

    def test_one_clip_per_run_with_clip_caption_and_ai_label(self):
        jobs = td.clip_jobs("2026-12-13", root=self.dir)
        yt = lambda v: {"snippet": {"channelId": td.pd.CHANNEL, "title": "The Legal trap in the Italian Game #shorts"},
                        "status": {"privacyStatus": "public"}}
        for _ in range(3):
            td.do_clip("2026-12-13", False, jobs=jobs, yt=yt, upload=self.upload, root=self.root, ledger=self.ledger)
        self.assertEqual([c["id"] for c in self.calls], ["ld_clip-ep01-trap", "ld_clip-ep01-mistakes"])
        c = self.calls[0]
        self.assertTrue(c["synthetic_media"])
        self.assertTrue(c["description"].startswith("The Legal trap in the Italian Game\n\nFrom this week's opening video"))
        self.assertNotIn("Pause and find", c["description"])
        q = json.loads((self.root / "output" / "post_queue.json").read_text())
        self.assertEqual(q["date"], "2026-12-13")

    def test_private_clip_waits(self):
        jobs = td.clip_jobs("2026-12-13", root=self.dir)
        yt = lambda v: {"snippet": {"channelId": td.pd.CHANNEL, "title": "x"}, "status": {"privacyStatus": "private"}}
        td.do_clip("2026-12-13", False, jobs=jobs, yt=yt, upload=self.upload, root=self.root, ledger=self.ledger)
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
