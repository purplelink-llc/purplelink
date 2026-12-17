"""Daily how-to uploads go through the YouTube Data API (scripts/howto-publish.py upload, via yt_guard), and the
Studio-only A/B/C thumbnail test is queued instead of blocking the publish when the automation Chrome is signed out.
Fake guard and fake subprocess: no network, no browser. Plain unittest (CI runs the suite without pytest)."""
import datetime as dt
import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("howto_publish_api", ROOT / "scripts" / "howto-publish.py")
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)

TODAY = dt.date(2026, 12, 17)


class FakeGuard:
    def __init__(self, result=None, error=None):
        self.calls, self.result, self.error = [], result, error

    def guarded_upload(self, channel, kind, path, title, desc, **kw):
        self.calls.append((channel, kind, str(path), title, desc, kw))
        if self.error:
            raise self.error
        return self.result


def ok(vid="-abc123DEF4", privacy="public", duplicate=False):
    return {"id": vid, "url": f"https://youtu.be/{vid}", "channel_id": "UCUv28P5SUzT4RLQOmi3EK8w",
            "channel_title": "Purplelink", "privacy": privacy, "duplicate": duplicate, "thumbnail": True}


class Upload(unittest.TestCase):
    def test_upload_uses_the_guard_public_on_purplelink_with_thumbnail_a(self):
        g = FakeGuard(ok())
        vid = H.upload(Path("x-16x9.mp4"), "howto", "Title", "Desc", Path("x-thumb-A.jpg"), guard=g)
        self.assertEqual(vid, "-abc123DEF4")
        channel, kind, _, title, desc, kw = g.calls[0]
        self.assertEqual((channel, kind, title, desc), ("purplelink", "howto", "Title", "Desc"))
        self.assertEqual(kw["privacy"], "public")
        self.assertTrue(kw["thumbnail"].endswith("x-thumb-A.jpg"))

    def test_both_kinds_are_allowed_for_the_purplelink_channel(self):
        reg = json.loads((ROOT / "scripts" / "yt-channels.json").read_text())
        ch = reg.get("purplelink") or reg["channels"]["purplelink"]
        self.assertTrue({"howto", "howto-short"} <= set(ch["kinds"]))
        self.assertIs(ch["confirmed"], True)

    def test_guard_refusal_or_quota_stops_the_publish(self):
        with self.assertRaisesRegex(SystemExit, "upload failed for a.mp4: RuntimeError: quotaExceeded"):
            H.upload(Path("a.mp4"), "howto", "T", "D", Path("A.jpg"), guard=FakeGuard(error=RuntimeError("quotaExceeded")))

    def test_a_video_that_is_not_public_stops_the_publish(self):
        with self.assertRaisesRegex(SystemExit, "is private, not public"):
            H.upload(Path("a.mp4"), "howto", "T", "D", Path("A.jpg"), guard=FakeGuard(ok(privacy="private")))

    def test_publish_no_longer_calls_the_studio_uploader(self):
        self.assertNotIn('"yt-upload.py"', (ROOT / "scripts" / "howto-publish.py").read_text())


class AbTestQueue(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.q = self.tmp / "pending.json"
        self.thumbs = []
        for k in "ABC":
            p = self.tmp / f"t-{k}.jpg"
            p.write_bytes(b"x")
            self.thumbs.append(p)

    def tearDown(self):
        self._tmp.cleanup()

    def test_start_abtest_reports_failure_without_raising(self):
        def run(cmd, **kw):
            self.assertEqual(cmd[2:4], ["start", "-abc123DEF4"])
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="Studio not signed in")
        self.assertEqual(H.start_abtest("-abc123DEF4", self.thumbs, run=run),
                         {"started": False, "detail": "Studio not signed in"})

        def boom(cmd, **kw):
            raise subprocess.TimeoutExpired(cmd, 1200)
        self.assertIs(H.start_abtest("v", self.thumbs, run=boom)["started"], False)

    def test_queue_then_retry_starts_drops_and_keeps(self):
        q, th = self.q, self.thumbs
        H.queue_abtest("old", "s0", th, "signed out", TODAY - dt.timedelta(days=20), path=q)
        H.queue_abtest("good", "s1", th, "signed out", TODAY - dt.timedelta(days=1), path=q)
        H.queue_abtest("bad", "s2", th, "signed out", TODAY, path=q)
        H.queue_abtest("today", "s3", th, "signed out", TODAY, path=q)
        H.queue_abtest("good", "s1", th, "again", TODAY - dt.timedelta(days=1), path=q)  # re-queue replaces
        self.assertEqual([i["video_id"] for i in json.loads(q.read_text())], ["old", "bad", "today", "good"])
        tried = []

        def start(vid, thumbs):
            tried.append(vid)
            return {"started": vid == "good", "detail": "still signed out"}

        out = H.retry_pending_abtests(TODAY, skip={"today"}, path=q, start=start)
        self.assertEqual(out, {"old": "dropped", "bad": "still queued", "good": "started"})
        self.assertEqual(tried, ["bad", "good"])  # old dropped before trying; today's own video skipped
        self.assertEqual([i["video_id"] for i in json.loads(q.read_text())], ["bad", "today"])

    def test_retry_drops_an_entry_whose_thumbnails_are_gone(self):
        H.queue_abtest("v", "s", self.thumbs, "x", TODAY, path=self.q)
        self.thumbs[1].unlink()

        def start(vid, thumbs):
            raise AssertionError("must not start")
        self.assertEqual(H.retry_pending_abtests(TODAY, path=self.q, start=start), {"v": "dropped"})
        self.assertEqual(json.loads(self.q.read_text()), [])

    def test_no_queue_file_means_nothing_to_do(self):
        self.assertEqual(H.retry_pending_abtests(TODAY, path=self.tmp / "none.json"), {})


if __name__ == "__main__":
    unittest.main()
