#!/usr/bin/env python3
"""Remove /* comments */ from every stylesheet under site/ at build time.

About a third of the gzipped styles.css (the render-blocking stylesheet on every page) is comments. The source keeps
them; the Netlify build container strips them before fingerprint_assets.py hashes the files, so the published CSS
is smaller and the rules are exactly the same.

Kept as they are: strings ('...' and "..." with backslash escapes), unquoted url(...) bodies, and /*! ... */
comments (licence notices). The CSS tokenizer drops a comment without producing a token, so a space in its place
could change meaning (`a/**/.b` is `a.b`, not `a .b`). Where removing it would let the characters on each side merge
into one token, an empty /**/ is kept instead.

Usage:
  python3 scripts/strip_css_comments.py            # rewrite site/**/*.css in place (build container only)
  python3 scripts/strip_css_comments.py --check    # report what would be saved, write nothing
"""
from __future__ import annotations

import argparse
import gzip
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
SKIP_PARTS = {"node_modules"}


def _joins(a: str, b: str) -> bool:
    """True when a and b, written side by side, could merge into one token (so the comment cannot simply go)."""
    if not a or not b or a.isspace() or b.isspace():
        return False
    word = lambda c: c.isalnum() or c in "-_\\%#.@" or ord(c) > 127
    return word(a) and word(b)


def strip_comments(css: str) -> str:
    out: list[str] = []
    i, n = 0, len(css)
    while i < n:
        c = css[i]
        if c in "\"'":
            j = i + 1
            while j < n and css[j] != c:
                if css[j] == "\\":
                    j += 1
                elif css[j] == "\n":
                    break  # unterminated string: CSS ends it at the newline
                j += 1
            j = min(j + 1, n)
            out.append(css[i:j])
            i = j
        elif css.startswith("url(", i) or css.startswith("URL(", i):
            k = i + 4
            while k < n and css[k] in " \t\n\r\f":
                k += 1
            if k < n and css[k] in "\"'":
                out.append(css[i:k])  # quoted url: the string branch takes it from here
                i = k
            else:
                j = css.find(")", k)
                j = n if j == -1 else j + 1
                out.append(css[i:j])
                i = j
        elif css.startswith("/*", i):
            end = css.find("*/", i + 2)
            end = n if end == -1 else end + 2
            if css.startswith("/*!", i):
                out.append(css[i:end])
            else:
                prev = out[-1][-1] if out and out[-1] else ""
                nxt = css[end] if end < n else ""
                if _joins(prev, nxt):
                    out.append("/**/")
            i = end
        else:
            j = i + 1
            while j < n and css[j] not in "\"'/uU":
                j += 1
            out.append(css[i:j])
            i = j
    text = "".join(out)
    # Lines left holding only whitespace where a comment block stood are dropped.
    lines = text.split("\n")
    kept = [ln for ln in lines if ln.strip()]
    return "\n".join(kept) + ("\n" if text.endswith("\n") else "")


def stylesheets() -> list[Path]:
    return sorted(p for p in SITE.rglob("*.css") if not SKIP_PARTS & set(p.relative_to(SITE).parts))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="report savings, write nothing")
    args = ap.parse_args()
    before = after = gz_before = gz_after = changed = 0
    for path in stylesheets():
        src = path.read_text(encoding="utf-8")
        new = strip_comments(src)
        before += len(src.encode()); after += len(new.encode())
        gz_before += len(gzip.compress(src.encode(), 9)); gz_after += len(gzip.compress(new.encode(), 9))
        if new != src:
            changed += 1
            if not args.check:
                path.write_text(new, encoding="utf-8")
    verb = "would strip" if args.check else "stripped"
    print(f"strip_css_comments: {verb} {changed} files, {before/1024:.0f} -> {after/1024:.0f} KB raw, "
          f"{gz_before/1024:.0f} -> {gz_after/1024:.0f} KB gzip")
    return 0


if __name__ == "__main__":
    sys.exit(main())
