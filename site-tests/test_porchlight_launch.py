"""The release-day script for Porchlight Security must keep matching the pages it edits (scripts/porchlight_launch.py)."""
import json
import re
import sys
import unittest
from pathlib import Path

from common import SITE

sys.path.insert(0, str(SITE.parent / "scripts"))
import porchlight_launch as launch  # noqa: E402


class PorchlightLaunch(unittest.TestCase):
    def setUp(self):
        self.texts, self.problems = launch.apply(launch.LEGAL + launch.listings("January 5, 2027"))

    def test_every_place_is_still_where_the_script_expects_it(self):
        self.assertEqual(self.problems, [])

    def test_public_pages_are_unhidden_and_the_checkout_pages_are_not(self):
        for rel in launch.UNHIDE:
            self.assertNotIn("noindex", self.texts[rel][:4000], rel)
        for page in ("buy", "success"):
            self.assertIn("noindex", (SITE / "porchlight" / page / "index.html").read_text(encoding="utf-8")[:4000])
            self.assertNotIn(f"site/porchlight/{page}/index.html", self.texts)

    def test_the_suite_bundles_and_checkout_are_left_alone(self):
        for rel in ("site/suite/index.html", "netlify/lib/bundles.mjs", "netlify/functions/checkout.mjs"):
            self.assertNotIn(rel, self.texts)

    def test_item_lists_stay_valid(self):
        for rel, name in (("site/products/index.html", "Porchlight Security"), ("site/guides/mac/index.html", launch.GUIDES[0][1])):
            blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', self.texts[rel], re.S)
            found = []
            def walk(node):
                if isinstance(node, dict):
                    if node.get("@type") == "ItemList":
                        found.append(node)
                    node = list(node.values())
                if isinstance(node, list):
                    for child in node:
                        walk(child)
            walk([json.loads(b) for b in blocks])
            self.assertEqual(len(found), 1, rel)
            items = found[0]["itemListElement"]
            self.assertEqual([i["position"] for i in items], list(range(1, len(items) + 1)), rel)
            self.assertEqual(found[0].get("numberOfItems", len(items)), len(items), rel)
            self.assertEqual([i["name"] for i in items].count(name), 1, rel)

    def test_the_ai_chat_stays_off_these_pages(self):
        """People may paste a doubtful message here; an AI answer about it could be wrong and would send it off their computer."""
        for rel in launch.UNHIDE + ["site/porchlight/buy/index.html", "site/porchlight/success/index.html"]:
            self.assertNotIn("buddy-chat/loader.js", (launch.ROOT / rel).read_text(encoding="utf-8"), rel)

    def test_no_sign_up_box_or_random_app_card_on_the_help_pages(self):
        for rel in launch.UNHIDE:
            if "/guides/" in rel:
                self.assertIn("<body data-no-list-signup>", (launch.ROOT / rel).read_text(encoding="utf-8"), rel)
        self.assertIn(r"/^\/(porchlight|guides\/(porchlight-|i-think-i-was-scammed))/.test(path)) return;", (launch.ROOT / "site/site.js").read_text(encoding="utf-8"))

    def test_one_plain_line_about_limits_and_no_other_hedging(self):
        """Ben, 2026-12-30: say that no system is perfect and to double-check. No miss rates, no "misses more than it catches"."""
        pages = {rel: (launch.ROOT / rel).read_text(encoding="utf-8")
                 for rel in launch.UNHIDE + ["site/porchlight/buy/index.html", "site/porchlight/success/index.html"]}
        for rel in ("site/porchlight/index.html", "site/porchlight/buy/index.html"):
            self.assertEqual(pages[rel].count(launch.LIMITS), 1, rel)
        for rel in ("site/pricing.md", "site/llms.txt"):
            self.assertIn(launch.LIMITS, self.texts[rel], rel)
        pages["listings"] = (launch.ROOT / "scripts/porchlight_launch.py").read_text(encoding="utf-8")
        for rel, text in pages.items():
            self.assertNotRegex(text, r"(?i)misses (many|more|scams)|\d+ of (25|13)\b|can miss (a scam|scams|them|things)\.? (?!.*alt=)", rel)

    def test_larger_text_switches_the_layout(self):
        """People who set larger text in the browser must not get the words on top of the lantern: widths in em follow it."""
        css = (Path(__file__).resolve().parent.parent / "site/porchlight/porchlight.css").read_text()
        wall = css[css.index("@media (max-width: 64em)"):]
        self.assertIn(".porch-wall-art img { position: static;", wall[:wall.index("}\n}")])
        self.assertIn("@media (max-width: 56.25em)", css)

    def test_text_never_waits_for_a_scroll_animation(self):
        css = (SITE / "porchlight" / "porchlight.css").read_text(encoding="utf-8")
        for rule in (".porch [data-motion-armed]", ".porch-home [data-motion-armed]"):
            self.assertIn(rule, css)


if __name__ == "__main__":
    unittest.main()
