#!/usr/bin/env python3
"""The tool rail: the left-hand list of every free tool, stamped onto each /tools/<slug>/ landing page.

This file is the single list of tool groups, tools and the app each tool page points to. apply_layout.py calls
with_tool_rail() on every build, so a page always carries the current rail, and gen_converter_pages.py (which copies
its header from /tools/metadata-cleaner/) cannot leave a stale one behind. The rail sits between </header> and <main>,
outside <main>, so tool_offers.py and add_related_links.py (which anchor inside <main>) never see it.

Behaviour (folding, filter, collapse, drawer, prefetch) lives in
site/tools/shell.js; layout in site/tools/shell.css.

App pairings: the four apps from tool_offers.py, the converter cross-links already on the converter pages
(Née, Mac Suite, Keyfeel), and Ben's 2026-12-08 approvals (ModernPaper for the PDF tools, ModernTex for
latex-to-word / abstract-checker / word-counter, Lenscrib for stock-keyword-cleaner, Paper Review for the
submission helpers). Card copy restates each product page's own description and price; no discounts, bundles or
social proof (tool_offers.py rules).
"""
import re
from html import escape

OPEN = "<!-- tools-rail -->"
CLOSE = "<!-- /tools-rail -->"
CSS_TAG = '    <link rel="stylesheet" href="/tools/shell.css">\n'
JS_TAG = '    <script src="/tools/shell.js" defer></script>\n'

# Small 20x20 line icons, one per group. Shown alone when the rail is collapsed.
ICONS = {
    "recent": '<circle cx="10" cy="10" r="6.5"/><path d="M10 6.5V10l2.5 1.5"/>',
    "latex": '<path d="M4.5 15.5l1-3.5 7.5-7.5 2.5 2.5-7.5 7.5z"/><path d="M11.5 6l2.5 2.5"/>',
    "convert": '<path d="M4 7.5h11M12 4.5l3 3-3 3"/><path d="M16 12.5H5M8 9.5l-3 3 3 3"/>',
    "cites": '<path d="M6 3.5h8v13l-4-3-4 3z"/>',
    "submit": '<circle cx="10" cy="10" r="6.5"/><path d="M7.2 10.2l2 2 3.8-4"/>',
    "review": '<path d="M5.5 3.5h6l3 3v10h-9z"/><path d="M8 10h4.5M8 13h3"/>',
    "files": '<rect x="3.5" y="4.5" width="13" height="11" rx="1.5"/><path d="M4 14l4-4 3 3 2-2 3 3"/>',
    "social": '<rect x="3.5" y="4.5" width="13" height="11" rx="1.5"/><path d="M8.5 7.8l3.5 2.2-3.5 2.2z"/>',
    "design": '<circle cx="8" cy="8" r="4"/><rect x="9.5" y="9.5" width="7" height="7" rx="1"/>',
    "privacy": '<path d="M10 3.5l5.5 2v4.5c0 3.5-2.5 5.5-5.5 6.5-3-1-5.5-3-5.5-6.5V5.5z"/>',
    "util": '<rect x="4" y="4" width="5" height="5" rx="1"/><rect x="11" y="4" width="5" height="5" rx="1"/>'
            '<rect x="4" y="11" width="5" height="5" rx="1"/><rect x="11" y="11" width="5" height="5" rx="1"/>',
}

# (key, label, [(slug, name)]). Same groups and order as /tools/; a slug is a folder under site/tools/.
GROUPS = [
    ("latex", "Write in LaTeX", [
        ("latex-to-pdf", "LaTeX to PDF"), ("latex-diff", "LaTeX Diff"), ("equation-renderer", "Equation Renderer"),
        ("latex-table-generator", "LaTeX Table Generator")]),
    ("convert", "Convert between formats", [
        ("latex-to-word", "LaTeX to Word"), ("word-to-latex", "Word to LaTeX"),
        ("markdown-to-pdf", "Markdown to PDF or Word"), ("file-to-markdown", "File to Markdown"),
        ("pdf-structure", "PDF to Structured Data"),
        ("lecture-video-to-slides", "Lecture Video to Slides PDF")]),
    ("cites", "Citations and references", [
        ("bib-validator", "BibTeX Validator"), ("retraction-check", "Retraction Checker"),
        ("bib-builder", "BibTeX Builder"), ("citation-generator", "Citation Generator"),
        ("pdf-citation-generator", "PDF Citation Generator"), ("reference-converter", "Reference Converter")]),
    ("submit", "Before you submit", [
        ("submission-checklist", "Submission Checklist"), ("abstract-checker", "Abstract Checker"),
        ("thesis-format-checker", "Thesis Format Checker"), ("camera-ready-checker", "Camera-Ready PDF Checker"),
        ("reproducibility-checker", "Replication Package Checker"), ("arxiv-latex-cleaner", "arXiv LaTeX Cleaner"),
        ("response-letter-template", "Response Letter Template")]),
    ("review", "AI manuscript review", [
        ("paper-review", "Paper Review"), ("wording-review", "Wording Review"), ("response-review", "Response to Reviewers"),
        ("citation-gap", "Citation Gap Analysis"), ("anonymity-check", "Anonymity Check"),
        ("cover-letter", "Cover Letter"), ("resume-review", "Resume Review")]),
    ("files", "Convert files", [
        ("heic-to-jpg", "HEIC to JPG"), ("webp-to-png", "WebP to PNG"), ("png-to-jpg", "PNG to JPG"),
        ("avif-to-jpg", "AVIF to JPG"), ("tiff-to-jpg", "TIFF to JPG"), ("svg-to-png", "SVG to PNG"),
        ("png-to-icns", "PNG to ICNS"), ("icns-to-png", "ICNS to PNG"), ("png-to-ico", "PNG to ICO"),
        ("ico-to-png", "ICO to PNG"), ("image-to-base64", "Image to Base64"), ("jpg-to-pdf", "JPG to PDF"),
        ("pdf-to-jpg", "PDF to JPG"), ("pdf-to-text", "PDF to Text"), ("csv-to-xlsx", "CSV to XLSX"),
        ("xlsx-to-csv", "XLSX to CSV"), ("xlsx-to-json", "XLSX to JSON"), ("xlsx-to-latex", "Excel to LaTeX"),
        ("csv-to-json", "CSV to JSON"), ("json-to-csv", "JSON to CSV"), ("vtt-to-srt", "VTT to SRT"),
        ("srt-to-vtt", "SRT to VTT")]),
    ("design", "Make a logo", [("photo-to-logo", "Photo to Logo")]),
    ("social", "Video and social", [("caption-safe-zone-checker", "Caption Safe-Zone Checker")]),
    ("privacy", "Files and privacy", [
        ("pdf-tools", "PDF Tools"), ("metadata-cleaner", "Metadata Cleaner"),
        ("pdf-redaction-checker", "PDF Redaction Checker"), ("pii-checker", "PII Checker"),
        ("transcript-cleaner", "Transcript Cleaner")]),
    ("util", "Everyday utilities", [
        ("word-counter", "Word Counter"), ("academic-email-signature", "Academic Email Signature"),
        ("mac-keyboard-tester", "Mac Keyboard Tester"), ("keyboard-sound-test", "Keyboard Sound Test"),
        ("stock-keyword-cleaner", "Stock Keyword Cleaner"), ("stock-keyword-checker", "Stock Keyword Checker"),
        ("alt-text-generator", "Alt Text Generator"), ("ar-glasses-text-test", "AR Glasses Text Test")]),
]

APPS = {
    "moderntex": ("ModernTex", "/moderntex/", "/assets/moderntex-icon-2.webp",
                  "A native LaTeX editor for Mac, with a synced PDF preview and BibTeX autocomplete.",
                  "$19.99 once, after a free 7-day trial."),
    "modernpaper": ("ModernPaper", "/modernpaper/", "/assets/modernpaper-icon.webp",
                    "A Mac PDF reader and editor for academics: annotations, OCR, page tools and redaction.",
                    "$49 once, after a free 7-day trial."),
    "tapefolio": ("Tapefolio", "/tapefolio/", "/assets/tapefolio-icon-128.webp",
                  "Transcribes interviews on your Mac, with speaker labels. Nothing is uploaded.",
                  "$29.99 once, after a free 7-day trial."),
    "outbound-veil": ("Outbound Veil", "/outbound-veil/", "/assets/outbound-veil-icon.webp",
                      "Checks what you type for personal information before you send it.",
                      "$29.99 once, after a free 7-day trial."),
    "vitae": ("Vitae", "/vitae/", "/assets/vitae-icon.webp",
              "Tracks submissions, grants and co-authors on your Mac, then builds your CV.",
              "Free. Vitae Plus is optional, from $2.99 a month."),
    "nee": ("Née", "/nee/", "/assets/nee-icon-128.webp",
            "Converts images, PDFs, video, audio and documents on your Mac. Drag files onto an action.",
            "$14.99 once, after a free 7-day trial."),
    "suite": ("Mac Suite", "/suite/", "/assets/purplelink-mark.svg",
              "ModernTex, ModernPaper, Tapefolio, Née and six more Mac apps, plus Vitae Plus, for life.",
              "$99.99 once, with a 14-day refund."),
    "keyfeel": ("Keyfeel", "/keyfeel/", "/assets/keyfeel-icon-128.webp",
                "Plays recorded keyboard-switch sounds as you type, plus click sounds and scroll ticks.",
                "$9.99 once, after a free 7-day trial."),
    "lenscrib": ("Lenscrib", "/lenscrib/", "/assets/lenscrib-icon-128.webp",
                 "Drafts a title, description and keywords for each stock photo, and writes them into your files.",
                 "$19.99 once, after a free 7-day trial."),
    "lenses": ("Lenses", "/lenses/", "/assets/lenses-icon-128.webp",
               "Applies a sharp display mode, 120 Hz and an edge margin when AR glasses connect to a Mac, and puts the Mac back when you unplug.",
               "$4.99 once, after a free 7-day trial."),
    "paper-review": ("Paper Review", "/tools/paper-review/", "/assets/purplelink-mark.svg",
                     "Seven AI reviewers read your manuscript before you submit, and every reference is checked.",
                     "$14, $24 or $39. Ready in 4 to 8 minutes."),
}

APP_FOR = {
    # LaTeX writing
    "latex-to-pdf": "moderntex", "latex-diff": "moderntex", "equation-renderer": "moderntex",
    "latex-table-generator": "moderntex", "latex-to-word": "moderntex", "word-to-latex": "moderntex",
    "xlsx-to-latex": "moderntex",
    # Citations
    "bib-validator": "moderntex", "bib-builder": "moderntex", "citation-generator": "moderntex",
    "reference-converter": "moderntex",
    # Before you submit
    "submission-checklist": "moderntex", "abstract-checker": "moderntex", "thesis-format-checker": "moderntex",
    "camera-ready-checker": "moderntex", "word-counter": "moderntex", "arxiv-latex-cleaner": "moderntex",
    "reproducibility-checker": "paper-review", "response-letter-template": "paper-review",
    "citation-gap": "paper-review", "cover-letter": "paper-review", "wording-review": "paper-review",
    # PDFs
    "markdown-to-pdf": "modernpaper", "file-to-markdown": "modernpaper", "pdf-structure": "modernpaper",
    "pdf-tools": "modernpaper", "pdf-citation-generator": "modernpaper", "lecture-video-to-slides": "modernpaper",
    # Privacy
    "metadata-cleaner": "outbound-veil", "pii-checker": "outbound-veil", "anonymity-check": "outbound-veil",
    "pdf-redaction-checker": "tapefolio", "transcript-cleaner": "tapefolio",
    # Records
    "academic-email-signature": "vitae", "resume-review": "vitae",
    # Converters
    "heic-to-jpg": "nee", "webp-to-png": "nee", "png-to-jpg": "nee", "avif-to-jpg": "nee", "tiff-to-jpg": "nee",
    "png-to-icns": "nee", "png-to-ico": "nee",
    "svg-to-png": "suite", "icns-to-png": "suite", "ico-to-png": "suite", "image-to-base64": "suite",
    "jpg-to-pdf": "suite", "pdf-to-jpg": "suite", "csv-to-xlsx": "suite", "xlsx-to-csv": "suite",
    "xlsx-to-json": "suite", "csv-to-json": "suite", "json-to-csv": "suite",
    "pdf-to-text": "tapefolio", "vtt-to-srt": "tapefolio", "srt-to-vtt": "tapefolio",
    # Other
    "mac-keyboard-tester": "keyfeel", "keyboard-sound-test": "keyfeel",
    "stock-keyword-cleaner": "lenscrib", "stock-keyword-checker": "lenscrib", "ar-glasses-text-test": "lenses", "caption-safe-zone-checker": "lenscrib", "alt-text-generator": "lenscrib",
    # paper-review, response-review (paid products themselves), retraction-check, photo-to-logo: no card.
}

SLUGS = [s for _, _, tools in GROUPS for s, _ in tools]
# Tools kept live for people with the link but left out of every other page's rail
# (hidden from search and navigation 2026-12-11, AdSense policy review).
HIDDEN = {"cover-letter"}
PAGE_RE = re.compile(r"^tools/([a-z0-9-]+)/index\.html$")
BLOCK_RE = re.compile(r"[ \t]*" + re.escape(OPEN) + r".*?" + re.escape(CLOSE) + r"\n", re.S)


def icon(key: str) -> str:
    return (f'<svg class="tool-rail-icon" aria-hidden="true" focusable="false" viewBox="0 0 20 20" width="20" '
            f'height="20" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" '
            f'stroke-linejoin="round">{ICONS[key]}</svg>')


def app_card(slug: str, i: str) -> str:
    key = APP_FOR.get(slug)
    if not key:
        return ""
    name, href, img, line, meta = APPS[key]
    url = f"{href}?utm_source=tool-{slug}&amp;utm_medium=tool&amp;utm_campaign={key}&amp;utm_content=rail"
    return (
        f'{i}  <aside class="tool-rail-app" aria-label="{escape(name)}, from the same studio">\n'
        f'{i}    <p class="tool-rail-app-by">From the same studio</p>\n'
        f'{i}    <a class="tool-rail-app-link" href="{url}" data-track="offer_click" data-track-meta="rail:{key}">\n'
        f'{i}      <img src="{img}" alt="" width="36" height="36" loading="lazy" decoding="async">\n'
        f'{i}      <span class="tool-rail-app-name">{escape(name)}</span>\n'
        f'{i}    </a>\n'
        f'{i}    <p class="tool-rail-app-line">{escape(line)}</p>\n'
        f'{i}    <p class="tool-rail-app-meta">{escape(meta)}</p>\n'
        f'{i}  </aside>\n'
    )


def rail_html(slug: str, i: str = "    ") -> str:
    out = [
        f"{i}{OPEN}\n",
        f'{i}<nav class="tool-rail" id="tool-rail" aria-label="Tools" data-tool-rail>\n',
        f'{i}  <div class="tool-rail-head">\n',
        f'{i}    <a class="tool-rail-title" href="/tools/">All tools</a>\n',
        f'{i}  </div>\n',
        f'{i}  <div class="tool-rail-groups">\n',
    ]
    for key, label, all_tools in GROUPS:
        tools = [(s, n) for s, n in all_tools if s not in HIDDEN or s == slug]
        here = any(s == slug for s, _ in tools)
        out.append(f'{i}    <div class="tool-rail-group" data-group="{key}"'
                   f'{" data-current" if here else ""}>\n')
        out.append(f'{i}      <p class="tool-rail-group-head" id="rail-h-{key}">{icon(key)}'
                   f'<span class="tool-rail-group-name">{escape(label)}</span>'
                   f'<span class="tool-rail-count">{len(tools)}</span></p>\n')
        out.append(f'{i}      <ul id="rail-g-{key}" aria-labelledby="rail-h-{key}">\n')
        for s, name in tools:
            cur = ' aria-current="page"' if s == slug else ""
            out.append(f'{i}        <li><a href="/tools/{s}/"{cur}>{escape(name)}</a></li>\n')
        out.append(f"{i}      </ul>\n{i}    </div>\n")
    out.append(f"{i}  </div>\n")
    out.append(app_card(slug, i))
    out.append(f"{i}</nav>\n{i}{CLOSE}\n")
    return "".join(out)


def rail_slug(rel: str):
    m = PAGE_RE.match(rel)
    return m.group(1) if m and m.group(1) in SLUGS else None


def with_tool_rail(rel: str, html: str) -> str:
    """Stamp the rail after </header> on a tool landing page (and link its CSS and JS); take it off anywhere else."""
    slug = rail_slug(rel)
    html = BLOCK_RE.sub("", html)
    if not slug:
        html = html.replace(CSS_TAG, "").replace(JS_TAG, "")
        return html
    m = re.search(r"</header>\n", html)
    if not m:
        return html
    html = html[:m.end()] + rail_html(slug) + html[m.end():]
    if "/tools/shell.css" not in html:
        html = re.sub(r'([ \t]*<link rel="stylesheet" href="/?styles\.css[^"]*">\n)',
                      lambda mm: mm.group(1) + CSS_TAG, html, count=1)
    if "/tools/shell.js" not in html:
        html = html.replace("</head>", JS_TAG + "</head>", 1) if "  </head>" not in html else \
            html.replace("  </head>", JS_TAG + "  </head>", 1)
    return html
