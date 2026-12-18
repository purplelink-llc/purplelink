"""BibTeX Builder CSV loader: parses quoted fields, a BOM, header variants, and stays in the browser."""
import json
import shutil
import subprocess
import unittest
from html.parser import HTMLParser
from pathlib import Path
from common import ROOT, read_site

JS = ROOT / "site/tools/bib-builder/csv-doi.js"
FIX = Path(__file__).resolve().parent / "fixtures" / "bib_builder_csv.csv"


class _MainStyles(HTMLParser):
    """Collects tags inside <main> that carry a style attribute (an HTML parser, not a regex)."""

    def __init__(self):
        super().__init__()
        self.depth = 0
        self.found = []

    def handle_starttag(self, tag, attrs):
        if tag == "main":
            self.depth += 1
        if self.depth and any(k == "style" for k, _ in attrs):
            self.found.append(tag)

    def handle_endtag(self, tag):
        if tag == "main" and self.depth:
            self.depth -= 1


def _inline_styles_in_main(html):
    p = _MainStyles()
    p.feed(html)
    return p.found


def run_node(expr):
    code = (f"const vm=require('vm'),fs=require('fs');const w={{}};vm.runInNewContext(fs.readFileSync({json.dumps(str(JS))},'utf8'),{{window:w}});"
            f"const B=w.BibCsv;const t=fs.readFileSync({json.dumps(str(FIX))},'utf8');console.log(JSON.stringify({expr}))")
    return json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)


@unittest.skipUnless(shutil.which("node"), "node not installed")
class BibBuilderCsv(unittest.TestCase):
    def test_fixture_extract(self):
        r = run_node("B.extract(t)")
        self.assertEqual(r["doiCol"], 3)
        self.assertEqual(r["dois"], ["10.1007/s00000-020-0001-1", "10.1145/3544548.3581542"])
        self.assertEqual(r["missing"], ["No DOI here"])
        self.assertEqual(r["rows"], 4)

    def test_header_variants(self):
        r = run_node("['DOI','doi','Digital Object Identifier','Item DOI','Title'].map(h=>B.findDoiColumn(['x',h]))")
        self.assertEqual(r, [1, 1, 1, 1, -1])

    def test_semicolon_and_no_column(self):
        r = run_node("[B.extract('Title;DOI\\nA;10.1000/x1\\n').dois, B.extract('Title,Year\\nA,2020\\n').doiCol]")
        self.assertEqual(r, [["10.1000/x1"], -1])

    def test_page_wiring(self):
        t = read_site("tools/bib-builder/index.html")
        # CI stamps ?v=<hash> on assets before the tests run, so allow an optional stamp.
        self.assertRegex(t, r'src="/tools/bib-builder/csv-doi\.js(\?v=[^"]*)?"')
        self.assertEqual(_inline_styles_in_main(t), [])
        self.assertIn("Can I turn a CSV export into BibTeX?", t)
        for name in ("Scopus", "IEEE", "Springer"):
            self.assertNotIn(name, t, "database named without a checked real export")


if __name__ == "__main__":
    unittest.main()
