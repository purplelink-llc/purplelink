"""video/lwyl-daily/post_meta.py: posts only to the pinned Lift While You Lose Page and Instagram account, always with
Meta's AI label, and blocks (exit 2) without a config or on any identity mismatch. Meta is faked; nothing is sent.
Plain unittest: the site job runs `python -m unittest` without pytest."""
import importlib.util, json, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("lwyl_post_meta", ROOT / "video" / "lwyl-daily" / "post_meta.py")
pm = importlib.util.module_from_spec(spec); sys.modules["lwyl_post_meta"] = pm; spec.loader.exec_module(pm)

PIN = {"page_id": "111", "page_name": "Lift While You Lose", "ig_user_id": "222", "ig_username": "liftwhileyoulose", "token": "T"}


class FakeMeta:
    def __init__(self, page="Lift While You Lose", user="liftwhileyoulose"):
        self.page, self.user, self.calls = page, user, []

    def __call__(self, method, url, token, data=None, body=None, headers=None, timeout=60):
        self.calls.append((method, url, dict(data or {})))
        if url.endswith("/111?fields=name"):
            return {"name": self.page}
        if url.endswith("/222?fields=username"):
            return {"username": self.user}
        if url.endswith("/222/media"):
            return {"id": "C1"}
        if "ig-api-upload" in url or url == "https://up.example/x":
            return {"success": True}
        if "fields=status_code" in url:
            return {"status_code": "FINISHED"}
        if url.endswith("/media_publish"):
            return {"id": "M1"}
        if url.endswith("/111/video_reels") and (data or {}).get("upload_phase") == "start":
            return {"video_id": "V1", "upload_url": "https://up.example/x"}
        if url.endswith("/111/video_reels"):
            return {"success": True}
        return {"error": f"unexpected {url}"}


class PostMeta(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.cfg = d / "meta-page.json"
        self.cfg.write_text(json.dumps(PIN))
        self.mp4 = d / "v.mp4"; self.mp4.write_bytes(b"0" * 100)
        self.cap = d / "c.txt"; self.cap.write_text("Education, not medical advice.")
        self._saved = (pm.CONFIG, pm._call)
        self._host, self._sleep = pm.host_video, pm.time.sleep
        pm.CONFIG = self.cfg
        pm.host_video = lambda mp4: None  # no video host unless a test sets one; never the real bucket

    def tearDown(self):
        pm.CONFIG, pm._call = self._saved
        pm.host_video, pm.time.sleep = self._host, self._sleep
        self.tmp.cleanup()

    def run_with(self, fake, *extra):
        pm._call = fake
        return pm.main(["--mp4", str(self.mp4), "--caption-file", str(self.cap), *extra])

    def test_posts_both_with_the_ai_label(self):
        fake = FakeMeta()
        self.assertEqual(self.run_with(fake), 0)
        ig = [d for m, u, d in fake.calls if u.endswith("/222/media")][0]
        fb = [d for m, u, d in fake.calls if u.endswith("/111/video_reels") and d.get("upload_phase") == "finish"][0]
        self.assertEqual(ig["is_ai_generated"], "true")
        self.assertEqual(ig["media_type"], "REELS")
        self.assertEqual(fb["is_ai_generated"], "true")

    def test_upload_error_but_finished_container_still_posts(self):
        fake = FakeMeta()
        real = fake.__call__
        def call(method, url, token, data=None, body=None, headers=None, timeout=60):
            if "ig-api-upload" in url:
                fake.calls.append((method, url, {}))
                return {"error": "HTTP 400 (code 400)"}
            return real(method, url, token, data, body, headers, timeout)
        self.assertEqual(self.run_with(call, "--platform", "instagram"), 0)
        self.assertTrue(any(u.endswith("/media_publish") for _, u, _ in fake.calls))

    def test_upload_error_and_failed_container_does_not_publish(self):
        fake = FakeMeta()
        real = fake.__call__
        def call(method, url, token, data=None, body=None, headers=None, timeout=60):
            if "ig-api-upload" in url:
                return {"error": "HTTP 400 (code 400)"}
            if "fields=status_code" in url:
                return {"status_code": "ERROR"}
            return real(method, url, token, data, body, headers, timeout)
        self.assertEqual(self.run_with(call, "--platform", "instagram"), 3)
        self.assertFalse(any(u.endswith("/media_publish") for _, u, _ in fake.calls))

    def with_host(self):
        deleted = []
        pm.host_video = lambda mp4: ("https://pub.example/v.mp4", lambda: deleted.append(1) or True)
        return deleted

    def test_hosted_video_is_fetched_by_instagram_with_the_ai_label_then_deleted(self):
        deleted, fake = self.with_host(), FakeMeta()
        self.assertEqual(self.run_with(fake, "--platform", "instagram"), 0)
        ig = [d for m, u, d in fake.calls if u.endswith("/222/media")][0]
        self.assertEqual(ig["video_url"], "https://pub.example/v.mp4")
        self.assertEqual(ig["is_ai_generated"], "true")
        self.assertNotIn("upload_type", ig)
        self.assertFalse(any("video_status" in u for _, u, _ in fake.calls))  # Meta refuses it for a video_url
        self.assertFalse(any("ig-api-upload" in u for _, u, _ in fake.calls))
        self.assertEqual(sum(u.endswith("/media_publish") for _, u, _ in fake.calls), 1)
        self.assertEqual(deleted, [1])

    def test_hosted_copy_is_deleted_when_instagram_refuses(self):
        deleted, fake = self.with_host(), FakeMeta()
        real = fake.__call__
        def call(method, url, *a, **k):
            return {"status_code": "ERROR"} if "fields=status_code" in url else real(method, url, *a, **k)
        self.assertEqual(self.run_with(call, "--platform", "instagram"), 3)
        self.assertFalse(any(u.endswith("/media_publish") for _, u, _ in fake.calls))
        self.assertEqual(deleted, [1])

    def test_cut_off_upload_gives_up_after_a_minute_unpublished(self):
        pm.time.sleep = lambda s: None
        fake, polls = FakeMeta(), []
        real = fake.__call__
        def call(method, url, *a, **k):
            if "fields=status_code" in url:
                polls.append(1)
                return {"status_code": "IN_PROGRESS", "video_status": {"uploading_phase": {"status": "error"}}}
            return real(method, url, *a, **k)
        self.assertEqual(self.run_with(call, "--platform", "instagram"), 3)
        self.assertEqual(len(polls), 12)
        self.assertFalse(any(u.endswith("/media_publish") for _, u, _ in fake.calls))

    def test_no_social_config_means_no_host(self):
        saved, pm.SOCIAL_CONFIG = pm.SOCIAL_CONFIG, Path(self.tmp.name) / "none.json"
        try:
            self.assertIsNone(self._host(self.mp4))
        finally:
            pm.SOCIAL_CONFIG = saved

    def test_no_config_blocks(self):
        self.cfg.unlink()
        fake = FakeMeta()
        self.assertEqual(self.run_with(fake), 2)
        self.assertFalse(any(m == "POST" for m, _, _ in fake.calls))

    def test_wrong_account_blocks_and_posts_nothing_there(self):
        for page, user in [("RubbleFront", "liftwhileyoulose"), ("Lift While You Lose", "rubblefront_game")]:
            with self.subTest(page=page, user=user):
                fake = FakeMeta(page=page, user=user)
                self.assertEqual(self.run_with(fake), 2)
                self.assertFalse(any(m == "POST" for m, _, _ in fake.calls))

    def test_dry_run_sends_nothing(self):
        fake = FakeMeta()
        self.assertEqual(self.run_with(fake, "--dry-run"), 0)
        self.assertFalse(any(m == "POST" for m, _, _ in fake.calls))

    def test_brand_and_config_are_lwyl_not_rubblefront(self):
        self.assertEqual(pm.BRAND, "liftwhileyoulose")
        self.assertEqual(self._saved[0], Path.home() / ".purplelink" / "lwyl" / "meta-page.json")


if __name__ == "__main__":
    unittest.main()
