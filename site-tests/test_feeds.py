"""The Atom feeds (scripts/gen_blog_feed.py) for the blog, guides, tools and changelog.

The build regenerates the feeds, so these tests check what the generator writes from the pages as they stand,
not whether the committed copies are current.
"""
import importlib.util
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("gen_blog_feed", ROOT / "scripts" / "gen_blog_feed.py")
G = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(G)

A = "{http://www.w3.org/2005/Atom}"
RFC3339 = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(Z|[+-]\d{2}:\d{2})$")
FEEDS = G.build()


def feed(section):
    text, _ = FEEDS[ROOT / "site" / section / "feed.xml"]
    return ET.fromstring(text.encode("utf-8"))


class Feeds(unittest.TestCase):
    def test_every_feed_is_valid_atom(self):
        for section in ("blog", "guides", "tools", "changelog"):
            root = feed(section)
            self.assertEqual(root.tag, A + "feed", section)
            for need in ("title", "id", "updated", "author"):
                self.assertIsNotNone(root.find(A + need), f"{section}: {need}")
            self.assertEqual(root.find(A + "link[@rel='self']").get("href"), f"https://purplelink.llc/{section}/feed.xml")
            self.assertRegex(root.find(A + "updated").text, RFC3339, section)
            entries = root.findall(A + "entry")
            self.assertGreater(len(entries), 5, section)
            ids = [e.find(A + "id").text for e in entries]
            self.assertEqual(len(ids), len(set(ids)), f"{section}: duplicate ids")
            for e in entries:
                self.assertTrue(e.find(A + "title").text.strip(), section)
                self.assertTrue(e.find(A + "summary").text.strip(), f"{section}: {ids}")
                self.assertTrue(e.find(A + "link").get("href").startswith("https://purplelink.llc/"), section)
                self.assertRegex(e.find(A + "updated").text, RFC3339, section)

    def test_entries_point_at_pages_that_exist(self):
        for section in ("blog", "guides", "tools"):
            for e in feed(section).findall(A + "entry"):
                path = e.find(A + "link").get("href").replace("https://purplelink.llc/", "")
                self.assertTrue((ROOT / "site" / path / "index.html").exists(), path)

    def test_guides_and_tools_from_2026_12_09_are_listed(self):
        def links(section):
            return {e.find(A + "link").get("href") for e in feed(section).findall(A + "entry")}
        for slug in ("fix-latex-errors-with-ai", "track-paper-views-downloads-citations",
                     "permute-alternative-mac", "ai-keywording-stock-photos-mac"):
            self.assertIn(f"https://purplelink.llc/guides/{slug}/", links("guides"))
        for slug in ("pdf-citation-generator", "arxiv-latex-cleaner"):
            self.assertIn(f"https://purplelink.llc/tools/{slug}/", links("tools"))

    def test_newest_first(self):
        for section in ("blog", "guides", "tools", "changelog"):
            dates = [e.find(A + "updated" if section == "tools" else A + "published").text
                     for e in feed(section).findall(A + "entry")]
            self.assertEqual(dates, sorted(dates, reverse=True), section)

    def test_changelog_reads_full_and_month_only_dates(self):
        self.assertEqual(G.changelog_day("December 8, 2026"), "2026-12-08")
        self.assertEqual(G.changelog_day(" May 2026 "), "2026-05-01")
        with self.assertRaises(ValueError):
            G.changelog_day("8/12/2026")
        first = feed("changelog").find(A + "entry")
        self.assertRegex(first.find(A + "title").text, r"^(Update|Launch|Fix|[A-Z][a-z]+): ")
        self.assertLessEqual(len(feed("changelog").findall(A + "entry")), G.CHANGELOG_ENTRIES)

    def test_section_index_pages_advertise_their_feed(self):
        for section in ("blog", "guides", "tools", "changelog"):
            page = (ROOT / "site" / section / "index.html").read_text(encoding="utf-8")
            self.assertRegex(page, rf'<link rel="alternate" type="application/atom\+xml" title="[^"]+" '
                                   rf'href="https://purplelink\.llc/{section}/feed\.xml">', section)

    def test_the_build_runs_the_generator(self):
        toml = (ROOT / "netlify.toml").read_text(encoding="utf-8")
        self.assertIn("python3 scripts/gen_blog_feed.py", toml)


if __name__ == "__main__":
    unittest.main()
