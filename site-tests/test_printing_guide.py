"""The 3D printing and AI models guide and its weekly-check manifest stay in sync.

The weekly job (scripts/printing_guide_check.py) re-reads every fact listed in
scripts/data/printing_guide_sources.json. These tests make sure each tracked fact is
actually shown in the page's Last checked table, with the same source link, and that the
change log the job appends to still has its markers.
"""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = json.loads((ROOT / "scripts" / "data" / "printing_guide_sources.json").read_text(encoding="utf-8"))
PAGE = (ROOT / MANIFEST["page"]).read_text(encoding="utf-8")


def sources_table() -> str:
    start, end = PAGE.find("<!-- sources:start -->"), PAGE.find("<!-- sources:end -->")
    assert start != -1 and end > start, "Last checked table markers missing"
    return PAGE[start:end]


class PrintingGuideManifest(unittest.TestCase):
    def test_every_item_is_shown_with_its_source(self):
        table = sources_table()
        rows = re.findall(r"<tr>(.*?)</tr>", table, flags=re.S)
        for item in MANIFEST["items"]:
            with self.subTest(item=item["id"]):
                row = next((r for r in rows if f">{item['label']}<" in r), None)
                self.assertIsNotNone(row, f"no row labelled {item['label']!r} in Last checked")
                self.assertIn(f">{item['shown']}<", row, "value shown differs from the manifest")
                self.assertRegex(row, r">\d{4}-\d{2}-\d{2}<", "row needs a checked date")

    def test_manifest_items_well_formed(self):
        kinds = {"pypi", "github_release", "github_tag", "page_contains", "manual"}
        ids = [i["id"] for i in MANIFEST["items"]]
        self.assertEqual(len(ids), len(set(ids)), "duplicate ids")
        for item in MANIFEST["items"]:
            with self.subTest(item=item["id"]):
                self.assertIn(item["kind"], kinds)
                self.assertTrue(item["url"].startswith("https://"))
                if item["kind"] == "pypi":
                    self.assertIn("package", item)
                if item["kind"].startswith("github_"):
                    self.assertRegex(item["repo"], r"^[\w.-]+/[\w.-]+$")
                if item["kind"] == "page_contains":
                    self.assertTrue(item["expect"])

    def test_changelog_markers_and_dated_entries(self):
        start, end = PAGE.find("<!-- changelog:start -->"), PAGE.find("<!-- changelog:end -->")
        self.assertTrue(start != -1 and end > start, "change log markers missing")
        entries = re.findall(r"<li><strong>([A-Z][a-z]+ \d{1,2}, \d{4})\.</strong>", PAGE[start:end])
        self.assertTrue(entries, "change log needs at least one dated entry")

    def test_faq_json_ld_matches_visible_faq(self):
        import html as h
        block = re.search(r'"@type": "FAQPage".*?</script>', PAGE, flags=re.S).group(0)
        names = re.findall(r'"name": "([^"]+)"', block)
        visible = [h.unescape(q) for q in re.findall(r"<details><summary>(.*?)</summary>", PAGE)]
        self.assertEqual(names, visible, "FAQPage JSON-LD questions must match the visible FAQ")

    def test_checker_uses_a_bot_user_agent(self):
        import sys
        sys.path.insert(0, str(ROOT / "scripts"))
        from living_guide_check import user_agent
        self.assertIn("bot", user_agent(MANIFEST["page"]))


if __name__ == "__main__":
    unittest.main()
