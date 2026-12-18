#!/usr/bin/env python3
"""Weekly re-check of the open-source home robotics guide.

Reads scripts/data/robotics_guide_sources.json, re-reads every tracked fact
(PyPI versions, GitHub releases and tags, phrases on source pages), checks
every external link on the guide page, and lists new releases in the watched
repositories. It changes nothing: it prints a report (and writes JSON with
--json PATH) that the weekly job uses to decide what to edit.

Exit code is 0 unless --strict is given and something needs attention.
Usage: python3 scripts/robotics_guide_check.py [--manifest path.json] [--json out.json] [--no-links] [--strict]
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import html
import json
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "scripts" / "data" / "robotics_guide_sources.json"
# The user agent says "bot" so purplelink's own counters skip it (see the crawler rule in memory/docs).
UA = "purplelink-robotics-guide-check-bot/1.0 (+https://purplelink.llc/guides/open-source-home-robotics/)"
TIMEOUT = 25


def fetch(url: str, accept: str = "*/*") -> tuple[int, str]:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.status, r.read(3_000_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception as e:  # network errors, timeouts
        return 0, f"{type(e).__name__}: {e}"


def gh_json(path: str):
    """GitHub API through the gh CLI when present (authenticated, higher limits), else plain HTTPS."""
    if shutil.which("gh"):
        p = subprocess.run(["gh", "api", path], capture_output=True, text=True, timeout=60)
        if p.returncode == 0:
            return json.loads(p.stdout)
    code, body = fetch(f"https://api.github.com/{path.lstrip('/')}", "application/vnd.github+json")
    return json.loads(body) if code == 200 and body else None


def norm_version(v: str) -> str:
    return re.sub(r"^[^0-9]*", "", (v or "").strip())


def check_item(item: dict) -> dict:
    kind, shown = item["kind"], item["shown"]
    out = {"id": item["id"], "label": item["label"], "kind": kind, "shown": shown, "url": item["url"]}
    try:
        if kind == "pypi":
            code, body = fetch(f"https://pypi.org/pypi/{item['package']}/json", "application/json")
            latest = json.loads(body)["info"]["version"] if code == 200 else None
            out.update(found=latest, status="ok" if latest == shown else ("changed" if latest else "unreadable"))
        elif kind in ("github_release", "github_tag"):
            if kind == "github_release":
                data = gh_json(f"repos/{item['repo']}/releases/latest")
                tag = data.get("tag_name") if isinstance(data, dict) else None
                out["published"] = data.get("published_at") if isinstance(data, dict) else None
            else:
                data = gh_json(f"repos/{item['repo']}/tags?per_page=30")
                tags = [t["name"] for t in data] if isinstance(data, list) else []
                nums = [t for t in tags if re.match(r"^v?\d+(\.\d+)+$", t)]
                tag = max(nums, key=lambda t: tuple(int(x) for x in norm_version(t).split("."))) if nums else None
            found = norm_version(tag) if tag else None
            if found and item.get("match") == "major_minor":
                found = ".".join(found.split(".")[:2])
            out.update(found=found, status="ok" if found == norm_version(shown) else ("changed" if found else "unreadable"))
        elif kind == "page_contains":
            code, body = fetch(item["url"])
            out["http"] = code
            if code == 200 and body:
                squash = lambda s: re.sub(r"\s+", "", s)  # pages split "$ 69" or "29,950" across tags and spaces
                text = re.sub(r"<[^>]+>", "", html.unescape(body))
                out["status"] = "ok" if squash(item["expect"]) in squash(text) else "changed"
                out["expect"] = item["expect"]
            else:
                out["status"] = "unreadable"
        else:  # manual
            code, _ = fetch(item["url"])
            out.update(http=code, status="manual" if code and code < 400 else "unreadable")
    except Exception as e:
        out.update(status="unreadable", error=f"{type(e).__name__}: {e}")
    return out


def page_links(page: Path) -> list[str]:
    text = page.read_text(encoding="utf-8")
    main = text[text.find("<main"): text.find("</main>")]
    links = {html.unescape(u) for u in re.findall(r'href="(https?://[^"]+)"', main)}
    return sorted(u for u in links if "purplelink.llc" not in u)


def check_link(url: str) -> dict:
    code, err = fetch(url)
    if code in (200, 201, 202, 203, 204, 206):
        status = "ok"
    elif code in (401, 403, 429, 999) or code == 0:
        status = "blocked"  # bot walls and rate limits: re-check by hand or in a browser
    else:
        status = "broken"
    return {"url": url, "http": code, "status": status, **({"error": err} if code == 0 else {})}


def watch_releases(repos: list[str], since: dt.date) -> list[dict]:
    found = []
    for repo in repos:
        data = gh_json(f"repos/{repo}/releases?per_page=5")
        for rel in data if isinstance(data, list) else []:
            pub = (rel.get("published_at") or "")[:10]
            if pub and dt.date.fromisoformat(pub) >= since:
                found.append({"repo": repo, "tag": rel.get("tag_name"), "published": pub, "url": rel.get("html_url")})
    return found


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--manifest", default=str(MANIFEST), help="manifest to check (default: the robotics guide's); its 'page' key names the page")
    ap.add_argument("--json", help="write the full report as JSON to this path")
    ap.add_argument("--no-links", action="store_true", help="skip the page link check")
    ap.add_argument("--since-days", type=int, default=8, help="window for new releases in watched repos")
    ap.add_argument("--strict", action="store_true", help="exit 1 when anything changed or broke")
    a = ap.parse_args()

    manifest_path = Path(a.manifest)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    page = ROOT / manifest["page"]
    with cf.ThreadPoolExecutor(8) as ex:
        items = list(ex.map(check_item, manifest["items"]))
        links = [] if a.no_links else list(ex.map(check_link, page_links(page)))
    since = dt.date.today() - dt.timedelta(days=a.since_days)
    releases = watch_releases(manifest.get("watch", {}).get("repos", []), since)

    report = {"run": dt.datetime.now().isoformat(timespec="seconds"), "items": items, "links": links,
              "new_releases": releases}
    if a.json:
        Path(a.json).write_text(json.dumps(report, indent=2), encoding="utf-8")

    changed = [i for i in items if i["status"] == "changed"]
    unreadable = [i for i in items if i["status"] == "unreadable"]
    manual = [i for i in items if i["status"] == "manual"]
    broken = [l for l in links if l["status"] == "broken"]
    blocked = [l for l in links if l["status"] == "blocked"]
    print(f"Guide check ({manifest['page']}) {report['run']}")
    print(f"Facts: {len(items)} tracked, {len(changed)} changed, {len(unreadable)} unreadable, {len(manual)} to re-read by hand")
    for i in changed:
        print(f"  CHANGED  {i['label']}: page shows {i['shown']!r}, source now {i.get('found', 'no longer contains ' + repr(i.get('expect')))}  {i['url']}")
    for i in unreadable:
        print(f"  UNREADABLE {i['label']}: {i.get('http', '')} {i.get('error', '')}  {i['url']}")
    for i in manual:
        print(f"  MANUAL   {i['label']}: page shows {i['shown']!r}  {i['url']}")
    if not a.no_links:
        print(f"Links: {len(links)} checked, {len(broken)} broken, {len(blocked)} blocked (re-check in a browser)")
        for l in broken:
            print(f"  BROKEN   {l['http']}  {l['url']}")
        for l in blocked:
            print(f"  BLOCKED  {l['http']}  {l['url']}")
    print(f"New releases in watched repos since {since}: {len(releases)}")
    for r in releases:
        print(f"  {r['published']}  {r['repo']} {r['tag']}  {r['url']}")
    return 1 if a.strict and (changed or broken) else 0


if __name__ == "__main__":
    sys.exit(main())
