"""Tool-page offer cards: at most one per tool page, correctly tagged, only the four allowed apps, claims that the
product page still states, and none of the old generic ModernTex block. The mapping lives in scripts/tool_offers.py."""
import html
import re
import sys
import unittest
from urllib.parse import urlsplit, parse_qs

from common import ROOT, SITE, EMOJI, read_site

sys.path.insert(0, str(ROOT / "scripts"))
import tool_offers as T  # noqa: E402

TOOL_DIRS = sorted(p.parent.name for p in (SITE / "tools").glob("*/index.html"))
APPS = {"moderntex", "tapefolio", "outbound-veil", "vitae", "modernpaper", "lenscrib"}
PAGE = {"outbound-veil": "penpause"}   # the product key kept its old name when the app was renamed
FORBIDDEN = ("/keyfeel/", "/legroom/", "/panely/", "/summonly/", "/batterymeter/")
CARD = re.compile(r'<aside class="tool-offer"[^>]*>.*?</aside>', re.S)


def text_of(path):
    t = re.sub(r"<(script|style)[\s\S]*?</\1>", " ", read_site(path))
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t)))


class ToolOffers(unittest.TestCase):
    def test_every_offer_slug_is_a_tool_page(self):
        self.assertFalse(set(T.OFFERS) - set(TOOL_DIRS))

    def test_each_page_has_at_most_one_card_and_only_where_mapped(self):
        for slug in TOOL_DIRS:
            page = read_site(f"tools/{slug}/index.html")
            n = len(CARD.findall(page))
            self.assertEqual(page.count('class="tool-offer"'), n, slug)
            self.assertEqual(n, 1 if slug in T.OFFERS else 0, slug)

    def test_offer_links_are_tagged_with_their_own_slug_and_a_known_app(self):
        for slug in T.OFFERS:
            card = CARD.search(read_site(f"tools/{slug}/index.html")).group(0)
            hrefs = re.findall(r'href="([^"]+)"', card)
            self.assertEqual(len(hrefs), 1, slug)
            u = urlsplit(html.unescape(hrefs[0]))
            q = parse_qs(u.query)
            self.assertEqual(q["utm_source"], [f"tool-{slug}"], slug)
            self.assertEqual(q["utm_medium"], ["tool"], slug)
            self.assertIn(q["utm_campaign"][0], APPS, slug)
            self.assertEqual(u.path, T.APPS[q["utm_campaign"][0]]["href"], slug)
            self.assertIn(f'data-offer="{q["utm_campaign"][0]}"', card, slug)
            self.assertIn(f'data-track-meta="{q["utm_campaign"][0]}"', card, slug)
            self.assertTrue((SITE / u.path.strip("/") / "index.html").is_file(), slug)

    def test_card_never_links_to_the_other_apps(self):
        for slug in T.OFFERS:
            card = CARD.search(read_site(f"tools/{slug}/index.html")).group(0)
            for bad in FORBIDDEN:
                self.assertNotIn(bad, card, slug)
            for name in ("Keyfeel", "Legroom", "Panely", "Summonly", "BatteryMeter"):
                self.assertNotIn(name, card, slug)

    def test_no_page_still_has_the_old_generic_block(self):
        for slug in TOOL_DIRS:
            page = read_site(f"tools/{slug}/index.html")
            for gone in ("<!-- moderntex-cta -->", "Writing LaTeX on a Mac?", "waitlist-section mt-cta", "From the maker of these tools"):
                self.assertNotIn(gone, page, f"{slug}: {gone}")

    def test_pages_are_exactly_what_the_generator_writes(self):
        for slug in TOOL_DIRS:
            page = read_site(f"tools/{slug}/index.html")
            self.assertEqual(T.rewrite(slug, page), page, slug)

    def test_copy_is_plain(self):
        for slug in T.OFFERS:
            card = html.unescape(CARD.search(read_site(f"tools/{slug}/index.html")).group(0))
            self.assertNotRegex(card, EMOJI, slug)
            self.assertNotIn("—", card, slug)
            self.assertNotIn("&mdash;", card, slug)
            self.assertNotIn("!", re.sub(r"<[^>]+>", "", card), slug)
            self.assertNotRegex(card, r"(?i)\b(discount|% off|bundle|HIPAA|compliant with|guarantee|trusted by)\b", slug)

    def test_price_and_limit_lines_match_the_product_pages(self):
        must = {
            "moderntex": ["$19.99 once, after a free 7-day trial", "macOS 14"],
            "tapefolio": ["$29.99", "7 days", "macOS 26 or later on a Mac with Apple silicon", "It will mishear words"],
            "outbound-veil": ["$14.99", "7 days", "macOS 14 or later", "It will miss some things", "not a compliance product"],
            "vitae": ["Free for 7 days, then $24.99 once", "macOS 15 Sequoia or later"],
            "modernpaper": ["$49", "Try it free for 7 days", "Needs macOS 14 or later"],
            "lenscrib": ["$19.99", "7 days", "macOS 14 or later", "Apple silicon", "visible text", "model release"],
        }
        for app, phrases in must.items():
            page = text_of(f"{PAGE.get(app, app)}/index.html")
            for p in phrases:
                self.assertIn(p, page, f"{app}: {p}")

    def test_every_claim_is_still_stated_on_the_product_page(self):
        evidence = {
            "latex-to-pdf": ("moderntex", ["so there is no server compile timeout", "Live mode keeps the PDF in sync as you type"]),
            "latex-diff": ("moderntex", ["Take a snapshot at any point and compare any two in a diff"]),
            "bib-validator": ("moderntex", ["Clearer bibliography build errors, pointing at the .bib line", "search your .bib files by author, title or key"]),
            "bib-builder": ("moderntex", ["search your .bib files by author, title or key"]),
            "citation-generator": ("moderntex", ["search your .bib files by author, title or key"]),
            "pdf-citation-generator": ("modernpaper", ["Highlights, notes and drawings", "A search index across your PDFs", "OCR so scanned articles search like any other file"]),
            "caption-safe-zone-checker": ("lenscrib", ["drafts a title, a description and keywords for each photo", "writes them into your image files", "visible text such as signs and brands", "faces that need a model release"]),
            "stock-keyword-checker": ("lenscrib", ["drafts a title, a description and keywords for each photo on your Mac", "Your photos stay on your Mac until you upload them to an agency"]),
            "alt-text-generator": ("lenscrib", ["drafts a title, a description and keywords for each photo on your Mac", "Your photos stay on your Mac until you upload them to an agency"]),
            "lecture-video-to-slides": ("modernpaper", ["Highlights, notes and drawings", "OCR so scanned articles"]),
            "reference-converter": ("moderntex", ["search your .bib files by author, title or key"]),
            "word-to-latex": ("moderntex", ["lists your files in a sidebar", "jumps between chapters and sections", "Live mode keeps the PDF in sync", "explains compile errors in plain language"]),
            "latex-table-generator": ("moderntex", ["Table Editor", "Paste cells from Excel or Google Sheets", "drag the column edges", "in the booktabs style"]),
            "equation-renderer": ("moderntex", ["Live mode keeps the PDF in sync as you type", "explains compile errors in plain language"]),
            "thesis-format-checker": ("moderntex", ["Does it work for a dissertation?", "jumps between chapters and sections"]),
            "arxiv-latex-cleaner": ("moderntex", ["looks at anonymity, page limits, references and figures", "Project as ZIP collects the main file"]),
            "camera-ready-checker": ("moderntex", ["looks at anonymity, page limits, references and figures", "Project as ZIP collects the main file"]),
            "submission-checklist": ("moderntex", ["looks at anonymity, page limits, references and figures", "Project as ZIP collects the main file"]),
            "transcript-cleaner": ("tapefolio", ["transcribes interview and meeting recordings on your Mac", "labels the speakers", "replace names and other identifiers", "Your files are not uploaded", "It will mishear words"]),
            "metadata-cleaner": ("outbound-veil", ["checks what you type for personal information", "Names, street addresses, phone numbers", "Card numbers", "ChatGPT and claude.ai prompt boxes in Chrome", "Penpause never sends that text anywhere"]),
            "anonymity-check": ("outbound-veil", ["checks what you type for personal information", "Names, street addresses, phone numbers", "Government and tax"]),
            "pii-checker": ("outbound-veil", ["checks what you type for personal information", "It runs in the Mac menu bar", "Names, street addresses", "ChatGPT and claude.ai prompt boxes in Chrome", "It will miss some things"]),
            "academic-email-signature": ("vitae", ["your CV fills itself from your records"]),
            "resume-review": ("vitae", ["imports it from Word, PDF, RTF, ODT, or a web page", "your CV fills itself from your records", "Export to PDF, Word, LaTeX, rich text, HTML or Markdown"]),
        }
        self.assertEqual(set(evidence), set(T.OFFERS))
        for slug, (app, phrases) in evidence.items():
            page = text_of(f"{PAGE.get(app, app)}/index.html")
            for p in phrases:
                self.assertIn(p.lower(), page.lower(), f"{slug}: {p}")


if __name__ == "__main__":
    unittest.main()
