"""Vitae's instructions name the button and tab the app really has (2026-12-30).

The key field in Vitae has an Unlock button in Settings > License. The buy, success, recovery and Suite pages and the
purchase emails said "press Activate", and some said Settings > Vitae Plus, so a buyer was told to look for things that
are not there. If the app's button or tab is ever renamed, change it here and in every place this test reads.
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = [*sorted((ROOT / "site" / "vitae").rglob("*.html")), *sorted((ROOT / "site" / "suite").rglob("*.html")),
         ROOT / "netlify" / "functions" / "vitae-license.mjs", ROOT / "netlify" / "functions" / "stripe-webhook.mjs"]
WRONG = [re.compile(r"Vitae[^.]{0,100}\b(?:press|click) Activate"), re.compile(r"Settings(?:,? then|\s*>|\s*&gt;) Vitae Plus")]


class VitaeButtonNames(unittest.TestCase):
    def test_no_page_or_email_names_a_button_or_tab_vitae_does_not_have(self):
        found = []
        for f in FILES:
            text = re.sub(r"</?(?:strong|em|b|a|span)\b[^>]*>", "", f.read_text())
            found += [f"{f.relative_to(ROOT)}: {m.group(0)}" for w in WRONG for m in w.finditer(text)]
        self.assertEqual(found, [])

    def test_the_success_page_names_the_unlock_button(self):
        self.assertIn("press Unlock", (ROOT / "site/vitae/plus/success/index.html").read_text())


if __name__ == "__main__":
    unittest.main()
