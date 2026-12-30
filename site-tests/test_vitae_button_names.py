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
# In a Vitae-only file any "press Activate" is wrong; the Suite pages and the order emails also speak for other apps.
VITAE_ONLY = [f for f in FILES if "vitae" in f.relative_to(ROOT).as_posix()]
ACTIVATE = re.compile(r"\b(?:press|click|tap|hit|choose|select)\s+(?:the\s+)?Activate\b", re.I)
NEAR_VITAE = re.compile(r"Vitae.{0,160}" + ACTIVATE.pattern, re.I | re.S)
OLD_TAB = re.compile(r"Settings\s*(?:,?\s*then|>|&gt;|→|›|->)\s*Vitae Plus", re.I)   # "License (called Vitae Plus before…)" is right


def plain(text):
    return re.sub(r"\s+", " ", re.sub(r"</?[a-z][^>]*>", "", text))


def wrong_in(text, vitae_only):
    return [m.group(0) for rule in ((ACTIVATE if vitae_only else NEAR_VITAE), OLD_TAB) for m in rule.finditer(plain(text))]


class VitaeButtonNames(unittest.TestCase):
    def test_no_page_or_email_names_a_button_or_tab_vitae_does_not_have(self):
        found = [f"{f.relative_to(ROOT)}: {w}" for f in FILES for w in wrong_in(f.read_text(), f in VITAE_ONLY)]
        self.assertEqual(found, [])

    def test_the_check_catches_what_it_should(self):
        for bad in ("Open Vitae. Paste the key and click Activate.", "In Vitae, press <strong>activate</strong>.",
                    "Vitae: Settings &gt; Vitae Plus", "open Settings, then Vitae Plus"):
            self.assertTrue(wrong_in(bad, False), bad)
        for good in ("In Vitae, open Settings, then License (called Vitae Plus before version 1.16), paste it and click Unlock.",
                     "In Penpause, click Activate."):
            self.assertEqual(wrong_in(good, False), [], good)

    def test_every_place_that_says_paste_the_key_names_unlock(self):
        for name, times in {"site/vitae/plus/index.html": 1, "site/vitae/plus/success/index.html": 1, "site/vitae/plus/recover/index.html": 1,
                            "site/suite/index.html": 1, "site/suite/success/index.html": 1, "netlify/functions/vitae-license.mjs": 1,
                            "netlify/functions/stripe-webhook.mjs": 7}.items():
            self.assertEqual(len(re.findall(r"(?:press|click) Unlock", (ROOT / name).read_text())), times, name)


if __name__ == "__main__":
    unittest.main()
