#!/usr/bin/env python3
"""Find lab pages for the Paper Review prospect list with Exa search (Tavily as backup) and read them with Jina Reader.

This fills the two gaps the 2026-11-17 list build hit: no search engine (DuckDuckGo served a bot check) and no way to
read pages built by scripts. It only proposes pages. It never writes an email address, never edits the prospect list,
lab_send.py, the guards or the send log, and never sends. The private verifier in ~/.purplelink/hub/lab-list-build/
keeps its rules (an address counts only when the page itself shows it next to the full name); adding its results to
the list stays Ben's call.

What is sent: a research field and the institution's web domain, for example "neuroscience lab principal
investigator" limited to umich.edu. Never a person's name or address.

Input CSV columns: institution, domain, subfield (one row per pair to search).
Output (default ~/.purplelink/hub/lab-list-build/exa/): candidates.csv (institution, domain, subfield, url, title,
provider, text_file) and pages/<sha1>.txt for each page read. Pages already read are skipped on the next run.

  lab_leads.py INPUT.csv [--out DIR] [--max-searches 20] [--max-reads 40] [--per-search 5]
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import free_ai  # noqa: E402

PURPOSE = "lab lead finding (public lab pages)"
# Pages that are never lab pages, or that act.
SKIP_URL = ("/news/", "/events/", "/calendar", "/login", "/apply", "/admissions", "/giving", "/donate", ".pdf")
FIELDS = ["institution", "domain", "subfield", "url", "title", "provider", "text_file"]


def query_for(subfield: str) -> str:
    return f"{subfield.strip()} research lab principal investigator"


def on_domain(url: str, domain: str) -> bool:
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    d = domain.lower().strip().lstrip(".")
    return host == d or host.endswith("." + d)


def run(rows: list[dict], out: Path, max_searches: int = 20, max_reads: int = 40, per_search: int = 5,
        search_fn=None, read_fn=None) -> dict:
    search_fn = search_fn or (lambda q, d: free_ai.search(q, purpose=PURPOSE, public=True, num=per_search, domains=[d]))
    read_fn = read_fn or (lambda u: free_ai.read(u, purpose=PURPOSE, public=True))
    out.mkdir(parents=True, exist_ok=True)
    (out / "pages").mkdir(exist_ok=True)
    cand_path = out / "candidates.csv"
    seen = set()
    if cand_path.exists():
        with open(cand_path, newline="") as f:
            seen = {r["url"] for r in csv.DictReader(f)}
    new_file = not cand_path.exists()
    st = {"searches": 0, "no_answer": 0, "found": 0, "read": 0, "read_failed": 0, "stopped": ""}
    with open(cand_path, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new_file:
            w.writeheader()
        for row in rows:
            inst, dom, sub = row.get("institution", ""), row.get("domain", ""), row.get("subfield", "")
            if not dom or not sub:
                continue
            if st["searches"] >= max_searches:
                st["stopped"] = "search cap"
                break
            st["searches"] += 1
            got = search_fn(query_for(sub), dom)
            if not got:
                st["no_answer"] += 1
                if st["no_answer"] >= 3 and st["found"] == 0:
                    st["stopped"] = "no search provider answering (keys or quota)"
                    break
                continue
            for r in got["results"]:
                url = r.get("url", "")
                if url in seen or not on_domain(url, dom) or any(s in url.lower() for s in SKIP_URL):
                    continue
                seen.add(url)
                st["found"] += 1
                text_file = ""
                if st["read"] + st["read_failed"] < max_reads:
                    text = read_fn(url)
                    if text:
                        name = hashlib.sha1(url.encode()).hexdigest()[:16] + ".txt"
                        (out / "pages" / name).write_text(text)
                        text_file = f"pages/{name}"
                        st["read"] += 1
                    else:
                        st["read_failed"] += 1
                w.writerow({"institution": inst, "domain": dom, "subfield": sub, "url": url,
                            "title": (r.get("title") or "")[:200], "provider": got["provider"], "text_file": text_file})
    return st


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("input")
    ap.add_argument("--out", default=str(Path.home() / ".purplelink/hub/lab-list-build/exa"))
    ap.add_argument("--max-searches", type=int, default=20)
    ap.add_argument("--max-reads", type=int, default=40)
    ap.add_argument("--per-search", type=int, default=5)
    a = ap.parse_args(argv)
    with open(a.input, newline="") as f:
        rows = list(csv.DictReader(f))
    st = run(rows, Path(a.out), a.max_searches, a.max_reads, a.per_search)
    print("lab_leads: " + ", ".join(f"{k} {v}" for k, v in st.items() if v != ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
