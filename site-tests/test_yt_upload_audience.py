"""yt-upload.py waits for Studio's "not made for kids" radio instead of clicking after a fixed 1 s pause.

On 2026-12-07 the ModernPaper upload raised LookupError at that click and left a private draft. set_not_for_kids polls
until the radio renders, clicks it once, and returns when Studio reports it checked; it raises only if it never shows."""
import importlib.util
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
try:
    import websocket  # noqa: F401
except ImportError:
    sys.modules["websocket"] = types.ModuleType("websocket")

spec = importlib.util.spec_from_file_location("yt_upload_aud", ROOT / "scripts" / "yt-upload.py")
yu = importlib.util.module_from_spec(spec)
spec.loader.exec_module(yu)


class FakeTab:
    def __init__(self, script):
        self.script = list(script)   # what each eval returns, in order; the last value repeats
        self.clicks = 0

    def eval(self, js):
        assert js == yu.AUDIENCE_JS
        return self.script.pop(0) if len(self.script) > 1 else self.script[0]

    def send(self, method, **kw):
        if method == "Input.dispatchMouseEvent" and kw.get("type") == "mousePressed":
            self.clicks += 1


class Clock:
    def __init__(self):
        self.t = 0.0

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


def run(tab, timeout=10):
    c = Clock()
    return yu.set_not_for_kids(tab, timeout=timeout, every=1.0, sleep=c.sleep, clock=c.now)


class Audience(unittest.TestCase):
    def test_waits_for_late_radio_then_clicks_once(self):
        tab = FakeTab([None, None, None, [100, 200], "checked"])
        self.assertTrue(run(tab))
        self.assertEqual(tab.clicks, 1)

    def test_already_checked_needs_no_click(self):
        tab = FakeTab(["checked"])
        self.assertTrue(run(tab))
        self.assertEqual(tab.clicks, 0)

    def test_never_appears_raises(self):
        with self.assertRaises(LookupError):
            run(FakeTab([None]), timeout=5)

    def test_unconfirmed_click_is_retried_then_accepted(self):
        tab = FakeTab([[1, 2]])
        self.assertTrue(run(tab, timeout=6))
        self.assertGreaterEqual(tab.clicks, 2)

    def test_script_finds_radio_by_name_and_wording(self):
        self.assertIn("VIDEO_MADE_FOR_KIDS_NOT_MFK", yu.AUDIENCE_JS)
        self.assertIn("made for kids", yu.AUDIENCE_JS)

    def test_upload_flow_uses_the_wait(self):
        src = (ROOT / "scripts" / "yt-upload.py").read_text()
        self.assertIn("set_not_for_kids(tab)", src)
        self.assertNotIn('tab.click_text("No, it\'s not made for kids")', src)


if __name__ == "__main__":
    unittest.main()
