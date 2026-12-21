"""Word to LaTeX: the page takes a .tex or a .zip (a document with images comes back with its media folder), 2026-12-09.

The backend change that sends the .zip ships separately; this page change must be live first, because the old page
accepted only text/plain and would show an error for a .zip.
"""
import json
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
TOOLS_JS = ROOT / "site" / "tools" / "tools.js"
PAGE = (ROOT / "site" / "tools" / "word-to-latex" / "index.html").read_text(encoding="utf-8")

_RUN = r"""
const fs = require("fs");
global.document = { createElement: () => { let t = ""; return { set textContent(v) { t = String(v); },
  get innerHTML() { return t.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"); } }; } };
global.URL.createObjectURL = () => "blob:x"; global.URL.revokeObjectURL = () => {};
const [ctype, mimeArg, useFn] = JSON.parse(process.argv[2]);
global.fetch = async () => ({ ok: true, headers: { get: () => ctype }, blob: async () => new Blob(["x"]), json: async () => ({}) });
eval(fs.readFileSync(process.argv[1], "utf8") + "\n;global.postForDownload = postForDownload;");
const status = { textContent: "", innerHTML: "" }, result = { innerHTML: "", dataset: {} };
const name = useFn ? (m) => "paper" + (m === "application/zip" ? ".zip" : ".tex") : "paper.tex";
postForDownload("/word-to-latex", null, status, result, name, mimeArg).then(() => process.stdout.write(result.innerHTML));
"""


@unittest.skipUnless(shutil.which("node"), "node not installed")
class WordToLatexDownload(unittest.TestCase):
    def run_case(self, ctype, mime, use_fn):
        r = subprocess.run(["node", "-e", _RUN, str(TOOLS_JS), json.dumps([ctype, mime, use_fn])],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_zip_is_offered_as_a_zip(self):
        html = self.run_case("application/zip", ["text/plain", "application/zip"], True)
        self.assertIn('download="paper.zip"', html)

    def test_tex_is_still_a_tex(self):
        html = self.run_case("text/plain; charset=utf-8", ["text/plain", "application/zip"], True)
        self.assertIn('download="paper.tex"', html)

    def test_single_type_callers_are_unchanged(self):
        self.assertIn('download="paper.tex"', self.run_case("text/plain; charset=utf-8", "text/plain", False))
        self.assertNotIn("download=", self.run_case("application/zip", "text/plain", False))

    def test_page_accepts_both(self):
        self.assertIn('["text/plain", "application/zip"]', PAGE)


if __name__ == "__main__":
    unittest.main()
