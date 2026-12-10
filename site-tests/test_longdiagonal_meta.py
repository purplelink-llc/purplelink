"""The Long Diagonal Facebook/Instagram Reel mirror: fail-closed identity, once per day and platform, waits for YouTube."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "video" / "longdiagonal"))
import meta  # noqa: E402
import post_daily as pd  # noqa: E402

CFG = {"page_id": "61597596442689", "page_name": "The Long Diagonal", "ig_user_id": "17841",
       "ig_username": "longdiagonalchess", "token": "t"}


def item(privacy="public", channel=pd.CHANNEL, title="White to move. A quiet move wins. Can you find it? #chess #shorts"):
    return {"snippet": {"channelId": channel, "title": title}, "status": {"privacyStatus": privacy}}


class Identity(unittest.TestCase):
    def test_matching_page_passes(self):
        self.assertIsNone(meta.check_identity(CFG, "facebook", fetch=lambda *a, **k: {"name": "The Long Diagonal"}))

    def test_another_page_blocks(self):
        code, _ = meta.check_identity(CFG, "facebook", fetch=lambda *a, **k: {"name": "RubbleFront"})
        self.assertEqual(code, meta.BLOCK)

    def test_renamed_ig_blocks_and_unlinked_ig_waits(self):
        code, _ = meta.check_identity(CFG, "instagram", fetch=lambda *a, **k: {"username": "rubblefront"})
        self.assertEqual(code, meta.BLOCK)
        code, _ = meta.check_identity(dict(CFG, ig_user_id=None), "instagram")
        self.assertEqual(code, meta.WAIT)


class Day(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.mp4 = Path(self.tmp.name) / "s.mp4"
        self.mp4.write_bytes(b"x")
        self.posts = []

    def run_day(self, led, yt_item=None, ident=lambda c, p: None, fb_code=0):
        def fb(c, v, cap, dry):
            self.posts.append(("facebook", cap))
            return fb_code, "FB1"

        def ig(c, v, cap, dry):
            self.posts.append(("instagram", cap))
            return 0, "IG1"
        return pd.do_day("2026-12-18", CFG, led, False, find=lambda d: ("LyVNPCj7f7s", self.mp4),
                         yt=lambda v: yt_item if yt_item is not None else item(), fb=fb, ig=ig, ident=ident)

    def test_posts_both_once_with_caption_from_the_youtube_title(self):
        led = {}
        self.assertEqual(self.run_day(led), 0)
        self.assertEqual(led["2026-12-18"], {"facebook": "FB1", "instagram": "IG1"})
        cap = self.posts[0][1]
        self.assertTrue(cap.startswith("White to move. A quiet move wins. Can you find it? #chess\n"))
        self.assertNotIn("#shorts", cap)
        self.posts.clear()
        self.assertEqual(self.run_day(led), 0)
        self.assertEqual(self.posts, [])

    def test_nothing_posts_before_youtube_is_public(self):
        led = {}
        self.assertEqual(self.run_day(led, yt_item=item(privacy="private")), 0)
        self.assertEqual(self.posts, [])
        self.assertEqual(led, {})

    def test_a_video_on_another_channel_blocks(self):
        led = {}
        self.assertEqual(self.run_day(led, yt_item=item(channel="UCother")), meta.BLOCK)
        self.assertEqual(self.posts, [])

    def test_instagram_waiting_is_not_a_failure_and_is_retried_later(self):
        led = {}
        wait = lambda c, p: (meta.WAIT, "not linked") if p == "instagram" else None
        self.assertEqual(self.run_day(led, ident=wait), 0)
        self.assertEqual(led["2026-12-18"], {"facebook": "FB1"})
        self.posts.clear()
        self.run_day(led)
        self.assertEqual([p for p, _ in self.posts], ["instagram"])

    def test_a_meta_failure_is_reported_and_not_recorded(self):
        led = {}
        self.assertEqual(self.run_day(led, fb_code=meta.FAIL), meta.FAIL)
        self.assertNotIn("facebook", led.get("2026-12-18", {}))


class Find(unittest.TestCase):
    def test_weekly_ledger_and_the_hand_made_week(self):
        with tempfile.TemporaryDirectory() as t:
            r = Path(t)
            d = r / "weekly" / "weeks" / "2026-12-14" / "2026-12-18-Q0vmW" / "out"
            d.mkdir(parents=True)
            (d / "L2dDashTall.mp4").write_bytes(b"x")
            (r / "weekly" / "ledger.json").write_text(json.dumps({"2026-12-18": {"video": "LyVNPCj7f7s"}}))
            w = r / "episodes" / "shorts-week-2026-12-07"
            (w / "2026-12-10-aWelA" / "out-v4").mkdir(parents=True)
            (w / "2026-12-10-aWelA" / "out-v4" / "short-2026-12-10-v4.mp4").write_bytes(b"x")
            (w / "upload-v4-log.txt").write_text("== 2026-12-10-aWelA\nuploadLimitExceeded\n== 2026-12-10-aWelA\n"
                                                 "https://youtu.be/cahQue2tZ1o\n== 2026-12-11-g1XZ7\nhttps://youtu.be/3M0-o3MInBI\n")
            self.assertEqual(pd.find_short("2026-12-18", r), ("LyVNPCj7f7s", d / "L2dDashTall.mp4"))
            vid, mp4 = pd.find_short("2026-12-10", r)
            self.assertEqual(vid, "cahQue2tZ1o")
            self.assertTrue(str(mp4).endswith("short-2026-12-10-v4.mp4"))
            self.assertEqual(pd.find_short("2026-12-25", r), (None, None))


if __name__ == "__main__":
    unittest.main()
