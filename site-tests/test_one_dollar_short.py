"""One Dollar live-counter Short: the script uses only numbers from the stats endpoint and never implies strangers gave
while live.contributors is 1 (the owner's own test gift). No network, no render."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

VIDEO = Path(__file__).resolve().parents[1] / "video"
STATS = {"mode": "live", "visitors": 2, "live": {"contributors": 1, "grossCents": 100, "feesCents": 33, "netCents": 67, "refunds": 0}}


def run(expr):
    js = f"import * as m from {json.dumps(str(VIDEO / 'src/onedollar/script.js'))}; console.log(JSON.stringify({expr}));"
    return json.loads(subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True, check=True).stdout)


def script(stats, date="2026-12-16"):
    return run(f"(() => {{ const s = m.pickStats({json.dumps(stats)}); const d = m.dayNumber({json.dumps(date)}); const sc = m.buildScenes(s, d); return {{ text: sc.map(x => x.narration).join(' '), bad: m.checkScenes(sc, s, d) }}; }})()")


@unittest.skipUnless(shutil.which("node"), "node not installed")
class OneDollarShort(unittest.TestCase):
    def test_day_one_text(self):
        r = script(STATS)
        self.assertEqual(r["bad"], [])
        self.assertTrue(r["text"].startswith("Day 1 of the One Dollar Experiment. 2 people have visited. 1 gift so far. Payment fees took 33 cents, and 67 cents was kept."))
        self.assertNotIn("Stripe", r["text"])

    def test_day_numbers(self):
        self.assertEqual(run('m.dayNumber("2026-12-17")'), 2)
        self.assertEqual(run('m.dayNumber("2027-01-15")'), 31)

    def test_before_day_one_fails(self):
        with self.assertRaises(subprocess.CalledProcessError):
            run('m.dayNumber("2026-12-15")')

    def test_one_contributor_never_implies_strangers(self):
        r = script(STATS)
        self.assertNotRegex(r["text"], r"people (have )?(gave|given)")

    def test_many_gifts_and_refund(self):
        r = script({"mode": "live", "visitors": 1, "live": {"contributors": 3, "grossCents": 350, "feesCents": 99, "netCents": 251, "refunds": 1}}, "2026-12-20")
        self.assertEqual(r["bad"], [])
        self.assertIn("Day 5 ", r["text"])
        self.assertIn("1 person has visited", r["text"])
        self.assertIn("3 gifts so far, 3 dollars and 50 cents in all", r["text"])
        self.assertIn("1 gift was refunded", r["text"])

    def test_missing_field_refuses(self):
        bad = json.loads(json.dumps(STATS)); del bad["live"]["feesCents"]
        with self.assertRaises(subprocess.CalledProcessError):
            script(bad)

    def test_capture_is_read_only(self):
        code = (VIDEO / "capture-one-dollar.py").read_text().split('"""')[2]  # after the docstring
        for banned in (".click(", ".fill(", ".type(", "intent"):
            self.assertNotIn(banned, code)


if __name__ == "__main__":
    unittest.main()
