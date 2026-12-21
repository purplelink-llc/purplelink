#!/usr/bin/env python3
"""Weekly re-check of a living guide (open-source home robotics, 3D printing and AI models, ...).

Reads a guide's fact manifest (scripts/data/<guide>_sources.json), re-reads every tracked fact
(PyPI versions, GitHub releases and tags, phrases on source pages), checks
every external link on the guide page, and lists new releases in the watched
repositories. It changes nothing: it prints a report (and writes JSON with
--json PATH) that the weekly job uses to decide what to edit.

Exit code is 0 unless --strict is given and something needs attention.
Usage: python3 scripts/living_guide_check.py --manifest scripts/data/<guide>_sources.json [--json out.json] [--no-links] [--strict]
(scripts/robotics_guide_check.py and scripts/printing_guide_check.py are shortcuts with the manifest filled in.)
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
DEFAULT_MANIFEST = ROOT / "scripts" / "data" / "robotics_guide_sources.json"
# The user agent says "bot" so purplelink's own counters skip it (see the crawler rule in memory/docs).
# main() fills in the guide's slug and URL from the manifest's "page".
UA = "purplelink-robotics-guide-check-bot/1.0 (+https://purplelink.llc/guides/open-source-home-robotics/)"


def user_agent(page: str) -> str:
    """A bot user agent naming the guide, e.g. purplelink-3d-printing-ai-models-guide-check-bot/1.0."""
    slug = Path(page).parent.name
    short = "robotics" if slug == "open-source-home-robotics" else slug
    return f"purplelink-{short}-guide-check-bot/1.0 (+https://purplelink.llc/guides/{slug}/)"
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
    """'v02.09.02.65' -> '2.9.2.65', 'version_2.9.8' -> '2.9.8', 'MeshLab-2025.07' -> '2025.07'."""
    v = re.sub(r"^[^0-9]*", "", (v or "").strip())
    parts = v.split(".")
    if len(parts[0]) == 4:  # calendar versions such as 2021.01 keep their zeros
        return v
    return ".".join(str(int(x)) if x.isdigit() else x for x in parts)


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
                raw = html.unescape(body)
                text = re.sub(r"<[^>]+>", "", raw)  # strip tags; for Markdown or plain text a stray "<" can eat text, so check raw too
                want = squash(item["expect"])
                out["status"] = "ok" if want in squash(text) or want in squash(raw) else "changed"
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


def main(default_manifest: Path | None = None) -> int:
    global UA
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--manifest", default=str(default_manifest or DEFAULT_MANIFEST),
                    help="the guide's fact manifest (JSON)")
    ap.add_argument("--json", help="write the full report as JSON to this path")
    ap.add_argument("--no-links", action="store_true", help="skip the page link check")
    ap.add_argument("--since-days", type=int, default=8, help="window for new releases in watched repos")
    ap.add_argument("--strict", action="store_true", help="exit 1 when anything changed or broke")
    a = ap.parse_args()

    mpath = Path(a.manifest)
    manifest = json.loads((mpath if mpath.is_absolute() else ROOT / mpath).read_text(encoding="utf-8"))
    page = ROOT / manifest["page"]
    UA = user_agent(manifest["page"])
    assert "bot" in UA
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
