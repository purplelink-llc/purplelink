"""Reference Converter: editors stay editors, BibTeX keys stay unique, LaTeX reads as text in RIS and EndNote (2026-12-09).

Found in the free-tool audit: a book chapter's editors replaced its author; RIS A2 (editor) lines were added as authors;
two papers by the same first author and year both got the key chen2020; and {\\"u} or {BERT} reached RIS and EndNote
with the braces and backslashes in them.
"""
import json
import pathlib
import shutil
import subprocess
import unittest

from test_reference_converter_escape import _RUN, JS


@unittest.skipUnless(shutil.which("node"), "node not installed")
class EditorsKeysAccents(unittest.TestCase):
    def convert(self, text, src, dst):
        r = subprocess.run(["node", "-e", _RUN, str(JS), json.dumps([text, src, dst])], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    CHAPTER = ("@incollection{smith2019chapter,\n  author = {Smith, Jane},\n  title = {Phishing in the Wild},\n"
               "  booktitle = {Handbook of Security},\n  editor = {Doe, John and Roe, Rita},\n  year = {2019},\n"
               "  pages = {10--20}\n}")

    def test_chapter_keeps_its_author_and_writes_editors_as_editors(self):
        ris = self.convert(self.CHAPTER, "bibtex", "ris")
        self.assertIn("AU  - Smith, Jane", ris)
        self.assertIn("A2  - Doe, John\nA2  - Roe, Rita", ris)
        self.assertNotIn("AU  - Doe", ris)
        enw = self.convert(self.CHAPTER, "bibtex", "endnote")
        self.assertIn("%A Smith, Jane", enw)
        self.assertIn("%E Doe, John", enw)
        bib = self.convert(self.CHAPTER, "bibtex", "bibtex")
        self.assertIn("author = {Smith, Jane},", bib)
        self.assertIn("editor = {Doe, John and Roe, Rita},", bib)

    def test_ris_a2_is_an_editor_not_an_author(self):
        ris = "TY  - CHAP\nAU  - Smith, Jane\nA2  - Doe, John\nTI  - Phishing\nT2  - Handbook\nPY  - 2019\nER  - \n"
        bib = self.convert(ris, "ris", "bibtex")
        self.assertIn("author = {Smith, Jane},", bib)
        self.assertIn("editor = {Doe, John},", bib)

    def test_bibtex_keys_are_kept_and_made_up_keys_are_unique(self):
        two = ("@article{chen2020a, author={Chen, Hsinchun}, title={First}, journal={MISQ}, year={2020}}\n"
               "@article{chen2020b, author={Chen, Hsinchun}, title={Second}, journal={ISR}, year={2020}}")
        bib = self.convert(two, "bibtex", "bibtex")
        self.assertIn("@article{chen2020a,", bib)
        self.assertIn("@article{chen2020b,", bib)
        ris = ("TY  - JOUR\nAU  - Chen, Hsinchun\nTI  - First\nPY  - 2020\nER  - \n"
               "TY  - JOUR\nAU  - Chen, Hsinchun\nTI  - Second\nPY  - 2020\nER  - \n"
               "TY  - JOUR\nAU  - Chen, Hsinchun\nTI  - Third\nPY  - 2020\nER  - \n")
        keys = [line.split("{")[1].rstrip(",") for line in self.convert(ris, "ris", "bibtex").splitlines() if line.startswith("@")]
        self.assertEqual(keys, ["chen2020", "chen2020a", "chen2020b"])

    def test_latex_accents_and_braces_read_as_text_in_ris_and_endnote(self):
        bib = (r'@article{m, author={M{\"u}ller, J{\"o}rg and Garc{\'\i}a, Ana and \v{S}koda, Ji\v{r}{\'\i} and '
               r'{\O}stergaard, S{\o}ren}, title={{BERT} for \emph{IS} Research--A Review}, '
               r'journal={Decision Support Systems}, year={2021}}')
        ris = self.convert(bib, "bibtex", "ris")
        self.assertIn("AU  - Müller, Jörg", ris)
        self.assertIn("AU  - García, Ana", ris)
        self.assertIn("AU  - Škoda, Jiří", ris)
        self.assertIn("AU  - Østergaard, Søren", ris)
        self.assertIn("TI  - BERT for IS Research–A Review", ris)
        self.assertNotIn("{", ris)
        self.assertIn("%A Müller, Jörg", self.convert(bib, "bibtex", "endnote"))
        # BibTeX to BibTeX keeps the LaTeX exactly as written.
        self.assertIn(r'author = {M{\"u}ller, J{\"o}rg', self.convert(bib, "bibtex", "bibtex"))

    def test_plain_text_input_is_left_alone(self):
        ris = "TY  - JOUR\nAU  - O'Brien, Pat\nTI  - Pre-training {sic} -- notes\nPY  - 2020\nER  - \n"
        out = self.convert(ris, "ris", "endnote")
        self.assertIn("%T Pre-training {sic} -- notes", out)
        self.assertIn("%A O'Brien, Pat", out)


if __name__ == "__main__":
    unittest.main()
