"""Every extraction error code the backend can emit has its own message on the Paper Review status page."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATUS_JS = ROOT / "site" / "tools" / "paper-review" / "status.js"
PAPERCHECK = ROOT / "backend" / "latextools" / "papercheck.py"


def backend_reasons():
    src = PAPERCHECK.read_text()
    body = src[src.index("def extraction_error_code"):]
    body = body[: body.index("\ndef ")]
    reasons = set(re.findall(r'"extraction_failed:([a-z_]+)"', body))
    reasons |= {f"not_pdf_{k}" for k in re.findall(r'"extraction_failed:not_pdf_\{kind\}"', body) and
                re.findall(r'\(b"[^"]+", "([a-z]+)"\)', src[src.index("_NOT_PDF_MAGIC"):src.index("def extraction_error_code")])}
    return reasons


class ExtractionMessages(unittest.TestCase):
    def test_backend_reasons_are_found(self):
        self.assertTrue({"scanned", "password", "damaged", "not_pdf_web", "not_pdf_other", "not_pdf_zip"} <= backend_reasons())

    def test_every_reason_has_a_message(self):
        js = STATUS_JS.read_text()
        block = js[js.index("var EXTRACTION_MESSAGES"):]
        block = block[: block.index("};")]
        for reason in backend_reasons():
            self.assertRegex(block, rf"\b{reason}:", reason)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_status_page_shows_each_message(self):
        js = STATUS_JS.read_text()
        start = js.index("var ERROR_MESSAGES")
        fn_end = js.index("function showError")
        prog = js[start:fn_end] + (
            "\nvar out = {};\n"
            + "".join(f'out["{r}"] = friendlyError("extraction_failed:{r}");\n' for r in sorted(backend_reasons() | {"zzz"})
                     )
            + 'out["old"] = friendlyError("extraction_failed: PdfminerException");\n'
            + "console.log(JSON.stringify(out));"
        )
        res = subprocess.run(["node", "-e", prog], capture_output=True, text=True, timeout=30)
        self.assertEqual(res.returncode, 0, res.stderr)
        out = json.loads(res.stdout)
        generic = out["old"]
        self.assertIn("couldn't extract text", generic)
        self.assertEqual(out["zzz"], generic)                      # unknown reason: generic message
        for r in backend_reasons():
            self.assertNotEqual(out[r], generic, r)
        self.assertIn("password", out["password"].lower())
        self.assertIn("scan", out["scanned"].lower())
        self.assertIn("incomplete or damaged", out["damaged"])
        self.assertIn(".docx", out["not_pdf_zip"])


if __name__ == "__main__":
    unittest.main()
