#!/usr/bin/env python3
"""Keep the ModernTex release counts on /moderntex/ equal to its own release list.

The release list (<ol class="release-list">) is the source of truth: one <li> per public update, newest first.
From it this script writes two things:
  - the list heading, "Sixty-nine updates since launch on September 4"
  - the proof line under the buy buttons, between <!-- release-proof:start --> and <!-- release-proof:end -->

The launch date is read from the heading's existing "since launch on <Month D>" text, because the 1.0.0 launch
itself is not a list entry. Run with --check to fail (exit 1) when the page is stale.
"""
import re
import sys
from datetime import date
from pathlib import Path

PAGE = Path(__file__).resolve().parent.parent / "site" / "moderntex" / "index.html"

ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
        "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def words(n):
    """Spell 0..999 the way the page writes counts ("sixty-seven", "one hundred and four")."""
    if n < 20:
        return ONES[n]
    if n < 100:
        return TENS[n // 10] + ("" if n % 10 == 0 else "-" + ONES[n % 10])
    if n < 1000:
        rest = n % 100
        return ONES[n // 100] + " hundred" + ("" if rest == 0 else " and " + words(rest))
    raise ValueError("count over 999")


def human_date(iso):
    d = date.fromisoformat(iso)
    return d.strftime("%B ") + str(d.day)


def render(html):
    lst = re.search(r'<ol class="release-list"[^>]*>(.*?)</ol>', html, re.S)
    if not lst:
        raise SystemExit("release list not found on " + str(PAGE))
    entries = re.findall(r'<li><time datetime="(\d{4}-\d{2}-\d{2})">[^<]*</time><strong>([^<]+)</strong>', lst.group(1))
    if not entries:
        raise SystemExit("release list is empty")
    count = len(entries)
    latest_date, latest_version = entries[0]

    head = re.search(r'(<h3 class="release-strip-head">)[^<]*?since launch on ([A-Z][a-z]+ \d{1,2})(</h3>)', html)
    if not head:
        raise SystemExit("release list heading not found")
    launch = head.group(2)
    new_head = head.group(1) + words(count).capitalize() + " updates since launch on " + launch + head.group(3)
    html = html[:head.start()] + new_head + html[head.end():]

    line = ('<!-- release-proof:start --><p class="buy-proof buy-releases">' + str(count) + " updates since launch on "
            + launch + ". The latest, " + latest_version + ", came out " + human_date(latest_date)
            + '. <a href="#changelog">See every update</a></p><!-- release-proof:end -->')
    block = re.search(r"<!-- release-proof:start -->.*?<!-- release-proof:end -->", html, re.S)
    if not block:
        raise SystemExit("release-proof markers not found")
    return html[:block.start()] + line + html[block.end():]


def main():
    check = "--check" in sys.argv[1:]
    old = PAGE.read_text(encoding="utf-8")
    new = render(old)
    if new == old:
        print("release proof: up to date")
        return 0
    if check:
        print("release proof: /moderntex/ is stale; run python3 scripts/gen_release_proof.py", file=sys.stderr)
        return 1
    PAGE.write_text(new, encoding="utf-8")
    print("release proof: updated /moderntex/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
