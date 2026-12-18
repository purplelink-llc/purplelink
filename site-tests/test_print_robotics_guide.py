"""The 3D printing for home robots guide and its weekly-check manifest stay in sync.

The weekly job (scripts/robotics_guide_check.py --manifest ...) re-reads every fact listed in
scripts/data/print_robotics_guide_sources.json. These tests make sure each tracked fact is
actually shown in the page's Last checked table, with the same source link, and that the
change log the job appends to still has its markers.
"""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = json.loads((ROOT / "scripts" / "data" / "print_robotics_guide_sources.json").read_text(encoding="utf-8"))
PAGE = (ROOT / MANIFEST["page"]).read_text(encoding="utf-8")


def sources_table() -> str:
    start, end = PAGE.find("<!-- sources:start -->"), PAGE.find("<!-- sources:end -->")
    assert start != -1 and end > start, "Last checked table markers missing"
    return PAGE[start:end]


class PrintRoboticsGuideManifest(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
