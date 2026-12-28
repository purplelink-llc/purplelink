"""RubbleFront clip captions send people to Steam: a tagged link where links work, search words where they do not."""
import sys
import unittest
from pathlib import Path

RF = Path(__file__).resolve().parents[1] / "video" / "rf-daily"
SITE = RF.parents[1] / "site"
sys.path.insert(0, str(RF))
from rf_lint import lint  # noqa: E402
from rf_steam import STEAM_SEARCH, steam_link  # noqa: E402


class SteamLink(unittest.TestCase):
    def test_each_clip_has_its_own_tag_and_passes_the_wording_lint(self):
        day, log = steam_link(Path("/x/2026-12-28")), steam_link(Path("/x/plains"))
        self.assertTrue(day.startswith("https://store.steampowered.com/app/5716210/?utm_source=facebook&"))
        self.assertTrue(day.endswith("&utm_content=fb-261228"))
        self.assertTrue(log.endswith("&utm_content=fb-plains"))
        self.assertEqual([lint(day), lint(log), lint(STEAM_SEARCH)], [[], [], []])

    def test_both_makers_use_them(self):
        for name in ("make_clip.py", "make_devlog.py"):
            src = (RF / name).read_text()
            self.assertIn("{STEAM_SEARCH}", src)
            self.assertIn("{steam_link(", src)

    def test_ai_use_is_told_by_the_platform_switch_not_by_extra_text(self):
        """Ben 2026-12-28: no AI line on clips or in captions. Every upload still sets the platform's own AI switch."""
        for name in ("make_clip.py", "make_devlog.py"):
            src = (RF / name).read_text()
            self.assertNotIn("AI-generated", src)
            self.assertIn('"synthetic_media": True', src)
        self.assertIn('if not meta.get("synthetic_media")', (RF / "post_daily.py").read_text())
        self.assertEqual((RF / "post_meta.py").read_text().count('"is_ai_generated": "true"'), 2)

    def test_site_no_longer_says_steam_is_still_to_come(self):
        for page in ("index.html", "games/index.html", "products/index.html", "rubblefront/index.html"):
            text = (SITE / page).read_text()
            self.assertNotIn("Steam Early Access starts", text)
            self.assertIn("store.steampowered.com/app/5716210/?utm_source=purplelink", text)


if __name__ == "__main__":
    unittest.main()
