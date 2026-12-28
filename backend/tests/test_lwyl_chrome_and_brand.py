"""The generated pages carry the current brand, and take their nav and footer
from the site repo instead of a copy kept here."""
import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from monthly_guide import publish  # noqa: E402
from research_digest import publisher, renderer  # noqa: E402

CHROME = '''import glob, re
for f in glob.glob("**/*.html", recursive=True):
    s = open(f).read()
    s = re.sub(r'<header class="nav">.*?</header>', '<header class="nav">SITE NAV</header>', s, count=1, flags=re.S)
    open(f, "w").write(re.sub(r"<footer\\b.*?</footer>", "<footer>SITE FOOT</footer>", s, count=1, flags=re.S))
'''


def _pages():
    digest = SimpleNamespace(week_label="W", count=0, date="2027-01-04", slug="2027-01-04", items=[], intro="i")
    return [renderer.render_post_html(digest), renderer.render_hub_html([]),
            publish._render_landing("s", "t", "l", []), publish._render_success("s", "t", "l")]


def test_no_page_uses_the_old_brand_domain_or_a_deleted_calculator():
    for page in _pages():
        assert "MuscleOnGLP" not in page and "getmuscleonglp" not in page
        assert "/muscle-loss-calculator/" not in page


def test_refresh_chrome_fills_the_nav_and_footer_from_the_site_repo(tmp_path):
    assert publisher.refresh_chrome(str(tmp_path)) is False  # no script, no change
    (tmp_path / "_build").mkdir()
    (tmp_path / "_build" / "chrome.py").write_text(CHROME)
    for i, page in enumerate(_pages()):
        (tmp_path / f"{i}.html").write_text(page)
    assert publisher.refresh_chrome(str(tmp_path)) is True
    for i in range(4):
        out = (tmp_path / f"{i}.html").read_text()
        assert "SITE NAV" in out and "SITE FOOT" in out


HUB = """<script>{"itemListElement": [
{"position": 1, "url": "a"},{"position": 2, "url": "b"}]}</script>
<div class="guide-grid store-grid">GUIDES</div>
<h3 id="reviews">Research reviews</h3><div class="guide-grid store-grid">OLD</div>"""


def test_hub_card_goes_under_the_reviews_heading(tmp_path):
    (tmp_path / "guides").mkdir()
    hub = tmp_path / "guides" / "index.html"
    hub.write_text(HUB)
    publish.check_hub(str(tmp_path))
    assert publish.add_hub_card(str(tmp_path), "research-review-2026-12", "T", "December 2026")
    out = hub.read_text()
    assert out.index('id="reviews"') < out.index("guide-card") < out.index("OLD")
    assert [out.count(f'"position": {i}') for i in (1, 2, 3)] == [1, 1, 1]


def test_check_hub_raises_when_the_reviews_grid_is_gone(tmp_path):
    (tmp_path / "guides").mkdir()
    (tmp_path / "guides" / "index.html").write_text("<main></main>")
    with pytest.raises(RuntimeError):
        publish.check_hub(str(tmp_path))


def test_roundups_carry_no_ads():
    # Ads left the site on 2026-12-28, and its CSP blocks them.
    from pathlib import Path

    import research_digest.renderer as renderer

    assert "googlesyndication" not in Path(renderer.__file__).read_text(encoding="utf-8")
