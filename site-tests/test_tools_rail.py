"""The tool rail (scripts/tools_rail.py, site/tools/shell.css and shell.js): every tool landing page carries exactly
one rail, marks itself as the current tool, links only to tool pages that exist, and points its app card at a real
product page with tool UTMs. apply_layout.py stamps it on every build; test_layout_in_sync catches hand edits."""
import re
import sys
import unittest

from common import ROOT

sys.path.insert(0, str(ROOT / "scripts"))
import tools_rail  # noqa: E402

SITE = ROOT / "site"
TOOLS = SITE / "tools"


def landing_pages():
    return sorted(p for p in TOOLS.glob("*/index.html"))


class ToolRail(unittest.TestCase):
    def test_every_tool_folder_is_in_the_rail(self):
        folders = {p.parent.name for p in landing_pages()}
        self.assertEqual(folders, set(tools_rail.SLUGS), "Add the new tool to GROUPS in scripts/tools_rail.py")
        self.assertEqual(len(tools_rail.SLUGS), len(set(tools_rail.SLUGS)), "A tool is listed twice")

    def test_each_page_has_one_rail_marking_itself(self):
        for page in landing_pages():
            html = page.read_text(encoding="utf-8")
            slug = page.parent.name
            with self.subTest(slug=slug):
                self.assertEqual(html.count(tools_rail.OPEN), 1)
                self.assertEqual(html.count('data-tool-rail'), 1)
                current = re.findall(r'<a href="(/tools/[a-z0-9-]+/)" aria-current="page">', html)
                self.assertEqual(current, [f"/tools/{slug}/"])
                # The rail sits outside <main>, where tool_offers.py and add_related_links.py anchor.
                self.assertLess(html.index(tools_rail.CLOSE), html.index("<main"))
                self.assertIn('href="/tools/shell.css', html)
                self.assertIn('src="/tools/shell.js', html)

    def test_no_rail_on_other_pages(self):
        for page in (SITE / "tools" / "index.html", SITE / "tools" / "paper-review" / "upload" / "index.html"):
            if page.exists():
                self.assertNotIn(tools_rail.OPEN, page.read_text(encoding="utf-8"), page)

    def test_app_cards_point_at_real_pages(self):
        for slug, key in tools_rail.APP_FOR.items():
            with self.subTest(slug=slug):
                self.assertIn(slug, tools_rail.SLUGS)
                name, href, img, line, meta = tools_rail.APPS[key]
                self.assertTrue((SITE / href.strip("/") / "index.html").exists(), href)
                self.assertTrue((SITE / img.lstrip("/")).exists(), img)
                card = tools_rail.app_card(slug, "")
                self.assertIn(f"utm_source=tool-{slug}&amp;utm_medium=tool&amp;utm_campaign={key}&amp;utm_content=rail", card)
                self.assertIn(f'data-track-meta="rail:{key}"', card)

    def test_paid_products_have_no_card(self):
        for slug in ("paper-review", "response-review"):
            self.assertNotIn(slug, tools_rail.APP_FOR)


if __name__ == "__main__":
    unittest.main()
