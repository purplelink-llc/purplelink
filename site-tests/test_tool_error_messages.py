"""Free-tool error messages say what actually happened (load-test pass, 2026-12-03).

1. A compile timeout names the real limits: 60 s for a .tex file and 120 s for a .zip project or a diff
   (backend/app.py run_compile and the /diff route), not a flat "over 60s".
2. Bib Builder shows the daily-limit message on a 429, like the other tools, instead of "Something went wrong.
   Please try again." (the 429 body carries no detail, and trying again does not help until tomorrow).
"""
import pathlib
import re
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
TOOLS_JS = (ROOT / "site" / "tools" / "tools.js").read_text(encoding="utf-8")
BIB_BUILDER = (ROOT / "site" / "tools" / "bib-builder" / "index.html").read_text(encoding="utf-8")
APP_PY = (ROOT / "backend" / "app.py").read_text(encoding="utf-8")
DAILY = "You've reached the daily limit. Please try again tomorrow."


class CompileTimeoutMessage(unittest.TestCase):
    def test_message_names_both_limits(self):
        self.assertNotIn("over 60s", TOOLS_JS)
        self.assertIn("60 seconds for a .tex file, 120 for a .zip project or a diff", TOOLS_JS)

    def test_limits_match_the_backend(self):
        self.assertIn("runner.run_compile(workdir, tex, engine, timeout=60", APP_PY)
        self.assertIn("runner.run_compile(workdir, None, engine, timeout=120)", APP_PY)
        self.assertRegex(APP_PY, r"workdir, effective_old, effective_new, engine, timeout=120")


class BibBuilderRateLimit(unittest.TestCase):
    def test_429_shows_the_daily_limit(self):
        self.assertRegex(BIB_BUILDER, r"err\.status === 429\) msg = \"" + re.escape(DAILY) + "\"")

    def test_status_is_attached_even_when_the_body_is_not_json(self):
        self.assertIn("p.status = resp.status; throw p;", BIB_BUILDER)
        self.assertIn("resp.json().catch(function () { return {}; })", BIB_BUILDER)

    def test_server_detail_is_still_escaped(self):
        self.assertIn("msg = escapeHtml(err.detail);", BIB_BUILDER)


@unittest.skipUnless(shutil.which("node"), "node not installed")
class ScriptsStillParse(unittest.TestCase):
    """An apostrophe inside a single-quoted message once broke tools.js for every tool page (caught before merge)."""

    def test_tools_js_parses(self):
        r = subprocess.run(["node", "--check", str(ROOT / "site" / "tools" / "tools.js")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_bib_builder_inline_script_parses(self):
        m = re.search(r"<script>([\s\S]*?)</script>\s*</main>", BIB_BUILDER)
        self.assertIsNotNone(m)
        r = subprocess.run(["node", "-e", "new Function(require('fs').readFileSync(0, 'utf8'))"],
                           input=m.group(1), capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


_RENDER = r"""
const fs = require("fs");
global.document = { createElement: () => { let t = ""; return { set textContent(v) { t = String(v); },
  get innerHTML() { return t.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"); } }; } };
eval(fs.readFileSync(process.argv[1], "utf8") + "\n;global.renderErrorText = renderErrorText;");
const el = {};
renderErrorText(el, 422, JSON.parse(process.argv[2]));
process.stdout.write(el.innerHTML);
"""


@unittest.skipUnless(shutil.which("node"), "node not installed")
class CompileErrorHints(unittest.TestCase):
    """Compile errors show the backend's hint and guide link, and an empty error list is not "try again" (2026-12-09)."""

    def render(self, payload):
        import json
        r = subprocess.run(["node", "-e", _RENDER, str(ROOT / "site" / "tools" / "tools.js"), json.dumps(payload)],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_hint_and_guide_link_are_shown(self):
        html = self.render({"error": "compile", "log": "", "errors": [{"file": "main.tex", "line": 12,
            "message": "Undefined control sequence.", "hint": "Check the spelling <b>",
            "learn_more": "https://purplelink.llc/latex-errors/undefined-control-sequence/?utm_source=tool-latex-to-pdf"}]})
        self.assertIn("Line 12: Undefined control sequence.", html)
        self.assertIn("What to change: Check the spelling &lt;b&gt;", html)
        self.assertIn('<a href="https://purplelink.llc/latex-errors/undefined-control-sequence/', html)

    def test_line_zero_and_foreign_links_are_left_out(self):
        html = self.render({"error": "compile", "errors": [{"file": "fontspec.sty", "line": 0,
            "message": "Fatal Package fontspec Error", "learn_more": "https://evil.example/"}]})
        self.assertNotIn("Line 0", html)
        self.assertNotIn("evil.example", html)
        self.assertIn("Compilation failed:\nFatal Package fontspec Error", html)

    def test_old_backend_shape_renders_as_before(self):
        # Until PR 1043 is deployed the backend sends errors without "hint" or "learn_more".
        html = self.render({"error": "compile", "log": "l.12 \\foo", "errors": [{"file": "main.tex", "line": 12,
            "message": "Undefined control sequence."}]})
        self.assertIn("Compilation failed:\nLine 12: Undefined control sequence.", html)
        self.assertNotIn("What to change", html)
        self.assertNotIn("More about this error", html)
        self.assertIn("compile-log", html)

    def test_backend_still_tags_compile_failures(self):
        # The UI keys on error == "compile"; the one route that returns compile errors must keep sending it.
        # Pin the key the UI reads, not the exact expression after it (PR 1043 wrapped res.errors in with_hints()).
        self.assertRegex(APP_PY, r'\{"error": "compile", "errors": [^\n]*res\.errors')

    def test_empty_error_list_points_at_the_log_not_a_retry(self):
        html = self.render({"error": "compile", "errors": [], "log": "! File ended while scanning use of \\textbf ."})
        self.assertNotIn("Please try again", html)
        self.assertIn("full log below", html)
        self.assertIn("compile-log", html)


if __name__ == "__main__":
    unittest.main()
