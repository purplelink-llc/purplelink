"""Product pages with their own story and look (docs/designs/product-page-stories.md).

Checks every page that sets <main data-story="...">: its accent passes WCAG AA in both themes, its story.json names
captures that exist with an app version, its hero render is the preloaded image with a fixed size, and the buy
buttons stay in the hero.
"""
import json
import math
import re
import unittest
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent / "site"
CSS = (SITE / "product-story.css").read_text(encoding="utf-8")


def _pages():
    out = []
    for p in SITE.rglob("index.html"):
        m = re.search(r'<main[^>]*\bdata-story="([a-z0-9-]+)"', p.read_text(encoding="utf-8", errors="replace"))
        if m:
            out.append((p, m.group(1)))
    return out


def _oklch(spec):
    L, C, h = (float(x.rstrip("%")) for x in spec.split())
    L = L / 100 if L > 1 else L
    a, b = C * math.cos(math.radians(h)), C * math.sin(math.radians(h))
    l_ = L + 0.3963377774 * a + 0.2158037573 * b
    m_ = L - 0.1055613458 * a - 0.0638541728 * b
    s_ = L - 0.0894841775 * a - 1.2914855480 * b
    l, m, s = l_ ** 3, m_ ** 3, s_ ** 3
    rgb = (4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
           -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
           -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s)
    return [min(1.0, max(0.0, x)) for x in rgb]


def _contrast(x, y):
    lum = lambda c: 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]  # noqa: E731  (linear RGB already)
    a, b = lum(x), lum(y)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


LIGHT_BG = _oklch("98.5% 0.007 310")
DARK_BG = _oklch("20% 0.02 310")
DARK_LABEL = _oklch("18% 0.06 310")  # primary-button label in dark mode (DESIGN.md)
WHITE = [1.0, 1.0, 1.0]


def _accent(product, dark):
    sel = (r':root:not\(\[data-theme="light"\]\) main\[data-story="%s"\]' if dark else r'\nmain\[data-story="%s"\]') % product
    m = re.search(sel + r"\s*\{([^}]*)\}", CSS)
    assert m, f"no {'dark' if dark else 'light'} block for {product} in product-story.css"
    v = re.search(r"--purple:\s*oklch\(([^)]*)\)", m.group(1))
    assert v, f"{product}: --purple missing"
    return _oklch(v.group(1))


class ProductStories(unittest.TestCase):
    def test_there_is_a_pilot(self):
        self.assertIn("moderntex", {p for _, p in _pages()})

    def test_accents_pass_aa_in_both_themes(self):
        for _, product in _pages():
            light, dark = _accent(product, False), _accent(product, True)
            self.assertGreaterEqual(_contrast(light, WHITE), 4.5, f"{product} light: button label")
            self.assertGreaterEqual(_contrast(light, LIGHT_BG), 4.5, f"{product} light: link on bg")
            self.assertGreaterEqual(_contrast(dark, DARK_LABEL), 4.5, f"{product} dark: button label")
            self.assertGreaterEqual(_contrast(dark, DARK_BG), 4.5, f"{product} dark: link on bg")

    def test_story_json_names_real_captures(self):
        for _, product in _pages():
            cfg = json.loads((SITE / "assets" / "stories" / product / "story.json").read_text())
            self.assertTrue((SITE.parent / cfg["capture"]).exists(), cfg["capture"])
            self.assertTrue(cfg.get("capture_version"), f"{product}: capture_version")
            for prop in cfg.get("props", []):
                self.assertTrue(prop.get("source"), f"{product}: every prop records its source")

    def test_hero_render_is_the_preloaded_image(self):
        for page, product in _pages():
            html = page.read_text(encoding="utf-8")
            # CI fingerprints assets (?v=...) before the tests run, so allow a stamp.
            self.assertRegex(html, r'<link rel="stylesheet" href="/product-story\.css(\?v=[^"]*)?">')
            pre = re.findall(r'<link rel="preload" as="image"[^>]*>', html)
            self.assertEqual(len(pre), 1, f"{product}: exactly one image preload")
            self.assertIn(f"/assets/stories/{product}/hero-", pre[0])
            hero = re.search(r'<figure class="app-hero-window story-hero">(.*?)</figure>', html, re.S)
            self.assertTrue(hero, f"{product}: story hero")
            img = re.search(r"<img [^>]*>", hero.group(1)).group(0)
            for attr in ('width="', 'height="', 'alt="', 'fetchpriority="high"'):
                self.assertIn(attr, img)
            for w in (800, 1200, 1600):
                for ext in ("avif", "webp"):
                    self.assertTrue((SITE / "assets" / "stories" / product / f"hero-{w}.{ext}").exists())

    def test_buy_buttons_stay_in_the_hero(self):
        for page, product in _pages():
            html = page.read_text(encoding="utf-8")
            hero = html[html.index('<div class="app-hero">'):html.index('<figure class="app-hero-window story-hero">')]
            self.assertIn('class="btn btn-primary', hero, product)


if __name__ == "__main__":
    unittest.main()
