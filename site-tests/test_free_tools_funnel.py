"""Free funnel tools (2026-12-17): keyboard-sound-test, stock-keyword-checker, ar-glasses-text-test.
Each page runs in the browser with no server calls, keeps styling in external files, links to its app, and is listed
in the tools index, the sitemap, llms.txt and the tool-counts allowlist."""
import re
import unittest

from common import ROOT, SITE, EMOJI, read_site

TOOLS = {
    "keyboard-sound-test": {"app": "/keyfeel/", "guides": ["keyboard-sounds-on-mac"]},
    "ar-glasses-text-test": {"app": "/lenses/", "guides": ["ar-glasses-mac-setup"]},
    "stock-keyword-checker": {"app": "/lenscrib/", "guides": ["ai-keywording-stock-photos-mac"]},
}


def page(slug):
    return read_site(f"tools/{slug}/index.html")


def assets(slug):
    return "".join(p.read_text(encoding="utf-8") for p in (SITE / "tools" / slug).glob("*") if p.suffix in (".js", ".css"))


class FreeToolsFunnel(unittest.TestCase):
    def test_pages_are_listed_everywhere(self):
        index = read_site("tools/index.html")
        sitemap = read_site("sitemap.xml")
        llms = read_site("llms.txt")
        counts = (ROOT / "netlify/lib/tool-counts.mjs").read_text(encoding="utf-8")
        feed = read_site("tools/feed.xml")
        for slug in TOOLS:
            with self.subTest(slug=slug):
                self.assertIn(f'<a class="tool-card" href="/tools/{slug}/">', index)
                self.assertIn(f"<loc>https://purplelink.llc/tools/{slug}/</loc>", sitemap)
                self.assertIn(f"https://purplelink.llc/tools/{slug}/", llms)
                self.assertIn(f"https://purplelink.llc/tools/{slug}/", feed)
                self.assertIn(f'"{slug}"', counts)
                self.assertTrue((SITE / f"assets/og/cards/tools-{slug}.jpg").is_file())

    def test_no_inline_styles_scripts_or_new_origins(self):
        for slug in TOOLS:
            with self.subTest(slug=slug):
                html = page(slug)
                self.assertNotRegex(html, r"\sstyle=")
                self.assertNotRegex(html, r"<style\b")
                self.assertNotRegex(html, r"<script(?![^>]*\bsrc=)(?![^>]*ld\+json)[^>]*>")
                self.assertNotRegex(html, r"\bon(click|load|input|change|keydown)=")
                self.assertNotRegex(html, r'<(?:script|link|img|iframe)\b[^>]*(?:src|href)="(?:https?:)?//(?!purplelink\.llc|static\.cloudflareinsights\.com)')
                main = html[html.index("<main"):html.index("</main>")]
                self.assertNotRegex(main, r'src="https?://')
                code = assets(slug)
                self.assertNotRegex(code, r"\bfetch\(|XMLHttpRequest|sendBeacon|localStorage|sessionStorage")
                self.assertNotRegex(code, r"prefers-color-scheme")

    def test_copy_is_plain_and_links_to_the_app(self):
        for slug, info in TOOLS.items():
            with self.subTest(slug=slug):
                html = page(slug)
                text = re.sub(r"<(script|style)[\s\S]*?</\1>", " ", html)
                self.assertNotRegex(text, EMOJI)
                self.assertNotIn("—", text)
                self.assertIn(f'href="{info["app"]}?utm_source=tool-{slug}', html)
                for g in info["guides"]:
                    self.assertIn(f"/tools/{slug}/", read_site(f"guides/{g}/index.html"))
                self.assertTrue(re.search(r"<a [^>]*href=\"/tools/[^\"]*\"[^>]*aria-current=\"page\"", html))

    def test_keyboard_sound_test_is_muted_and_synthesized(self):
        html = page("keyboard-sound-test")
        js = assets("keyboard-sound-test")
        self.assertIn('aria-checked="false">Sound off', html)
        self.assertIn("createOscillator", js)
        self.assertNotRegex(js, r"\.(wav|mp3|ogg|m4a|flac)\b")
        self.assertNotIn("mac-keyboard-tester/sounds", html + js)
        self.assertEqual(len(re.findall(r'name="ks-profile"', html)), 4)
        # the AudioContext may only be created from the switch or a sample button, never at load
        self.assertNotRegex(js, r"^\s*unlock\(\);", )
        self.assertIn("if (e.repeat", js)

    def test_stock_keyword_checker_cites_sources_with_a_date_and_labels_heuristics(self):
        html = page("stock-keyword-checker")
        for url in ("helpx.adobe.com/stock/contributor/content-policies-guidelines/metadata/tips-effective-titles-keywords.html",
                    "submit.shutterstock.com/help/en/articles/10617427-content-publishing-standards-contextual-metadata"):
            self.assertIn(url, html)
        self.assertEqual(html.count("Read 17 December 2026"), 2)
        for fact in ("49", "2048", "ideally under 70", "first 10"):
            self.assertIn(fact, html)
        js = assets("stock-keyword-checker")
        self.assertIn("This tool's check", js)
        self.assertIn('href="/tools/stock-keyword-checker/"', read_site("lenscrib/index.html"))

    def test_ar_glasses_text_test_has_every_pane_and_keeps_styling_external(self):
        html = page("ar-glasses-text-test")
        for pane in ("text", "contrast", "lines", "edges"):
            self.assertIn(f'id="at-pane-{pane}"', html)
            self.assertIn(f'name="at-pane" value="{pane}"', html)
        for bg in ("black", "gray", "light", "white"):
            self.assertIn(f'name="at-bg" value="{bg}"', html)
        for size in (9, 12, 14, 32):
            self.assertIn(f"at-s{size}", html)
        js = assets("ar-glasses-text-test")
        self.assertNotIn(".style.", js)
        self.assertNotIn("setAttribute(\"style\"", js)
        self.assertIn("devicePixelRatio", js)
        self.assertIn("requestFullscreen", js)
        self.assertIn("/guides/ar-glasses-mac-setup/", html)
        self.assertIn("/tools/ar-glasses-text-test/", read_site("lenses/index.html"))


if __name__ == "__main__":
    unittest.main()
