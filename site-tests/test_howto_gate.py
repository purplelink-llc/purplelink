"""The daily how-to videos publish without a human look, so scripts/howto_gate.py must fail on every kind of bad
storyboard. Each test breaks one thing in a copy of a real storyboard and checks the gate names it (offline mode)."""
import copy
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("gate", ROOT / "scripts" / "howto_gate.py")
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)
GOOD = json.loads((ROOT / "video" / "storyboards" / "howto" / "latexmk-command-not-found.json").read_text())


def errors(sb):
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "sb.json"
        p.write_text(json.dumps(sb))
        return gate.check(p, offline=True, rebuild=True)


class HowtoGate(unittest.TestCase):
    def test_the_real_storyboard_passes(self):
        self.assertEqual(errors(GOOD), [])

    def test_a_price_fails(self):
        sb = copy.deepcopy(GOOD); sb["scenes"][-1]["narration"] += " Only $19.99."
        self.assertTrue(any("price" in e for e in errors(sb)))

    def test_a_destructive_command_fails(self):
        sb = copy.deepcopy(GOOD); sb["scenes"][3]["lines"].append("$ sudo rm -rf /Library/TeX")
        self.assertTrue(any("destructive" in e or "not allowlisted" in e for e in errors(sb)))

    def test_sudo_outside_the_allowlist_fails(self):
        sb = copy.deepcopy(GOOD); sb["scenes"][3]["lines"].append("$ sudo pmset -a hibernatemode 0")
        self.assertTrue(any("not allowlisted" in e for e in errors(sb)))

    def test_output_that_was_never_recorded_fails(self):
        sb = copy.deepcopy(GOOD); sb["scenes"][4]["lines"][1] = "Latexmk, Version 99"
        self.assertTrue(any("not in any recorded verification run" in e for e in errors(sb)))

    def test_an_app_outside_the_rotation_fails(self):
        sb = copy.deepcopy(GOOD); sb["app"] = "rubblefront"
        self.assertTrue(any("not in the rotation" in e for e in errors(sb)))

    def test_hype_emoji_and_em_dash_fail(self):
        sb = copy.deepcopy(GOOD); sb["title"] = "The ultimate fix — instantly \U0001F525"
        e = " ".join(errors(sb))
        self.assertIn("hype word", e); self.assertIn("emoji", e); self.assertIn("em dash", e)

    def test_no_short_scene_fails(self):
        sb = copy.deepcopy(GOOD)
        for s in sb["scenes"]:
            s.pop("short", None)
        self.assertTrue(any("short" in e for e in errors(sb)))

    def test_one_thumbnail_template_fails(self):
        sb = copy.deepcopy(GOOD)
        sb["thumbs"] = {k: {"kind": "error", "msg": "x"} for k in "ABC"}
        self.assertTrue(any("two templates" in e for e in errors(sb)))

    def _new(self, a):
        sb = copy.deepcopy(GOOD); sb["id"] = "howto-not-in-ledger-test"
        sb["thumbs"] = {"A": a, "B": {"kind": "focus", "msg": "x"},
                        "C": {"kind": "product", "name": "ModernTex", "line": "x", "img": "x", "icon": "x"}}
        return errors(sb)

    GOODA = {"kind": "diff", "hook": "Install two tools", "before": "zsh: command not found: latexmk",
             "after": "Latexmk, John Collins, 9 March 2026. Version 4.88"}

    def test_a_new_video_with_old_style_thumbs_fails(self):
        sb = copy.deepcopy(GOOD); sb["id"] = "howto-not-in-ledger-test"
        self.assertTrue(any("must be kind 'diff'" in e for e in errors(sb)))

    def test_a_valid_diff_a_passes_the_thumb_checks(self):
        self.assertEqual([e for e in self._new(dict(self.GOODA)) if "thumbs" in e], [])

    def test_before_after_must_be_on_screen(self):
        a = dict(self.GOODA, after="Output written on main.pdf")
        self.assertTrue(any("verbatim" in e for e in self._new(a)))

    def test_a_face_without_a_file_fails(self):
        sb = copy.deepcopy(GOOD); sb["id"] = "howto-not-in-ledger-test"
        sb["thumbs"] = {"A": dict(self.GOODA), "B": {"kind": "focus", "msg": "x"}, "C": {"kind": "face", "hook": "x"}}
        self.assertTrue(any("face variant" in e for e in errors(sb)))

    def test_a_click_count_fails(self):
        a = dict(self.GOODA, hook="4 clicks")
        self.assertTrue(any("counts clicks" in e for e in self._new(a)))

    def test_a_wrong_command_count_fails(self):
        a = dict(self.GOODA, hook="5 commands")
        self.assertTrue(any("commands but" in e for e in self._new(a)))


if __name__ == "__main__":
    unittest.main()


LENSES = json.loads((ROOT / "video" / "storyboards" / "howto" / "lenses-ar-glasses-mac.json").read_text())


class StandaloneLaunchVideo(unittest.TestCase):
    def test_the_lenses_launch_storyboard_passes(self):
        self.assertEqual(errors(LENSES), [])

    def test_a_price_still_fails_in_a_standalone_video(self):
        sb = copy.deepcopy(LENSES); sb["scenes"][-1]["narration"] += " It costs $4.99."
        self.assertTrue(any("price" in e for e in errors(sb)))

    def test_a_standalone_video_still_needs_a_hook(self):
        sb = copy.deepcopy(LENSES); sb["scenes"] = [s for s in sb["scenes"] if s["type"] != "hook"]
        self.assertTrue(errors(sb))

    @unittest.skipUnless(Path("/bin/zsh").exists(), "the gate re-runs commands with /bin/zsh (the Mac that publishes)")
    def test_a_rerun_can_read_a_committed_fixture(self):
        # The ModernPaper series re-checks the file the app wrote, committed under video/howto/fixtures/.
        self.assertEqual(gate.rerun('printf %s "$HOWTO_REPO"'), str(ROOT))

    def test_modernpaper_is_a_rotation_app_outside_the_daily_cycle(self):
        rot = json.loads((ROOT / "video" / "howto" / "rotation.json").read_text())
        self.assertIn("modernpaper", [a["app"] for a in rot["apps"]])
        self.assertNotIn("modernpaper", rot["cycle"])   # its own series; the main job never picks it


class HowtoTitleLength(unittest.TestCase):
    """A long title is advice, never a failure, and a published one is left alone."""
    OLD = "PDF still too big after Reduce File Size in Preview on Mac (fit it under an upload limit)"
    NEW = "Compress a PDF on Mac when Preview's Reduce File Size isn't enough"

    def warnings(self, title, sid="howto-title-length-test"):
        sb = copy.deepcopy(GOOD); sb["title"] = title; sb["id"] = sid
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "sb.json"
            p.write_text(json.dumps(sb))
            return gate.title_warnings(p)

    def test_a_long_title_warns(self):
        w = self.warnings(self.OLD)
        self.assertEqual(len(w), 1); self.assertIn(str(len(self.OLD)), w[0])

    def test_a_short_title_is_quiet(self):
        self.assertLessEqual(len(self.NEW), 70)
        self.assertEqual(self.warnings(self.NEW), [])

    def test_a_long_title_does_not_fail_the_gate(self):
        sb = copy.deepcopy(GOOD); sb["title"] = self.OLD
        self.assertEqual(errors(sb), [])

    def test_a_published_title_is_left_alone(self):
        ledger = json.loads(gate.LEDGER.read_text())
        self.assertTrue(ledger, "needs at least one published slug")
        self.assertEqual(self.warnings(self.OLD, sid=ledger[0]["slug"]), [])
