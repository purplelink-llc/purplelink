"""ModernPaper is public: its page is indexable and listed in the sitemap, llms.txt and the products page."""
import json
import re
import unittest
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent / "site"
NOINDEX = re.compile(r'<meta[^>]+name=["\']robots["\'][^>]*noindex', re.I)


class ModernPaperListed(unittest.TestCase):
    def test_product_page_is_indexable(self):
        html = (SITE / "modernpaper/index.html").read_text(encoding="utf-8")
        self.assertNotRegex(html, NOINDEX)
        self.assertIn("index, follow", html)
        self.assertIn('property="og:image"', html)
        self.assertTrue((SITE / "assets/og/modernpaper.png").exists())

    def test_success_page_stays_noindex(self):
        html = (SITE / "modernpaper/success/index.html").read_text(encoding="utf-8")
        self.assertRegex(html, NOINDEX)

    def test_listed(self):
        self.assertIn("https://purplelink.llc/modernpaper/", (SITE / "sitemap.xml").read_text(encoding="utf-8"))
        self.assertIn("https://purplelink.llc/modernpaper/", (SITE / "llms.txt").read_text(encoding="utf-8"))
        self.assertIn("/modernpaper/", (SITE / "products/index.html").read_text(encoding="utf-8"))
        self.assertIn("/modernpaper/", (SITE / "suite/index.html").read_text(encoding="utf-8"))

    def test_price_and_suite_copy(self):
        html = (SITE / "modernpaper/index.html").read_text(encoding="utf-8")
        self.assertIn("$49", html)
        self.assertNotIn("$79", html)
        self.assertIn("$99.99", html)

    def _graph(self):
        html = (SITE / "modernpaper/index.html").read_text(encoding="utf-8")
        blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
        nodes = []
        for b in blocks:
            nodes += json.loads(b)["@graph"]
        return html, {n["@type"]: n for n in nodes}

    def test_software_version_matches_page(self):
        html, g = self._graph()
        self.assertEqual(g["SoftwareApplication"]["softwareVersion"], "1.3.2")
        self.assertIn("ModernPaper 1.1.0", html)

    def test_faq_json_ld_mirrors_visible_faq(self):
        html, g = self._graph()
        questions = g["FAQPage"]["mainEntity"]
        self.assertGreaterEqual(len(questions), 6)
        faq = html.split('id="faq"', 1)[1].split("</section>", 1)[0]
        visible = re.findall(r"<summary>(.*?)</summary>", faq)
        self.assertEqual([q["name"] for q in questions], visible)
        for q in questions:
            self.assertIn(q["acceptedAnswer"]["text"].replace("&", "&amp;"), html)

    def test_llms_status_line(self):
        txt = (SITE / "llms.txt").read_text(encoding="utf-8")
        section = txt.split("### ModernPaper (macOS)")[1].split("###")[0]
        self.assertIn("**Status:** Shipping, version 1.3.2", section)


if __name__ == "__main__":
    unittest.main()
