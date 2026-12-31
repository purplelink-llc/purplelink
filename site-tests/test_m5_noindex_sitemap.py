import re
import unittest
import xml.etree.ElementTree as ET
from common import SITE, ORIGIN, read_site, has_noindex, sitemap_locs, sitemap_paths

HIDDEN = ["/binnacle/", "/binnacle/terms/", "/garden/", "/nuzzlewick/", "/nuzzlewick/privacy/",
          # porchlight: held back until the sale opens (scripts/porchlight_launch.py takes the public ones off this list)
          "/porchlight/", "/porchlight/buy/", "/porchlight/success/",
          "/guides/i-think-i-was-scammed/", "/guides/porchlight-getting-started/",
          "/guides/porchlight-allow-the-warning/", "/guides/porchlight-advanced-tools/"]


class HiddenPages(unittest.TestCase):
    def test_noindex_and_not_in_sitemap(self):
        paths = sitemap_paths()
        for u in HIDDEN:
            text = (SITE / u.strip("/") / "index.html").read_text(encoding="utf-8")
            self.assertTrue(has_noindex(text), f"{u} should carry meta robots noindex")
            self.assertNotIn(u, paths, f"{u} must not be in sitemap.xml")


class RemovedPages(unittest.TestCase):
    """Watchlight left the site on 2026-11-01: its pages are gone and answer 410 from netlify.toml."""

    def test_watchlight_pages_removed(self):
        self.assertFalse((SITE / "watchlight").exists())
        toml = (SITE.parent / "netlify.toml").read_text(encoding="utf-8")
        self.assertRegex(toml, r'from = "/watchlight/\*"\n  to = "/404.html"\n  status = 410\n  force = true')

    def test_budgetcast_removed(self):
        """Budgetcast was killed 2026-10-14; its pages are gone and answer 410."""
        self.assertFalse((SITE / "budgetcast").exists())
        toml = (SITE.parent / "netlify.toml").read_text(encoding="utf-8")
        self.assertRegex(toml, r'from = "/budgetcast/\*"\n  to = "/404.html"\n  status = 410\n  force = true')

    def test_focus_radio_redirects_to_hearthside(self):
        """Focus Radio was retired 2026-11-08; its address goes to the Hearthside Pixels channel."""
        self.assertFalse((SITE / "focus-radio").exists())
        toml = (SITE.parent / "netlify.toml").read_text(encoding="utf-8")
        self.assertRegex(toml, r'from = "/focus-radio/\*"\n  to = "https://www.youtube.com/@PixelHearthMusic"\n  status = 301')

    def test_lockerlink_redirects_to_circled_hoops(self):
        """Lockerlink moved to Circled Hoops on 2026-12-04 (NBA only); its pages are gone and the old addresses 301 there with no chain."""
        import tomllib
        self.assertFalse((SITE / "games" / "lockerlink").exists())
        self.assertFalse((SITE / "games" / "lockerlink.js").exists())
        self.assertNotIn("/games/lockerlink/", sitemap_paths())
        target = "https://circledhoops.com/games/lockerlink"
        rules = tomllib.loads((SITE.parent / "netlify.toml").read_text(encoding="utf-8"))["redirects"]
        by_from = {r["from"]: r for r in rules}
        for src in ("/games/lockerlink", "/games/lockerlink/*", "/games/teamlink", "/games/teamlink/*"):
            self.assertIn(src, by_from, src)
            self.assertEqual((by_from[src]["to"], by_from[src]["status"], by_from[src].get("force")), (target, 301, True), src)
        for r in rules:
            self.assertNotIn("/games/lockerlink/", r["to"], f"{r['from']} would chain through the retired page")


class Sitemap(unittest.TestCase):
    def test_well_formed(self):
        root = ET.fromstring((SITE / "sitemap.xml").read_bytes())
        self.assertTrue(root.tag.endswith("urlset"))

    def test_no_noindex_page_listed(self):
        bad = []
        for p in sorted(sitemap_paths()):
            f = SITE / p.strip("/") / "index.html"
            if f.is_file() and has_noindex(f.read_text(encoding="utf-8", errors="ignore")):
                bad.append(p)
        self.assertEqual(bad, [])

    def test_every_loc_maps_to_a_file(self):
        missing = []
        locs = sitemap_locs()
        self.assertGreater(len(locs), 100)
        for u in locs:
            self.assertTrue(u.startswith(ORIGIN), u)
            path = u[len(ORIGIN):].split("#")[0].split("?")[0]
            rel = path.strip("/")
            cands = [SITE / rel / "index.html", SITE / rel] if rel else [SITE / "index.html"]
            if path.endswith("/") or not rel:
                cands = [SITE / rel / "index.html"] if rel else [SITE / "index.html"]
            if not any(c.is_file() for c in cands):
                missing.append(u)
        self.assertEqual(missing, [])
