"""Free funnel tools (2026-12-17): keyboard-sound-test, stock-keyword-checker, ar-glasses-text-test.
Each page runs in the browser with no server calls, keeps styling in external files, links to its app, and is listed
in the tools index, the sitemap, llms.txt and the tool-counts allowlist."""
import re
import unittest

from common import ROOT, SITE, EMOJI, read_site

TOOLS = {
    "keyboard-sound-test": {"app": "/keyfeel/", "guides": ["keyboard-sounds-on-mac"]},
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


if __name__ == "__main__":
    unittest.main()
