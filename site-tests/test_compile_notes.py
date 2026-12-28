"""LaTeX to PDF and LaTeX Diff show the compiler's notes above the PDF (2026-12-09).

The backend sends X-Compile-Notes (a JSON list of strings) when it had to repair a document: a Windows or macOS
font replaced with an installed font of the same letter widths, or missing figures drawn as boxes. A response
without the header (today's backend, or a document that needed no repair) shows the PDF as before.
"""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent / "site" / "tools" / "tools.js"

DRIVER = r"""
const src = require("fs").readFileSync(process.argv[1], "utf8");
global.URL = { createObjectURL: () => "blob:x", revokeObjectURL: () => {} };
global.document = { createElement: () => { const d = { set textContent(v) { d.innerHTML = String(v)
  .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); } }; return d; } };
const api = new Function(src + "; return { compileNotes, showPdf };")();
const out = {};
out.parse = JSON.parse(process.argv[2]).map(api.compileNotes);
const el = { dataset: {}, innerHTML: "" };
api.showPdf(el, {}, "compiled.pdf", api.compileNotes(JSON.stringify(["Times <b>x</b> is not installed."])));
out.withNote = el.innerHTML;
api.showPdf(el, {}, "compiled.pdf", api.compileNotes(null));
out.without = el.innerHTML;
api.showPdf(el, {}, "compiled.pdf");
out.noArg = el.innerHTML;
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "node not installed")
class CompileNotes(unittest.TestCase):
    def setUp(self):
        cases = [None, "", "not json", '{"a": 1}', '["A note.", 3, "  ", "B note."]', json.dumps(["n"] * 20)]
        p = subprocess.run(["node", "-e", DRIVER, str(TOOLS), json.dumps(cases)], capture_output=True, text=True,
                           timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.out = json.loads(p.stdout)

    def test_header_parsing(self):
        self.assertEqual(self.out["parse"][:5], [[], [], [], [], ["A note.", "B note."]])
        self.assertEqual(len(self.out["parse"][5]), 10)

    def test_note_shown_escaped_above_the_download(self):
        html = self.out["withNote"]
        self.assertIn('class="tool-note" role="status"', html)
        self.assertIn("Times &lt;b&gt;x&lt;/b&gt; is not installed.", html)
        self.assertLess(html.index("tool-note"), html.index("Download compiled.pdf"))

    def test_no_header_keeps_the_old_result(self):
        self.assertNotIn("tool-note", self.out["without"])
        self.assertEqual(self.out["without"], self.out["noArg"])
        self.assertTrue(self.out["without"].startswith('<a class="btn btn-primary" href="blob:x"'))


if __name__ == "__main__":
    unittest.main()
