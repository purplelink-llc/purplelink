"""Reference Converter: the Word (Sources.xml) output (2026-12-11).

Namespace and element names come from Microsoft Learn (Open XML SDK, DocumentFormat.OpenXml.Bibliography).
The output must be well-formed XML in the bibliography namespace with one b:Source per input entry.
"""
import json
import pathlib
import re
import shutil
import subprocess
import unittest
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parents[1]
TOOL = ROOT / "site" / "tools" / "reference-converter"
JS = TOOL / "reference-converter.js"
NS = "http://schemas.openxmlformats.org/officeDocument/2006/bibliography"
B = "{%s}" % NS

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

BIB = r"""
@article{smith2020, author = {Smith, Anna and M{\"u}ller, J{\"u}rgen Paul}, title = {Phishing & <script> "quotes" at 100\% scale},
  journal = {Computers \& Security}, year = {2020}, volume = {10}, number = {2}, pages = {1--12}, doi = {10.1000/x?a=1&b=2}}
@article{smith2020b, author = {Smith, Anna}, title = {Second paper, same key}, journal = {J. Tests}, year = {2020}}
@book{k, author = {Zhang Wei and Ólafsson, Sigríður}, title = {Café 'Müller': 東京}, publisher = {O'Reilly & Sons}, year = {2019}}
@incollection{c1, author = {Doe, Jane}, editor = {Roe, Richard}, title = {A chapter}, booktitle = {The Book}, publisher = {Press}, year = {2018}}
@inproceedings{c2, author = {UNESCO}, title = {Report}, booktitle = {Proc. of X}, year = {2017}, url = {https://x.org/?a=1&b=2}}
@misc{m1, title = {Untitled}, year = {2016}}
"""


@unittest.skipUnless(shutil.which("node"), "node not installed")
class WordSourcesXml(unittest.TestCase):
    def convert(self, text, src, dst):
        r = subprocess.run(["node", "-e", _RUN, str(JS), json.dumps([text, src, dst])], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_option_exists_in_page(self):
        html = (TOOL / "index.html").read_text(encoding="utf-8")
        self.assertIn('<option value="wordxml">Word (Sources.xml)</option>', html)
        self.assertIn('id="rc-download"', html)
        # output only: no Word XML input option
        self.assertNotRegex(html, r'id="rc-from"[\s\S]{0,400}value="wordxml"')

    def test_output_parses_with_namespace_and_one_source_per_entry(self):
        out = self.convert(BIB, "bibtex", "wordxml")
        self.assertFalse(out.startswith("ERR"), out)
        root = ET.fromstring(out.encode("utf-8"))
        self.assertEqual(root.tag, B + "Sources")
        sources = root.findall(B + "Source")
        self.assertEqual(len(sources), 6)
        tags = [s.find(B + "Tag").text for s in sources]
        self.assertEqual(len(set(tags)), 6, tags)
        types = [s.find(B + "SourceType").text for s in sources]
        self.assertEqual(types, ["JournalArticle", "JournalArticle", "Book", "BookSection",
                                 "ConferenceProceedings", "Misc"])

    def test_special_characters_are_escaped_and_survive_parsing(self):
        out = self.convert(BIB, "bibtex", "wordxml")
        root = ET.fromstring(out.encode("utf-8"))
        s = root.findall(B + "Source")
        self.assertEqual(s[0].find(B + "Title").text, 'Phishing & <script> "quotes" at 100% scale')
        self.assertEqual(s[0].find(B + "JournalName").text, "Computers & Security")
        self.assertEqual(s[0].find(B + "URL").text, "https://doi.org/10.1000/x?a=1&b=2")
        self.assertEqual(s[0].find(B + "Pages").text, "1--12".replace("--", "-"))
        persons = s[0].findall(f"{B}Author/{B}Author/{B}NameList/{B}Person")
        self.assertEqual(persons[1].find(B + "Last").text, "Müller")
        self.assertEqual(persons[1].find(B + "First").text, "Jürgen")
        self.assertEqual(persons[1].find(B + "Middle").text, "Paul")
        self.assertEqual(s[2].find(B + "Title").text, "Café 'Müller': 東京")
        self.assertEqual(s[2].find(B + "Publisher").text, "O'Reilly & Sons")
        self.assertNotIn("<script>", out)

    def test_editor_and_corporate_author(self):
        root = ET.fromstring(self.convert(BIB, "bibtex", "wordxml").encode("utf-8"))
        s = root.findall(B + "Source")
        self.assertEqual(s[3].find(f"{B}Author/{B}Editor/{B}NameList/{B}Person/{B}Last").text, "Roe")
        self.assertEqual(s[4].find(f"{B}Author/{B}Author/{B}Corporate").text, "UNESCO")

    def test_braced_corporate_author_is_not_flipped_into_a_person(self):
        # 2026-12-11: {World Health Organization} became "Organization, World Health" in every output.
        bib = ("@report{who, author = {{World Health Organization}}, title = {Global report}, year = {2020}}\n"
               "@book{jj, author = {{Johnson and Johnson} and Smith, Ann}, title = {Joint}, year = {2021}}\n")
        root = ET.fromstring(self.convert(bib, "bibtex", "wordxml").encode("utf-8"))
        s = root.findall(B + "Source")
        self.assertEqual(s[0].find(f"{B}Author/{B}Author/{B}Corporate").text, "World Health Organization")
        self.assertIsNone(s[0].find(f"{B}Author/{B}Author/{B}NameList"))
        lasts = [p.find(B + "Last").text for p in s[1].findall(f"{B}Author/{B}Author/{B}NameList/{B}Person")]
        self.assertEqual(lasts, ["Johnson and Johnson", "Smith"])  # order kept
        two = "@book{o, author = {{Org One} and {Org Two}}, title = {T}, year = {2022}}"
        root2 = ET.fromstring(self.convert(two, "bibtex", "wordxml").encode("utf-8"))
        names = [p.find(B + "Last").text for p in root2.findall(f"{B}Source/{B}Author/{B}Author/{B}NameList/{B}Person")]
        self.assertEqual(names, ["Org One", "Org Two"])  # no organisation dropped
        # the same name survives a BibTeX -> BibTeX and BibTeX -> RIS conversion unflipped
        self.assertIn("author = {{World Health Organization}}", self.convert(bib, "bibtex", "bibtex"))
        self.assertIn("AU  - World Health Organization", self.convert(bib, "bibtex", "ris"))

    def test_ris_input_and_tags_unique_for_repeated_keys(self):
        ris = ("TY  - JOUR\nAU  - Doe, Jane\nTI  - One\nPY  - 2024\nER  - \n"
               "TY  - JOUR\nAU  - Doe, John\nTI  - Two\nPY  - 2024\nER  - \n")
        root = ET.fromstring(self.convert(ris, "ris", "wordxml").encode("utf-8"))
        tags = [s.find(B + "Tag").text for s in root.findall(B + "Source")]
        self.assertEqual(len(tags), 2)
        self.assertEqual(len(set(tags)), 2)
        for t in tags:
            self.assertRegex(t, r"^[A-Za-z0-9]+$")


if __name__ == "__main__":
    unittest.main()
