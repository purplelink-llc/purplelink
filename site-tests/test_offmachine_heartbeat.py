"""scripts/offmachine-heartbeat-check.py and the output-watch heartbeat hook (2026-12-01). No network: fetch/post faked."""
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("hbc", ROOT / "scripts" / "offmachine-heartbeat-check.py")
hbc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hbc)

NOW = 1_764_590_400.0  # fixed clock
H = 3600
ENV = {"NTFY_TOPIC": "alert-t", "NTFY_HEARTBEAT_TOPIC": "hb-t"}


def m(msg, ago_h, event="message"):
    return {"event": event, "time": NOW - ago_h * H, "message": msg}


def nd(msgs):
    return "\n".join(json.dumps(x) for x in msgs).encode()


class Decide(unittest.TestCase):
    def test_fresh_heartbeat_is_ok(self):
        self.assertEqual(hbc.decide([m("hb x", 3)], NOW), "ok")

    def test_no_heartbeat_alerts(self):
        self.assertEqual(hbc.decide([], NOW), "alert")

    def test_old_heartbeat_alerts(self):
        self.assertEqual(hbc.decide([m("hb x", 11)], NOW), "alert")

    def test_already_alerted_is_quiet(self):
        self.assertEqual(hbc.decide([m("hb x", 11.5), m("alerted 1", 1)], NOW), "quiet")

    def test_heartbeat_after_alert_recovers_once(self):
        self.assertEqual(hbc.decide([m("alerted 1", 5), m("hb x", 1)], NOW), "recovered")
        self.assertEqual(hbc.decide([m("alerted 1", 5), m("hb x", 2), m("recovered 1", 1)], NOW), "ok")

    def test_open_events_ignored(self):
        self.assertEqual(hbc.decide([m("hb x", 1, event="open")], NOW), "alert")


class Main(unittest.TestCase):
    def run_main(self, msgs, env=ENV):
        posts = []
        rc = hbc.main(fetch=lambda url: nd(msgs), post=lambda url, body, h=None: posts.append((url, body, h)),
                      env=env, now=NOW)
        return rc, posts

    def test_alert_pushes_and_marks(self):
        rc, posts = self.run_main([m("hb x", 12)])
        self.assertEqual(rc, 0)
        self.assertEqual([p[0] for p in posts], ["https://ntfy.sh/alert-t", "https://ntfy.sh/hb-t"])
        self.assertEqual(posts[0][2]["Priority"], "high")
        self.assertTrue(posts[1][1].startswith("alerted"))

    def test_ok_posts_nothing(self):
        self.assertEqual(self.run_main([m("hb x", 1)]), (0, []))

    def test_missing_secret_fails(self):
        self.assertEqual(self.run_main([], env={"NTFY_TOPIC": "a"})[0], 2)

    def test_poll_failure_fails_without_leaking_topic(self):
        def boom(url):
            raise OSError(url)
        import io, contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = hbc.main(fetch=boom, post=lambda *a: None, env=ENV, now=NOW)
        self.assertEqual(rc, 2)
        self.assertNotIn("hb-t", buf.getvalue())
        self.assertNotIn("alert-t", buf.getvalue())

    def test_test_input_sends_test_push(self):
        rc, posts = self.run_main([m("hb x", 1)], env={**ENV, "HB_TEST": "1"})
        self.assertEqual(len(posts), 1)
        self.assertIn("test", posts[0][2]["Title"])


class WatchHook(unittest.TestCase):
    def test_ccair_idle_stop_is_ok(self):
        reg = json.loads((ROOT / "scripts" / "output-watch-registry.json").read_text())
        launchd = next(c for c in reg["checks"] if c["kind"] == "launchd")
        self.assertIn(-15, launchd["ok_codes"]["com.benampel.ccair-voice"])

    def test_watch_posts_heartbeat_unless_no_push(self):
        src = (ROOT / "scripts" / "output-watch.py").read_text()
        self.assertIn("if not a.no_push:\n        heartbeat(now)", src)


if __name__ == "__main__":
    unittest.main()
