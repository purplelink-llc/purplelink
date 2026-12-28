"""The keyboard sound comparison page, its CSV and scripts/keyboard_sound_compare.py stay in step."""
import subprocess, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "site/guides/mac-keyboard-sound-apps-compared/index.html"


class KeyboardSoundCompare(unittest.TestCase):
    def test_table_and_csv_match_the_data(self):
        r = subprocess.run([sys.executable, str(ROOT / "scripts/keyboard_sound_compare.py"), "--check"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_no_ad_tag_and_no_inline_style(self):
        t = PAGE.read_text()
        self.assertNotIn("adsbygoogle", t)
        self.assertNotIn("style=", t)

    def test_discloses_ownership_and_method(self):
        t = PAGE.read_text()
        self.assertIn("we make", t.lower().replace("makes keyfeel", "we make"))
        self.assertIn("did not install", t)


if __name__ == "__main__":
    unittest.main()
