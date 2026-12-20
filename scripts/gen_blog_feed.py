#!/usr/bin/env python3
"""Write the site's Atom feeds. The name is historical: it started with the blog feed and the build runs it by name.

  site/blog/feed.xml       blog posts (the digest has its own feed)
  site/guides/feed.xml     guides, newest first
  site/tools/feed.xml      free tools, most recently updated first
  site/changelog/feed.xml  the latest changelog entries

Every entry comes from the page itself (JSON-LD headline, dates and description, the meta description, the
sitemap's lastmod, or the changelog entry's own date, heading and text), so the feeds can't drift from the pages.

  python3 scripts/gen_blog_feed.py            write all four
  python3 scripts/gen_blog_feed.py --check    exit 1 if a committed feed differs from what would be written
"""
from __future__ import annotations

import html
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
BLOG = SITE / "blog"
OUT = BLOG / "feed.xml"
BASE = "https://purplelink.llc"
AUTHOR = "Benjamin Ampel"
CHANGELOG_ENTRIES = 60
SUMMARY_CHARS = 400


def ld_items(raw: str):
    for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', raw, re.S):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        for item in data.get("@graph", [data]) if isinstance(data, dict) else data:
            if isinstance(item, dict):
                yield item


def meta_description(raw: str) -> str:
    m = re.search(r'<meta name="description" content="([^"]*)"', raw)
    return html.unescape(m.group(1)) if m else ""


def page_title(raw: str, fallback: str) -> str:
    m = re.search(r"<title>(.*?)</title>", raw, re.S)
    return re.sub(r"\s*\|.*$", "", html.unescape(m.group(1)).strip()) if m else fallback


def noindex(raw: str) -> bool:
    return bool(re.search(r'<meta name="robots" content="[^"]*noindex', raw))


def post_meta(page: Path, section: str = "blog") -> dict | None:
    """A blog post or guide: needs a datePublished in its JSON-LD."""
    raw = page.read_text(encoding="utf-8")
    if noindex(raw):
        return None
    info: dict = {}
    for item in ld_items(raw):
        if item.get("datePublished"):
            info.setdefault("title", item.get("headline", "") or item.get("name", ""))
            info.setdefault("published", item["datePublished"])
            info.setdefault("updated", item.get("dateModified") or item["datePublished"])
            info.setdefault("summary", item.get("description", ""))
    if "published" not in info:
        return None
    if not info.get("title"):
        info["title"] = page_title(raw, page.parent.name)
    if not info.get("summary"):
        info["summary"] = meta_description(raw)
    info["url"] = f"{BASE}/{section}/{page.parent.name}/"
    return info


def sitemap_lastmod() -> dict:
    sm = SITE / "sitemap.xml"
    if not sm.exists():
        return {}
    text = sm.read_text(encoding="utf-8")
    return dict(re.findall(r"<loc>([^<]+)</loc>\s*<lastmod>([^<]+)</lastmod>", text))


def tool_meta(page: Path, lastmod: dict) -> dict | None:
    """A tool page: dated by its WebApplication dateModified, else by the sitemap."""
    raw = page.read_text(encoding="utf-8")
    if noindex(raw):
        return None
    url = f"{BASE}/tools/{page.parent.name}/"
    name, updated = "", ""
    for item in ld_items(raw):
        if item.get("@type") in ("WebApplication", "SoftwareApplication", "WebPage") and not name:
            name = item.get("name", "")
            updated = item.get("dateModified", "") or updated
    updated = updated or lastmod.get(url, "")
    if not updated:
        return None
    m = re.search(r"<h1[^>]*>(.*?)</h1>", raw, re.S)
    h1 = html.unescape(re.sub(r"<[^>]+>", "", m.group(1))).strip() if m else ""
    return {"title": name or h1 or page_title(raw, page.parent.name), "updated": updated,
            "summary": meta_description(raw), "url": url}


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def plain(fragment: str) -> str:
    text = re.sub(r"<[^>]+>", "", fragment)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def shorten(s: str) -> str:
    if len(s) <= SUMMARY_CHARS:
        return s
    cut = s[:SUMMARY_CHARS].rsplit(" ", 1)[0].rstrip(",;:")
    return cut + " ..."


def changelog_day(text: str) -> str:
    """"December 8, 2026", or "May 2026" for the early month-only entries (dated the 1st)."""
    text = text.strip()
    for fmt in ("%B %d, %Y", "%B %Y"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass
    raise ValueError(f"changelog date not understood: {text!r}")


def changelog_entries() -> list[dict]:
    raw = (SITE / "changelog" / "index.html").read_text(encoding="utf-8")
    out, seen = [], set()
    for block in re.findall(r'<div class="changelog-entry">(.*?)</div>\s*</div>', raw, re.S):
        d = re.search(r'<span class="changelog-date">([^<]+)</span>', block)
        h = re.search(r"<h2>(.*?)</h2>", block, re.S)
        if not (d and h):
            continue
        day = changelog_day(d.group(1))
        title = plain(h.group(1))
        tag = re.search(r'<span class="changelog-tag[^"]*">([^<]+)</span>', block)
        body = " ".join(plain(p) for p in re.findall(r"<p>(.*?)</p>", block, re.S))
        key = f"{day}-{slug(title)}"
        n = 2
        while key in seen:  # two entries with the same day and heading still get their own id
            key = f"{day}-{slug(title)}-{n}"
            n += 1
        seen.add(key)
        out.append({"title": f"{tag.group(1).strip()}: {title}" if tag else title, "published": day,
                    "updated": day, "summary": shorten(body), "url": f"{BASE}/changelog/", "id": f"{BASE}/changelog/#{key}"})
    out.sort(key=lambda e: e["published"], reverse=True)  # stable: same-day entries keep page order
    return out[:CHANGELOG_ENTRIES]


def stamp(day: str) -> str:
    return day if "T" in day else f"{day}T12:00:00Z"


def render(title: str, subtitle: str, section: str, items: list[dict]) -> str:
    updated = max((stamp(p["updated"]) for p in items), default="2026-01-01T12:00:00Z")
    entries = ""
    for p in items:
        entry_id = p.get("id", p["url"])
        published = f"\n    <published>{stamp(p['published'])}</published>" if p.get("published") else ""
        entries += f"""
  <entry>
    <title>{escape(p['title'])}</title>
    <link href="{escape(p['url'])}"/>
    <id>{escape(entry_id)}</id>{published}
    <updated>{stamp(p['updated'])}</updated>
    <summary>{escape(p['summary'])}</summary>
  </entry>"""
    return f"""<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>{escape(title)}</title>
  <subtitle>{escape(subtitle)}</subtitle>
  <link href="{BASE}/{section}/feed.xml" rel="self"/>
  <link href="{BASE}/{section}/"/>
  <id>{BASE}/{section}/</id>
  <updated>{updated}</updated>
  <author><name>{AUTHOR}</name></author>{entries}
</feed>
"""


def build() -> dict[Path, tuple[str, int]]:
    posts = [m for page in sorted(BLOG.glob("*/index.html")) if page.parent.name != "digest"
             for m in [post_meta(page)] if m]
    posts.sort(key=lambda p: (p["published"], p["url"]), reverse=True)

    guides = [m for page in sorted((SITE / "guides").glob("*/index.html")) for m in [post_meta(page, "guides")] if m]
    guides.sort(key=lambda p: (p["published"], p["url"]), reverse=True)

    lastmod = sitemap_lastmod()
    tools = [m for page in sorted((SITE / "tools").glob("*/index.html")) for m in [tool_meta(page, lastmod)] if m]
    tools.sort(key=lambda p: (p["updated"], p["url"]), reverse=True)

    log = changelog_entries()
    return {
        OUT: (render("Purplelink blog", "Notes from a one-person studio making tools for academic researchers.", "blog", posts), len(posts)),
        SITE / "guides" / "feed.xml": (render("Purplelink guides", "Step-by-step guides for LaTeX, academic writing and Mac apps.", "guides", guides), len(guides)),
        SITE / "tools" / "feed.xml": (render("Purplelink free tools", "Free tools for researchers, most recently updated first.", "tools", tools), len(tools)),
        SITE / "changelog" / "feed.xml": (render("Purplelink changelog", "Releases and updates across Purplelink's apps and site.", "changelog", log), len(log)),
    }


def main() -> None:
    check = "--check" in sys.argv[1:]
    stale = []
    for path, (text, count) in build().items():
        rel = path.relative_to(ROOT)
        if check:
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                stale.append(str(rel))
            continue
        path.write_text(text, encoding="utf-8")
        print(f"wrote {rel} ({count} entries)")
    if stale:
        print("stale feeds: " + ", ".join(stale) + " (run python3 scripts/gen_blog_feed.py)")
        sys.exit(1)


if __name__ == "__main__":
    main()
