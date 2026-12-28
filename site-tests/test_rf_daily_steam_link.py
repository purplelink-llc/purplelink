"""RubbleFront clip captions send people to Steam: a tagged link where links work, search words where they do not."""
import sys
from pathlib import Path

RF = Path(__file__).resolve().parents[1] / "video" / "rf-daily"
SITE = RF.parents[1] / "site"
sys.path.insert(0, str(RF))
from make_clip import STEAM_SEARCH, steam_link  # noqa: E402
from rf_lint import lint  # noqa: E402


def test_each_clip_has_its_own_tag_and_passes_the_wording_lint():
    day, log = steam_link(Path("/x/2026-12-28")), steam_link(Path("/x/plains"))
    assert day.startswith("https://store.steampowered.com/app/5716210/?utm_source=facebook&")
    assert day.endswith("&utm_content=fb-261228") and log.endswith("&utm_content=fb-plains")
    assert not lint(day) and not lint(log) and not lint(STEAM_SEARCH)


def test_both_makers_use_them():
    for name in ("make_clip.py", "make_devlog.py"):
        src = (RF / name).read_text()
        assert "{STEAM_SEARCH}" in src and "{steam_link(" in src


def test_site_no_longer_says_steam_is_still_to_come():
    for page in ("index.html", "games/index.html", "products/index.html", "rubblefront/index.html"):
        text = (SITE / page).read_text()
        assert "Steam Early Access starts" not in text
        assert "store.steampowered.com/app/5716210/?utm_source=purplelink" in text
