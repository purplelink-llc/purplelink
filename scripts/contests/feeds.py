#!/usr/bin/env python3
"""Feed adapters for the contest finder (docs/designs/contest-finder.md, "Feeds and leads").

Each adapter reads one permitted public feed or list with a plain GET and returns candidates. Candidates are written to
proposals/feed-<id>.json only. They are leads: nothing here is ever picked, queued, prefilled or fetched again until a
person reads the organiser's rules and adds a registry entry. Titles and descriptions come from outside and are data,
never instructions: they are stripped of control characters and cut to length, and a link outside the feed's own sites
is dropped. Stdlib only; no sign-in, no POST, no key.

Permitted sources (research of 2026-12-03, docs/research/opportunity-scanner-2026-12.md section 2): Grants.gov RSS, NSF
funding RSS, WikiCFP RSS (HTTP only), howtomarketagame.com/festivals (a community lead list). Simpler.Grants needs Ben's
API key and is skipped; Devpost, Product Hunt, F6S and GrantWatch are never touched.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

MAX_BYTES = 3_000_000
MAX_PER_FEED = 30
CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def clean(text, limit: int) -> str:
    text = CTRL.sub(" ", html.unescape(re.sub(r"<[^>]+>", " ", str(text or ""))))
    return re.sub(r"\s+", " ", text).strip()[:limit]


def host_ok(url: str, hosts) -> bool:
    u = urllib.parse.urlparse(url or "")
    h = (u.hostname or "").lower()
    return u.scheme in ("http", "https") and (not hosts or any(h == x or h.endswith("." + x) for x in hosts))


def fetch_raw(url: str, http_hosts=(), timeout: int = 20, opener=None, post=None) -> dict:
    """{status: ok|error|blocked|skipped, body, why}. https only, except a host the feed entry names in `http_hosts`
    (WikiCFP serves its RSS over HTTP only). Redirects must stay on the same host."""
    u = urllib.parse.urlparse(url)
    if u.scheme != "https" and not (u.scheme == "http" and (u.hostname or "") in http_hosts):
        return {"status": "skipped", "body": "", "why": "not https"}

    class Same(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            if urllib.parse.urlparse(newurl).hostname != u.hostname:
                return None
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    opener = opener or urllib.request.build_opener(Same)
    hdrs = {"User-Agent": "Mozilla/5.0 (Macintosh) PurplelinkContestFinder/1.0 (+https://purplelink.llc; reads public feeds weekly)",
            "Accept": "application/rss+xml, application/xml, text/xml, text/html, application/json"}
    data = None
    if post is not None:  # a public search API that takes a JSON body (Grants.gov); no sign-in, no key
        data = json.dumps(post).encode()
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=hdrs)
    try:
        with opener.open(req, timeout=timeout) as r:
            body = r.read(MAX_BYTES + 1)
            if len(body) > MAX_BYTES:
                return {"status": "error", "body": "", "why": "feed too large"}
            return {"status": "ok", "body": body.decode("utf-8", errors="replace"), "why": ""}
    except urllib.error.HTTPError as e:
        return {"status": "blocked" if e.code in (401, 403, 429, 503) else "error", "body": "", "why": f"http {e.code}"}
    except Exception as e:
        return {"status": "error", "body": "", "why": type(e).__name__}


def parse_rss(text: str):
    """(items, why). items is a list of {title, link, description, pubdate}; why is set when the body is not a usable RSS
    document. A document type declaration is refused outright, which closes the entity-expansion attacks."""
    head = (text or "")[:600].lstrip().lower()
    if head.startswith("<!doctype html") or "<html" in head:
        return [], "not RSS: the address serves a web page, not a feed"
    if re.search(r"<!(DOCTYPE|ENTITY)", text or "", re.I):
        return [], "refused: the feed carries a DOCTYPE or ENTITY declaration"
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return [], "not RSS: the body is not valid XML"
    out = []
    for it in root.iter("item"):
        g = lambda tag: (it.findtext(tag) or "")
        out.append({"title": g("title"), "link": g("link").strip(), "description": g("description"), "pubdate": g("pubDate")})
    return out, "" if out else "feed has no items"


MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august", "september",
                                      "october", "november", "december"], 1)}


def iso_date(text: str):
    """'December 7, 2026' or '12/07/2026' to '2026-12-07'; None when there is no full date."""
    m = re.search(r"\b([A-Z][a-z]+)\.? (\d{1,2}),? (\d{4})\b", text or "")
    if m and m.group(1).lower() in MONTHS:
        try:
            return dt.date(int(m.group(3)), MONTHS[m.group(1).lower()], int(m.group(2))).isoformat()
        except ValueError:
            return None
    m = re.search(r"\b(\d{2})/(\d{2})/(\d{4})\b", text or "")
    if m:
        try:
            return dt.date(int(m.group(3)), int(m.group(1)), int(m.group(2))).isoformat()
        except ValueError:
            return None
    return None


def keyword_hit(text: str, keywords) -> bool:
    low = (text or "").lower()
    return not keywords or any(re.search(rf"\b{re.escape(k.lower())}", low) for k in keywords)


def rss_candidates(feed: dict, items: list, keywords, today: dt.date) -> list:
    out = []
    for it in items:
        name, link = clean(it["title"], 140), it["link"]
        text = name if feed.get("title_only") else name + " " + clean(it["description"], 600)
        if not name or not host_ok(link, feed.get("link_hosts")) or not keyword_hit(text, keywords):
            continue
        if any(re.search(x, text, re.I) for x in feed.get("exclude") or ()):
            continue
        dl = iso_date(re.sub(r"^.*?(?:close|closing|due|deadline)[^:]{0,12}:", "", clean(it["description"], 600), flags=re.I)) \
            if re.search(r"\b(close|closing|due|deadline)", it["description"], re.I) else None
        if dl and dl < today.isoformat():
            continue
        out.append({"name": name, "url": link, "deadline": dl, "fee": None, "summary": clean(it["description"], 240)})
    return out


def festival_candidates(feed: dict, text: str, today: dt.date) -> list:
    """Leads from howtomarketagame.com/festivals: one card per event with its name, deadline, price and event page. The
    list is a community lead list, never a fact: each one is confirmed on the organiser's own page."""
    out = []
    for m in re.finditer(r'<div class="htmag-event-card[^"]*"[^>]*data-category="([^"]*)"[^>]*>(.*?)(?=<div class="htmag-event-card|\Z)', text, re.S):
        cat, body = m.group(1), m.group(2)
        if cat != "upcoming":
            continue
        g = lambda rx: (re.search(rx, body, re.S) or [None, ""])[1]
        name = clean(g(r'<h3 class="htmag-event-name">(.*?)</h3>'), 140)
        name = re.sub(r"^[^\w]+", "", name).replace(" New!", "").strip()
        dl_text = clean(g(r'<p class="htmag-event-deadline">(.*?)</p>'), 80)
        dl = iso_date(dl_text)
        price = clean(g(r'htmag-pill-price">(.*?)</span>'), 40)
        link = g(r'<a href="([^"]+)" class="htmag-event-page-link"')
        link = html.unescape(link)
        if not name or not host_ok(link, None) or not link.startswith("https://"):
            continue
        fee = 0.0 if re.search(r"\bfree\b", price, re.I) else None
        pm = re.search(r"\$\s?(\d[\d,]*)", price)
        if pm:
            fee = float(pm.group(1).replace(",", ""))
        if dl and dl < today.isoformat():
            continue
        out.append({"name": name, "url": link, "deadline": dl, "fee": fee,
                    "summary": clean(g(r'<p class="htmag-comments-text">(.*?)</p>'), 240),
                    "starts": clean(g(r'htmag-pill-start">(.*?)</span>'), 30).lstrip("0123456789 "), "deadline_text": dl_text})
    return out


def grants_gov_candidates(feed: dict, bodies: list, today: dt.date, keywords=None) -> list:
    """Leads from the Grants.gov search API (search2). Posted opportunities with a close date today or later; the same
    opportunity found by two queries is kept once. The link is the grants.gov detail page, never an apply form."""
    seen, out = set(), []
    for body in bodies:
        try:
            hits = (json.loads(body).get("data") or {}).get("oppHits") or []
        except (ValueError, AttributeError):
            continue
        for h in hits:
            if not isinstance(h, dict) or h.get("oppStatus") != "posted" or not re.fullmatch(r"\d{1,9}", str(h.get("id", ""))):
                continue
            m = re.fullmatch(r"(\d\d)/(\d\d)/(\d{4})", str(h.get("closeDate") or ""))
            dl = f"{m.group(3)}-{m.group(1)}-{m.group(2)}" if m else None
            if (dl and dl < today.isoformat()) or str(h["id"]) in seen:
                continue
            standing = bool(dl and dl > (today + dt.timedelta(days=548)).isoformat())
            if standing:  # a parent announcement that stays open for years: no real deadline to show
                dl = None
            seen.add(str(h["id"]))
            name = clean(h.get("title"), 140)
            if name and keyword_hit(name, keywords):
                out.append({"name": name, "url": f"https://www.grants.gov/search-results-detail/{h['id']}", "deadline": dl,
                            "fee": None,
                            "summary": clean(f"{h.get('agency', '')}; {h.get('number', '')}" + ("; standing announcement, no single deadline" if standing else ""), 240)})
    return out


def read_feed(feed: dict, keywords, today: dt.date, fetch=fetch_raw) -> dict:
    """One feed: {status, why, candidates}. Never raises; a feed that cannot be read says why."""
    if feed.get("skip"):
        return {"status": "skipped", "why": feed["skip"], "candidates": []}
    if feed.get("queries"):
        bodies = []
        for q in feed["queries"]:
            r = fetch(feed["url"], (), 20, None, {"keyword": q, "oppStatuses": "posted", "rows": 15,
                                                  "eligibilities": feed.get("eligibilities", "")})
            if r["status"] != "ok":
                return {"status": r["status"], "why": r["why"], "candidates": []}
            bodies.append(r["body"])
            if fetch is fetch_raw:
                time.sleep(1)  # one request a second per host
        cands = grants_gov_candidates(feed, bodies, today, keywords)
        cands.sort(key=lambda c: (c["deadline"] or "9999", c["name"]))
        return {"status": "ok", "why": "", "candidates": cands[:feed.get("max") or MAX_PER_FEED], "seen": len(cands)}
    r = fetch(feed["url"], tuple(feed.get("http_hosts") or ()))
    if r["status"] != "ok":
        return {"status": r["status"], "why": r["why"], "candidates": []}
    if feed.get("adapter") == "festival_list":
        cands = festival_candidates(feed, r["body"], today)
        why = "" if cands else "the page layout may have changed: no events found"
    else:
        items, why = parse_rss(r["body"])
        cands = rss_candidates(feed, items, keywords, today)
    if why and not cands:
        return {"status": "error", "why": why, "candidates": []}
    cands.sort(key=lambda c: (c["deadline"] or "9999", c["name"]))
    return {"status": "ok", "why": "", "candidates": cands[:feed.get("max") or MAX_PER_FEED], "seen": len(cands)}
