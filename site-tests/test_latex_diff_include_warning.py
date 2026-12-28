"""LaTeX Diff warns before uploading a single .tex that pulls in other files (2026-12-09).

The backend answers such an upload with "File not found: sections/intro.tex", after the run. Most LaTeX Diff runs in
the 28 days to 2026-12-09 ended in an error; a lone main.tex from a multi-file project is a likely cause, so the
page now names the missing files as soon as one is chosen.
"""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent / "site"
TOOLS = SITE / "tools" / "tools.js"
PAGE = SITE / "tools" / "latex-diff" / "index.html"

DRIVER = r"""
const src = require("fs").readFileSync(process.argv[1], "utf8");
const f = new Function(src.slice(src.indexOf("function texIncludes")) + "; return texIncludes;")();
console.log(JSON.stringify(JSON.parse(process.argv[2]).map(f)));
"""


@unittest.skipUnless(shutil.which("node"), "node not installed")
class TexIncludes(unittest.TestCase):
    def run_cases(self, texts):
        p = subprocess.run(["node", "-e", DRIVER, str(TOOLS), json.dumps(texts)], capture_output=True, text=True,
                           timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)

    def test_includes_found(self):
        got = self.run_cases([
            "\\input{sections/intro}\n\\include{results}\n\\subimport{ch/}{two}\n\\input{fig.tikz}",
            "% \\input{commented}\n50\\% done \\input{a}",
            "\\input{glyphtounicode}\n\\includegraphics{fig.png}\n\\includeonly{a}\n\\inputminted{python}{x.py}",
            "\\input{sections/intro}\n\\input{sections/intro.tex}",
        ])
        self.assertEqual(got, [
            ["sections/intro.tex", "results.tex", "ch/two.tex", "fig.tikz"],
            ["a.tex"],
            [],
            ["sections/intro.tex"],
        ])


class PageWiring(unittest.TestCase):
    def test_both_dropzones_check_includes(self):
        html = PAGE.read_text(encoding="utf-8")
        self.assertIn('checkIncludes(f, "old")', html)
        self.assertIn('checkIncludes(f, "new")', html)
        self.assertIn("zip each version", html)
        self.assertLess(html.index("/tools/tools.js"), html.index("checkIncludes(f"))


if __name__ == "__main__":
    unittest.main()
