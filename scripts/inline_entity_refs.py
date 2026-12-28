#!/usr/bin/env python3
"""Inline the Person and Organization nodes that pages cite only by @id.

Many pages write `"author": { "@id": "https://purplelink.llc/about/#person" }` and
`"publisher": { "@id": "https://purplelink.llc/#organization" }`. Those nodes are defined
on /about/ and on the home page, not on the page itself, and parsers that read one page
at a time (Google's page-level checks, AI crawlers) see an author with no name.

This script replaces such a bare reference with a small inline node (@type, @id, name,
url) wherever the page does not already define that @id in its own JSON-LD. The text is
edited in place, so the rest of each block keeps its formatting. Run it again after
adding pages; it is idempotent.

    python3 scripts/inline_entity_refs.py          # rewrite site/**/*.html
    python3 scripts/inline_entity_refs.py --check  # exit 1 if any page still needs it
"""
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent / "site"
PERSON = "https://purplelink.llc/about/#person"
ORG = "https://purplelink.llc/#organization"
# Facts copied from the canonical nodes in site/about/index.html and site/index.html.
INLINE = {
    PERSON: '{ "@type": "Person", "@id": "%s", "name": "Benjamin M. Ampel", "url": "https://purplelink.llc/about/" }' % PERSON,
    ORG: '{ "@type": "Organization", "@id": "%s", "name": "Purplelink LLC", "url": "https://purplelink.llc/" }' % ORG,
}
BLOCK = re.compile(r'(<script type="application/ld\+json">)(.*?)(</script>)', re.S)
REF = {i: re.compile(r'\{\s*"@id"\s*:\s*"%s"\s*\}' % re.escape(i)) for i in INLINE}


def defined_ids(blocks):
    """@ids that the page itself defines with more than just the @id."""
    found = set()

    def walk(n):
        if isinstance(n, dict):
            if "@id" in n and len(n) > 1:
                found.add(n["@id"])
            for v in n.values():
                walk(v)
        elif isinstance(n, list):
            for v in n:
                walk(v)

    for b in blocks:
        try:
            walk(json.loads(b))
        except ValueError:
            pass
    return found


def fix(html):
    blocks = [m.group(2) for m in BLOCK.finditer(html)]
    if not blocks:
        return html, 0
    have = defined_ids(blocks)
    count = 0

    def sub_block(m):
        nonlocal count
        body = m.group(2)
        for i, rx in REF.items():
            if i in have:
                continue
            body, n = rx.subn(INLINE[i], body)
            count += n
        return m.group(1) + body + m.group(3)

    out = BLOCK.sub(sub_block, html)
    if count:
        for b in (m.group(2) for m in BLOCK.finditer(out)):
            json.loads(b)  # refuse to write a block that no longer parses
    return out, count


def main():
    check = "--check" in sys.argv
    pages = total = 0
    for p in sorted(ROOT.rglob("*.html")):
        html = p.read_text(encoding="utf-8")
        new, n = fix(html)
        if n:
            pages += 1
            total += n
            if not check:
                p.write_text(new, encoding="utf-8")
    verb = "need" if check else "fixed"
    print(f"{verb}: {total} references on {pages} pages")
    return 1 if (check and total) else 0


if __name__ == "__main__":
    sys.exit(main())
