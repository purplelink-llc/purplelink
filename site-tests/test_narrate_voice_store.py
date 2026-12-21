"""narrate.py voice store and eleven_only (AITA host, 2026-12-06). No network: synth_eleven is faked.
- a line any storyboard voiced is copied from the store, not bought again;
- the store key names the model that really speaks (eleven_v4 for Charlotte), so v2 audio is never reused for v4;
- eleven_only stops instead of falling back to another voice."""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


def load():
    spec = importlib.util.spec_from_file_location("narrate_store_under_test", ROOT / "video" / "narrate.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class VoiceStore(unittest.TestCase):
    def setUp(self):
        self.nar = load()
        self.tmp = tempfile.TemporaryDirectory()
        here = Path(self.tmp.name)
        self.nar.HERE, self.nar.STORE = here, here / ".cache" / "voice-store"
        self.calls = []

        def fake_eleven(text, voice, rate, mp3, key):
            self.calls.append((text, self.nar.eleven_model(voice)))
            mp3.write_bytes(b"ID3" + text.encode())
            return [{"word": w, "start": k * 0.3, "end": k * 0.3 + 0.25} for k, w in enumerate(text.split())]

        self.patches = [mock.patch.object(self.nar, "synth_eleven", side_effect=fake_eleven),
                        mock.patch.object(self.nar, "eleven_key", return_value="k"),
                        mock.patch.object(self.nar, "probe_duration", return_value=1.0)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def run_sb(self, sid, lines, voice="ines-charlotte", **extra):
        sb = Path(self.tmp.name) / f"{sid}.json"
        sb.write_text(json.dumps({"id": sid, "voice": voice, "rate": "0%", "scenes": [{"narration": t} for t in lines], **extra}))
        with mock.patch.object(sys, "argv", ["narrate.py", str(sb)]):
            self.nar.main()
        return json.loads((self.nar.HERE / ".cache" / sid / "timing.json").read_text())

    def test_a_line_voiced_before_comes_from_the_store(self):
        self.run_sb("a", ["Am I the jerk? Yelled at my nephew", "So, am I the jerk? Tell me in the comments."])
        self.run_sb("b", ["A new story title", "So, am I the jerk? Tell me in the comments."])
        self.assertEqual([t for t, _ in self.calls].count("So, am I the jerk? Tell me in the comments."), 1)
        self.assertEqual(len(self.calls), 3)

    def test_charlotte_speaks_v4_and_the_key_follows_the_model(self):
        self.run_sb("a", ["One line"])
        self.assertEqual(self.calls[-1][1], "eleven_v4")
        with mock.patch.object(self.nar, "ELEVEN_FEMALE_MODEL", "eleven_multilingual_v2"):
            self.run_sb("b", ["One line"])
        self.assertEqual(len(self.calls), 2, "audio made with another model must not be reused")

    def test_eleven_only_stops_instead_of_switching_voice(self):
        with mock.patch.object(self.nar, "synth_eleven", side_effect=RuntimeError("quota")), \
                mock.patch.object(self.nar, "synth", side_effect=AssertionError("edge-tts used")):
            with self.assertRaises(SystemExit):
                self.run_sb("c", ["Some line"], eleven_only=True)

    def test_eleven_only_without_a_key_stops(self):
        with mock.patch.object(self.nar, "eleven_key", return_value=None):
            with self.assertRaises(SystemExit):
                self.run_sb("d", ["Some line"], eleven_only=True)


if __name__ == "__main__":
    unittest.main()
