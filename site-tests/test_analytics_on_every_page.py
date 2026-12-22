"""Every public page counts its visits.

Until 2026-12-21, 92 pages (photography, blog, formatting guides, a few tools) never loaded site/analytics.js, so their visits and
buy clicks were missing from the funnel. scripts/apply_layout.py now stamps the tag; this test also covers the pages it skips.
"""
import re
import unittest
from pathlib import Path

SITE = Path(__file__).resolve().parents[1] / "site"
TAG = re.compile(r'<script src="/analytics\.js(?:\?v=[0-9a-f]+)?" defer></script>')
NOT_COUNTED = {
    "googleda12e563809d7164.html",      # Search Console verification file
    "stats/index.html",                 # the owner's own stats page
    "moderntex/not-now/index.html",     # says the answer is stored with no identifier, so no page view goes with it
}


class AnalyticsOnEveryPage(unittest.TestCase):
    def test_every_page_loads_it_once(self):
        pages = {p.relative_to(SITE).as_posix(): p for p in SITE.rglob("*.html")}
        self.assertGreater(len(pages), 300)
        wrong = {rel: n for rel, p in pages.items() if rel not in NOT_COUNTED
                 if (n := len(TAG.findall(p.read_text(encoding="utf-8")))) != 1}
        self.assertEqual(wrong, {}, "run python3 scripts/apply_layout.py")

    def test_the_exceptions_are_real_pages_without_it(self):
        for rel in NOT_COUNTED:
            self.assertNotIn("/analytics.js", (SITE / rel).read_text(encoding="utf-8"), rel)


if __name__ == "__main__":
    unittest.main()
