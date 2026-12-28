"""Highlights check on the Abstract Checker: the 85-character count (spaces included) and the 3 to 5 / 3 to 4 range."""
import json
import re
import shutil
import subprocess
import unittest

from common import ROOT, read_site

JS = ROOT / "site" / "tools" / "abstract-checker" / "highlights.js"
PAGE = "tools/abstract-checker/index.html"

DRIVER = """
// The repo's package.json says "type": "module", so load the browser script with a stand-in module object.
const mod = { exports: {} };
new Function("module", require("fs").readFileSync(process.argv[1], "utf8"))(mod);
const h = mod.exports;
const input = JSON.parse(process.argv[2]);
console.log(JSON.stringify(input.map(([text, mode]) => h.analyse(text, mode))));
"""


def run(cases):
    r = subprocess.run(["node", "-e", DRIVER, str(JS), json.dumps(cases)], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@unittest.skipUnless(shutil.which("node"), "node not installed")
class HighlightCount(unittest.TestCase):
    def one(self, text, mode="elsevier"):
        return run([[text, mode]])[0]

    def test_exactly_85_is_within_limit(self):
        a = self.one("a" * 85)
        self.assertEqual(a["items"][0]["chars"], 85)
        self.assertEqual(a["items"][0]["over"], 0)
        self.assertTrue(a["allWithin"])

    def test_86_is_one_over(self):
        a = self.one("a" * 86)
        self.assertEqual(a["items"][0]["chars"], 86)
        self.assertEqual(a["items"][0]["over"], 1)
        self.assertFalse(a["allWithin"])

    def test_spaces_count(self):
        # 42 letters, one space, 42 letters = 85 with the space, 84 without
        self.assertEqual(self.one("a" * 42 + " " + "b" * 42)["items"][0]["chars"], 85)

    def test_multibyte_counts_characters(self):
        # 85 accented letters are 170 bytes in UTF-8 but 85 characters; a decomposed e plus accent is one
        self.assertEqual(self.one("é" * 85)["items"][0]["over"], 0)
        self.assertEqual(self.one("é" * 85)["items"][0]["chars"], 85)
        self.assertEqual(self.one("é" * 86)["items"][0]["over"], 1)
        self.assertEqual(self.one("\U0001F9EA" * 85)["items"][0]["chars"], 85)

    def test_latex_is_stripped(self):
        a = self.one(r"Effects persist \cite{lee2020} for $n$ firms % draft")
        self.assertEqual(a["items"][0]["chars"], len("Effects persist for n firms"))

    def test_blank_lines_are_ignored(self):
        self.assertEqual(self.one("one\n\n  \ntwo\r\nthree")["count"], 3)

    def test_count_ranges(self):
        three, four, five, six = ("\n".join(["x"] * n) for n in (3, 4, 5, 6))
        res = run([[three, "elsevier"], [five, "elsevier"], [six, "elsevier"], [four, "cell"], [five, "cell"], ["x\ny", "elsevier"]])
        self.assertEqual([r["countOk"] for r in res], [True, True, False, True, False, False])

    def test_soft_notes(self):
        a = self.one("- Drivers at relapse use NASA data")
        self.assertEqual(len(a["items"][0]["notes"]), 2)
        self.assertEqual(self.one("Plain highlight about relapse drivers")["items"][0]["notes"], [])


class HighlightsPage(unittest.TestCase):
    def test_faq_in_page_and_json_ld(self):
        html = read_site(PAGE)
        q = "How long can an Elsevier highlight be?"
        self.assertIn("<summary>" + q + "</summary>", html)
        ld = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S).group(1))
        faq = next(n for n in ld["@graph"] if n["@type"] == "FAQPage")
        self.assertIn(q, [e["name"] for e in faq["mainEntity"]])

    def test_script_loaded_and_numbers_stated(self):
        html = read_site(PAGE)
        self.assertIn("/tools/abstract-checker/highlights.js", html)
        self.assertIn("85 characters", html)
        self.assertNotIn(' style="', html)


if __name__ == "__main__":
    unittest.main()
