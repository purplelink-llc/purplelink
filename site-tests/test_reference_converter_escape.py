"""Reference Converter: BibTeX output escapes LaTeX specials, and BibTeX input is read as plain text (2026-12-09).

RIS and EndNote exports from Scopus and Web of Science carry "Computers & Security" and abstracts with %. Written raw
into a .bib, a bare & stops LaTeX ("Misplaced alignment tab character") and a % comments out the rest of the line.
"""
import json
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
JS = ROOT / "site" / "tools" / "reference-converter" / "reference-converter.js"

_RUN = r"""
const fs = require("fs");
function el() { return { value: "", textContent: "", hidden: true, classList: { add(){}, remove(){} }, _h: {},
  addEventListener(t, f) { this._h[t] = f; }, querySelector() { return null; }, setAttribute(){}, getAttribute(){ return null; } }; }
const els = {};
global.document = { getElementById: (id) => (els[id] = els[id] || el()), querySelector: () => null };
global.window = { location: { search: "" } };
global.navigator = {};
eval(fs.readFileSync(process.argv[1], "utf8"));
const [text, from, to] = JSON.parse(process.argv[2]);
els["rc-input"].value = text; els["rc-from"].value = from; els["rc-to"].value = to;
els["rc-run"]._h.click();
process.stdout.write(els["rc-out"].textContent || ("ERR " + els["rc-status"].textContent));
"""


@unittest.skipUnless(shutil.which("node"), "node not installed")
class BibtexEscaping(unittest.TestCase):
    def convert(self, text, src, dst):
        r = subprocess.run(["node", "-e", _RUN, str(JS), json.dumps([text, src, dst])], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_ris_to_bibtex_escapes_specials_but_not_doi_or_url(self):
        ris = ("TY  - JOUR\nAU  - Doe, Jane\nTI  - Phishing at 100% scale: $5 million & counting #1\n"
               "JO  - Computers & Security\nPY  - 2024\nDO  - 10.1016/j.cose_2024.1\nUR  - https://x.org/a_b%20c\nER  - \n")
        out = self.convert(ris, "ris", "bibtex")
        self.assertIn(r"title = {Phishing at 100\% scale: \$5 million \& counting \#1},", out)
        self.assertIn(r"journal = {Computers \& Security},", out)
        self.assertIn("doi = {10.1016/j.cose_2024.1},", out)
        self.assertIn("url = {https://x.org/a_b%20c}", out)

    def test_bibtex_to_ris_reads_escapes_as_plain_text(self):
        out = self.convert(r"@article{k, title={Q\&A with \% done}, journal={Computers \& Security}, year={2024}}",
                           "bibtex", "ris")
        self.assertIn("TI  - Q&A with % done", out)
        self.assertIn("JO  - Computers & Security", out)

    def test_bibtex_round_trip_keeps_math_and_does_not_double_escape(self):
        out = self.convert(r"@article{k, title={Math $\alpha$ and Q\&A}, journal={Computers \& Security}, year={2024}}",
                           "bibtex", "bibtex")
        self.assertIn(r"title = {Math $\alpha$ and Q\&A},", out)
        self.assertIn(r"journal = {Computers \& Security}", out)
        self.assertNotIn(r"\\&", out)


if __name__ == "__main__":
    unittest.main()
