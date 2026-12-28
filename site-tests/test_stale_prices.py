"""Prices typed next to a product link must match what checkout charges.

Prices live in PRODUCT_CATALOG; pages repeat them by hand, and an old one survived a price change for five weeks.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
CATALOG = (ROOT / "netlify/functions/checkout.mjs").read_text(encoding="utf-8")


def cents(key):
    return int(re.search(rf'"{key}":\s*\{{[^\n]*?amount:\s*(\d+)', CATALOG).group(1))


def label(key):
    c = cents(key)
    return f"${c // 100}" if c % 100 == 0 else f"${c / 100:.2f}"


def test_response_review_price_matches_checkout():
    allowed = {label("response-review"), label("response-draft")}
    link = re.compile(r'href="/tools/response-review/"[^>]*>([^<]*)</a>([^<.]{0,20})')
    bad, seen = [], 0
    for page in SITE.rglob("*.html"):
        for m in link.finditer(page.read_text(encoding="utf-8")):
            for price in re.findall(r"\$\d+(?:\.\d\d)?", m.group(1) + m.group(2)):
                seen += 1
                if price not in allowed:
                    bad.append(f"{page.relative_to(SITE)}: {price}")
    assert seen >= 3, "pattern no longer finds any Response Review price"
    assert not bad, bad


def test_vitae_is_not_called_free():
    """Vitae is a 7-day trial and then a one-time purchase, so "free" alone is wrong."""
    wrong = re.compile(
        r'Vitae(?:</a>)?(?:</strong>)?(?:,|:| is) (?:a )?free(?! (?:for|to try|7|seven))'
        r'|Vitae</a> for Mac · free(?! for)'
        r'|macOS · Free</span>\s*<h3>Vitae'
    )
    bad = [str(p.relative_to(SITE)) for p in SITE.rglob("*.html")
           if "changelog" not in p.parts and wrong.search(p.read_text(encoding="utf-8"))]
    assert not bad, bad
