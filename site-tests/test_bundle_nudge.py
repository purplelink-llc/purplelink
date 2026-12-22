"""The bundle line on the product pages (scripts/apply_bundle_nudge.py) stays current and honest."""
from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "apply_bundle_nudge.py"

spec = importlib.util.spec_from_file_location("apply_bundle_nudge", SCRIPT)
nudge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nudge)

LINE = re.compile(re.escape(nudge.START) + r'<p class="buy-bundle">(.*?)</p>' + re.escape(nudge.END), re.S)
PRESSURE = re.compile(r"\b(today|now|hurry|limited|only \d|ends|expires|last chance|left)\b", re.I)


class BundleNudge(unittest.TestCase):
    def page(self, slug):
        return (ROOT / "site" / slug / "index.html").read_text(encoding="utf-8")

    def test_pages_are_current(self):
        r = subprocess.run([sys.executable, str(SCRIPT), "--check"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_every_app_page_has_the_line_with_the_real_percents(self):
        tiers = nudge.percents()
        self.assertEqual(tiers, {"2": 20, "3": 30, "4": 30})
        self.assertIn("lenses", nudge.PAGES)
        for slug in nudge.PAGES:
            m = LINE.search(self.page(slug))
            self.assertIsNotNone(m, slug)
            text = m.group(1)
            self.assertIn(f"Any 2 Mac Suite apps are {tiers['2']}% off their combined price", text, slug)
            self.assertIn(f"any 3 are {tiers['3']}% off", text, slug)
            self.assertIn(f"Four or more are {tiers['4']}% off, capped at the Suite price", text, slug)
            # bundleCents never charges less than the dearest app alone, so the percents are not true of every set.
            self.assertIn("never costs less than its most expensive app alone", text, slug)
            self.assertNotRegex(text, r"\$\d", slug)

    def test_no_pressure_words(self):
        for slug in nudge.PAGES:
            m = LINE.search(self.page(slug))
            if m:
                self.assertIsNone(PRESSURE.search(m.group(1)), slug)

    def test_links_are_unique_and_tagged(self):
        seen = set()
        for slug in nudge.PAGES:
            m = LINE.search(self.page(slug))
            if not m:
                continue
            href = re.search(r'href="([^"]+)"', m.group(1)).group(1)
            self.assertIn("utm_source=purplelink", href)
            self.assertTrue(href.endswith("#bundle"))
            content = re.search(r"utm_content=([^&#]+)", href).group(1)
            self.assertNotIn(content, seen)
            seen.add(content)

    def test_style_is_external(self):
        css = (ROOT / "site" / "styles.css").read_text(encoding="utf-8")
        self.assertIn(".buy-bundle {", css)
        for slug in nudge.PAGES:
            m = LINE.search(self.page(slug))
            if m:
                self.assertNotIn("style=", m.group(1))



class PairsWell(unittest.TestCase):
    """The "pairs well with" line points each app at its named set (scripts/apply_bundle_nudge.py, PAIRS)."""

    PAIRS = re.compile(re.escape(nudge.PAIRS_START) + r'<p class="buy-bundle">(.*?)</p>' + re.escape(nudge.PAIRS_END), re.S)

    def page(self, slug):
        return (ROOT / "site" / slug / "index.html").read_text(encoding="utf-8")

    def test_sets_equal_shop_js(self):
        js = (ROOT / "site" / "products" / "shop.js").read_text(encoding="utf-8")
        import json
        sets = json.loads(re.search(r"var SETS = (\{[^;]*\});", js).group(1))
        self.assertEqual(sets, {k: v for k, (_, v) in nudge.SETS.items()})

    def test_lenscrib_has_no_line_and_every_part_is_known(self):
        self.assertNotIn("lenscrib", nudge.PAIRS)
        for slug, keys in nudge.PAIRS.items():
            self.assertIsNotNone(self.PAIRS.search(self.page(slug)), slug)
            for key in keys:
                for member in nudge.SETS[key][1]:
                    self.assertIn(member, nudge.NAMES)

    def test_lines_use_percents_not_prices_and_are_tracked(self):
        seen = set()
        for slug in nudge.PAIRS:
            text = self.PAIRS.search(self.page(slug)).group(1)
            self.assertNotRegex(text, r"\$\d", slug)
            self.assertNotIn("style=", text)
            self.assertIsNone(PRESSURE.search(re.sub(r"<[^>]+>", "", text)), slug)
            for href, meta in re.findall(r'href="([^"]+)" data-track="home_cta" data-track-meta="([^"]+)"', text):
                content = re.search(r"utm_content=([^&#]+)", href).group(1)
                self.assertNotIn(content, seen)
                seen.add(content)
                self.assertIn("/products/?set=", href)
                self.assertEqual(meta, "pairs-" + content)


if __name__ == "__main__":
    unittest.main()
