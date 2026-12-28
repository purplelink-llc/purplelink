"""Browser-only tools: the messages a visitor sees when a file cannot be used (2026-12-11 baseline with a headless
browser against png-to-ico, tiff-to-jpg and metadata-cleaner). Runs the tools' own core scripts under node."""
import json
import shutil
import subprocess
import unittest

from common import SITE

CONVERT = SITE / "tools" / "convert" / "convert-core.js"
CLEANER = SITE / "tools" / "metadata-cleaner" / "metadata-cleaner-core.js"

SCRIPT = r"""
const vm = require("vm");
const fs = require("fs");
// The scripts attach to `module` under node and to `self` in a page; run them the way the page-free tests do.
const load = (file) => { const m = { exports: {} }; vm.runInNewContext(fs.readFileSync(file, "utf8"), { module: m, self: {}, TextEncoder, TextDecoder, Uint8Array, console }); return m.exports; };
const convert = load(process.argv[1]);
const cleaner = load(process.argv[2]);
const out = {};
out.txtOnPng = convert.refuse("png-to-ico", "csv", 11, "notes.txt");
out.csvOnPng = convert.refuse("png-to-ico", "csv", 11, "table.csv");
out.noName = convert.refuse("png-to-ico", "csv", 11);
out.txtOnCsvPage = convert.refuse("csv-to-json", "csv", 11, "notes.txt");
out.gif = convert.refuse("png-to-ico", "gif", 11, "a.gif");
const ole = new Uint8Array([0xd0, 0xcf, 0x11, 0xe0, 0xa1, 0xb1, 0x1a, 0xe1, 1, 2, 3, 4]);
const pdf = new TextEncoder().encode("%PDF-1.4\n junk");
const PDFLib = { PDFDocument: { load: async () => { throw new Error("Failed to parse PDF document (line:8 col:113 offset=115): Failed to parse invali"); } } };
const attempt = async (name, bytes) => { try { await cleaner.run(name, bytes, { PDFLib }, {}, () => {}); return "no error"; } catch (e) { return e.message; } };
(async () => {
  out.encDocx = await attempt("enc.docx", ole);
  out.encXlsx = await attempt("enc.XLSX", ole);
  out.oleNamedJpg = await attempt("x.jpg", ole);
  out.legacyDoc = await attempt("old.doc", ole);
  out.badPdf = await attempt("cut.pdf", pdf);
  console.log(JSON.stringify(out));
})();
"""


@unittest.skipUnless(shutil.which("node"), "node not installed")
class ClientToolMessages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        res = subprocess.run(["node", "-e", SCRIPT, str(CONVERT), str(CLEANER)], capture_output=True, text=True, timeout=60)
        assert res.returncode == 0, res.stderr
        cls.out = json.loads(res.stdout)

    def test_a_txt_file_is_called_a_text_file_not_a_csv(self):
        self.assertEqual(self.out["txtOnPng"], "This is a text file, not PNG, JPEG or WebP.")

    def test_a_real_csv_and_a_nameless_check_keep_their_wording(self):
        self.assertEqual(self.out["csvOnPng"], "This is a CSV file, not PNG, JPEG or WebP.")
        self.assertEqual(self.out["noName"], "This is a CSV file, not PNG, JPEG or WebP.")
        self.assertEqual(self.out["gif"], "This is a GIF file, not PNG, JPEG or WebP.")

    def test_a_txt_is_still_accepted_where_csv_is_converted(self):
        self.assertEqual(self.out["txtOnCsvPage"], "")

    def test_password_protected_office_file_gets_a_specific_message(self):
        for key in ("encDocx", "encXlsx"):
            self.assertIn("password-protected", self.out[key], key)
            self.assertIn("save it as a current .docx, .xlsx or .pptx", self.out[key], key)

    def test_other_unknown_files_keep_the_generic_message(self):
        self.assertTrue(self.out["oleNamedJpg"].startswith("Not supported. Use JPG"))
        self.assertIn("Old .doc, .xls and .ppt files are not supported", self.out["legacyDoc"])

    def test_unreadable_pdf_does_not_show_the_library_trace(self):
        msg = self.out["badPdf"]
        self.assertNotIn("Failed to parse", msg)
        self.assertNotIn("line:", msg)
        self.assertTrue(msg.startswith("This PDF could not be read. It may be damaged or cut short."))


class DropWithoutFiles(unittest.TestCase):
    def test_dropping_text_says_nothing_was_added(self):
        js = (SITE / "tools" / "convert" / "convert-shell.js").read_text()
        self.assertIn("Nothing was added. Drop files from your computer, not text or a link.", js)


if __name__ == "__main__":
    unittest.main()
