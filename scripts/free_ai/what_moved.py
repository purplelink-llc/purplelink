#!/usr/bin/env python3
"""Outside leads for the dashboard's "What changed and why" card (analysis_changed.json).

For each unusual day or shift on a series that outside events can move (AI assistant referrals, search, YouTube,
TikTok, Instagram, the Chrome Web Store, Steam), search the web (Exa, else Tavily) for public news from that week and
attach up to three links as row["outside"]. A link near a shift is a lead, not an explanation, same as a logged change.

What is sent: a fixed public topic and the month, for example "Google search ranking update December 2026". Never a
figure, a product's numbers, a customer, or the anomaly text. Series with no public topic (revenue, tool runs, sales)
are skipped. Results are cached per query for 7 days, and at most --max-calls searches run each time (default 4).
With no Exa or Tavily key it changes nothing.

  what_moved.py [--data ~/.purplelink/traffic/artifact-data] [--max-calls 4] [--dry-run]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import free_ai  # noqa: E402

# First match wins. {month} becomes "December 2026".
TOPICS = [
    (r"AI assistant|ChatGPT|Perplexity|Gemini|Copilot", "ChatGPT Perplexity AI search referral traffic change {month}"),
    (r"YouTube", "YouTube Shorts recommendation algorithm change {month}"),
    (r"TikTok", "TikTok For You feed reach change {month}"),
    (r"Instagram|Facebook|Threads|Meta", "Instagram Reels reach algorithm change {month}"),
    (r"Bluesky|Mastodon|LinkedIn", "social media referral traffic change {month}"),
    (r"Web Store|extension", "Chrome Web Store listing ranking change {month}"),
    (r"Steam|RubbleFront", "Steam store traffic change indie games {month}"),
    (r"Google|[Ss]earch|organic|Bing", "Google search ranking update {month}"),
]
CACHE_DAYS = 7


def clean(text, limit: int) -> str:
    """Search results are other people's text that later sessions read: drop control and zero-width characters, cap."""
    t = re.sub(r"[\u0000-\u001f\u007f\u200b-\u200f\u2028-\u202e\u2060-\u206f]", " ", str(text or ""))
    return re.sub(r"\s+", " ", t).strip()[:limit]


def topic_query(series: str, date: str) -> str | None:
    try:
        month = dt.date.fromisoformat(date).strftime("%B %Y")
    except ValueError:
        return None
    for pat, tmpl in TOPICS:
        if re.search(pat, series or ""):
            return tmpl.format(month=month)
    return None


def _near(published: str, date: str, days: int = 14) -> bool:
    """Keep a result dated within `days` of the anomaly; keep undated ones (search engines often omit the date)."""
    if not published:
        return True
    try:
        p = dt.date.fromisoformat(published[:10])
        return abs((p - dt.date.fromisoformat(date)).days) <= days
    except ValueError:
        return True


def enrich(rows: list[dict], search_fn=None, cache: dict | None = None, max_calls: int = 4, now: float | None = None) -> dict:
    """Add row['outside'] (list of {title, url, published, provider}) in place. Returns counts."""
    search_fn = search_fn or (lambda q: free_ai.search(q, purpose="dashboard what moved", public=True, num=6))
    cache = cache if cache is not None else {}
    now = now or time.time()
    st = {"rows": len(rows), "skipped_topic": 0, "from_cache": 0, "searched": 0, "no_answer": 0}
    for r in rows:
        q = topic_query(r.get("series", ""), r.get("date", ""))
        if not q:
            st["skipped_topic"] += 1
            continue
        hit = cache.get(q)
        if hit and now - hit.get("at", 0) < CACHE_DAYS * 86400:
            res = hit
            st["from_cache"] += 1
        elif st["searched"] < max_calls:
            st["searched"] += 1
            got = search_fn(q)
            if not got:
                st["no_answer"] += 1
                continue
            res = {"at": now, "provider": got["provider"],
                   "results": [{"title": clean(x.get("title"), 160), "url": clean(x.get("url"), 500),
                                "published": clean(x.get("published"), 30)} for x in got["results"]]}
            cache[q] = res
        else:
            continue
        links = [dict(x, provider=res["provider"]) for x in res["results"] if _near(x.get("published", ""), r["date"])]
        r["outside"] = links[:3]
        r["outsideQuery"] = q
    return st


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--data", default=str(Path.home() / ".purplelink/traffic/artifact-data"))
    ap.add_argument("--max-calls", type=int, default=4)
    ap.add_argument("--dry-run", action="store_true", help="print the queries; no search, no write")
    a = ap.parse_args(argv)
    path = Path(a.data) / "analysis_changed.json"
    try:
        rows = json.loads(path.read_text())
    except (OSError, ValueError) as e:
        print(f"what_moved: no analysis_changed.json ({type(e).__name__}); nothing to do")
        return 0
    if a.dry_run:
        for r in rows:
            print(f"{r.get('series')}: {topic_query(r.get('series', ''), r.get('date', '')) or '(no public topic)'}")
        return 0
    cache_path = free_ai.state_dir() / "what-moved-cache.json"
    try:
        cache = json.loads(cache_path.read_text())
    except (OSError, ValueError):
        cache = {}
    st = enrich(rows, cache=cache, max_calls=a.max_calls)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps({q: v for q, v in cache.items() if time.time() - v.get("at", 0) < 60 * 86400}, indent=1))
    tmp = path.with_suffix(f".tmp{os.getpid()}")
    tmp.write_text(json.dumps(rows, indent=1))
    os.replace(tmp, path)
    print("what_moved: " + ", ".join(f"{k} {v}" for k, v in st.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
