#!/usr/bin/env python3
"""Probe the free tools once each on a small fixed input set and print a JSON summary per tool.

Catches the regressions found by hand on 2026-12-02/03 (lookups silently left unchecked, DOIs read as dead,
references read as not found) without a session:

    python3 scripts/probe_free_tools.py                  # all tools, fail on any unchecked or errored item
    python3 scripts/probe_free_tools.py --max-missing 1  # allow one unchecked+errored item per tool
    python3 scripts/probe_free_tools.py --only bib-builder --only citation-check

Per tool it prints: HTTP status, latency, and how many probe items were
  answered    the tool gave a definite verdict: verified, or not found / dead DOI / likely hallucinated
              (the not_found count, a subset of answered: a real answer about the reference, not a failure),
  unchecked   the lookup did not run or did not finish (None, lookup_incomplete, time budget), and
  errors      the tool said the upstream lookup failed (bib-builder "error", citation-check "lookup_failed").
A whole-tool failure (HTTP non-200, timeout, wrong content type, MCP error) is the "error" string.
The input set holds one deliberately fake reference, so a healthy run has not_found == 1 on each lookup tool.
Exit status: 0 when every tool returned HTTP 200 without an error and unchecked+errors <= --max-missing for each
tool, 1 otherwise, 2 for bad arguments. not_found never counts toward the threshold.

Gentle by design: one request per second at most, our own endpoints only (HOSTS), no LLM-backed tools, and a
user agent containing "purplelink-probe bot", which every counter and stats filter in netlify/ skips
(site-tests/test_probe_free_tools.py checks that). The probe never loads a page on purplelink.llc, so it cannot
fire the track or signal beacons either. It does draw on the per-IP daily rate limits like any visitor.

Not probed: retraction-check (the page calls Crossref straight from the browser, not our backend) and every
tool that calls a paid model (paper, response, revision and resume review, cover letter, anonymity check,
citation gap).

Standard library only, so it runs from any python3 without a venv.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

USER_AGENT = "purplelink-probe bot/1.0 (+https://purplelink.llc)"
WEB = "https://ben-ampel--purplelink-latextools-web.modal.run"
MCP = "https://ben-ampel--purplelink-citation-mcp-web.modal.run/mcp"
HOSTS = {urllib.parse.urlsplit(WEB).hostname, urllib.parse.urlsplit(MCP).hostname}
MIN_INTERVAL_SECONDS = 1.0
TIMEOUT_SECONDS = 150.0   # /validate-bib's own budget is 110 s inside a 150 s web function

# Two well-indexed papers with Crossref records, then one deliberately fake reference (unregistered DOI, made-up
# title): every lookup tool should verify the first two and give a not-found verdict for the third.
FAKE_DOI = "10.5555/purplelink-probe-does-not-exist-0001"
PROBE_BIB = """@article{lecun2015,
  author = {LeCun, Yann and Bengio, Yoshua and Hinton, Geoffrey},
  title = {Deep learning},
  journal = {Nature},
  year = {2015},
  volume = {521},
  pages = {436--444},
  doi = {10.1038/nature14539}
}
@article{krizhevsky2017,
  author = {Krizhevsky, Alex and Sutskever, Ilya and Hinton, Geoffrey E.},
  title = {ImageNet classification with deep convolutional neural networks},
  journal = {Communications of the ACM},
  year = {2017},
  volume = {60},
  number = {6},
  pages = {84--90},
  doi = {10.1145/3065386}
}
@article{probefake2026,
  author = {Nobody, Quentin and Placeholder, Zelda},
  title = {Synthetic verification of nonexistent zebra-striped quantum ledgers for probe testing},
  journal = {Journal of Probe Fixtures},
  year = {2026},
  volume = {1},
  pages = {1--2},
  doi = {""" + FAKE_DOI + """}
}
"""
PROBE_IDS = "10.1038/nature14539\n10.1145/3065386\narXiv:1706.03762\n" + FAKE_DOI
PROBE_TEX = "\\documentclass{article}\n\\begin{document}\nPurplelink probe.\n\\end{document}\n"
PROBE_EQUATION = "E = mc^2"


def _empty() -> dict:
    return {"answered": 0, "not_found": 0, "unchecked": 0, "errors": 0, "error": None}


def _json(body: bytes):
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Classifiers: (HTTP status, content type, body) -> counts. Pure, so tests feed them recorded responses.
# ---------------------------------------------------------------------------

def classify_validate_bib(status: int, ctype: str, body: bytes, expected: int) -> dict:
    out = _empty()
    data = _json(body)
    if status != 200 or not isinstance(data, dict) or not isinstance(data.get("entries"), list):
        out["error"] = f"HTTP {status}" if status != 200 else "unexpected response"
        return out
    for e in data["entries"]:
        doi_ok, cr = e.get("doi_ok"), e.get("crossref_confidence")
        # The validator leaves a failed or throttled lookup as None, so its failures all read as unchecked.
        if (e.get("doi") and doi_ok is None) or cr is None:
            out["unchecked"] += 1
        else:
            out["answered"] += 1
            if doi_ok is False or cr < 0.5:  # dead DOI, or below bibcheck.THRESHOLD_WARN: "does not exist"
                out["not_found"] += 1
    out["unchecked"] += max(0, expected - len(data["entries"]))
    return out


def classify_bib_from_ids(status: int, ctype: str, body: bytes, expected: int) -> dict:
    out = _empty()
    data = _json(body)
    if status != 200 or not isinstance(data, dict) or not isinstance(data.get("entries"), list):
        out["error"] = f"HTTP {status}" if status != 200 else "unexpected response"
        return out
    for e in data["entries"]:
        st = e.get("status")
        if st == "ok" and e.get("bib"):
            out["answered"] += 1
        elif st == "not_found":
            out["answered"] += 1
            out["not_found"] += 1
        elif st == "error":
            out["errors"] += 1           # the fetch failed (throttled, timeout, 5xx)
        else:
            out["unchecked"] += 1
    out["unchecked"] += max(0, expected - len(data["entries"]))
    return out


def classify_citation_check(status: int, ctype: str, body: bytes, expected: int) -> dict:
    out = _empty()
    data = _json(body)
    result = data.get("result") if isinstance(data, dict) else None
    sc = result.get("structuredContent") if isinstance(result, dict) else None
    if status != 200 or not isinstance(sc, dict) or not isinstance(sc.get("results"), list):
        if status != 200:
            out["error"] = f"HTTP {status}"
        elif isinstance(data, dict) and data.get("error"):
            out["error"] = "MCP error: " + str(data["error"].get("message", ""))[:120]
        else:
            out["error"] = "unexpected response"
        return out
    if result.get("isError"):
        out["error"] = "tool returned isError"
        return out
    for r in sc["results"]:
        st = r.get("status")
        if st in ("found", "needs_review"):
            out["answered"] += 1
        elif st in ("not_found", "likely_hallucinated"):   # an unregistered DOI with no close title reads as the latter
            out["answered"] += 1
            out["not_found"] += 1
        elif st == "lookup_failed":
            out["errors"] += 1           # Crossref / Semantic Scholar could not be reached
        else:
            out["unchecked"] += 1        # lookup_incomplete (time budget), anything new
    out["unchecked"] += max(0, expected - len(sc["results"]))
    return out


def _classify_file(magic: bytes, mime: str):
    def classify(status: int, ctype: str, body: bytes, expected: int) -> dict:
        out = _empty()
        if status != 200:
            out["error"] = f"HTTP {status}"
        elif not ctype.startswith(mime) or not body.startswith(magic):
            out["error"] = f"expected {mime}, got {ctype or 'no content type'}"
        else:
            out["answered"] = 1
        return out
    return classify


classify_compile = _classify_file(b"%PDF-", "application/pdf")
classify_render_equation = _classify_file(b"\x89PNG\r\n\x1a\n", "image/png")


# ---------------------------------------------------------------------------
# Requests
# ---------------------------------------------------------------------------

def _multipart(fields: dict, files: dict) -> tuple[bytes, str]:
    boundary = "probe" + uuid.uuid4().hex
    parts = []
    for name, value in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    for name, (filename, content, ctype) in files.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
                     f"Content-Type: {ctype}\r\n\r\n".encode() + content.encode() + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def _mcp_call() -> tuple[bytes, str]:
    payload = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
               "params": {"name": "check_references", "arguments": {"references": PROBE_BIB}}}
    return json.dumps(payload).encode(), "application/json"


# name, URL, body builder, classifier, number of probe items
TOOLS = [
    ("latex-to-pdf", WEB + "/compile",
     lambda: _multipart({"engine": "pdflatex"}, {"file": ("probe.tex", PROBE_TEX, "application/x-tex")}),
     classify_compile, 1),
    ("equation-renderer", WEB + "/render-equation",
     lambda: _multipart({"equation": PROBE_EQUATION, "mode": "display", "dpi": "150"}, {}),
     classify_render_equation, 1),
    ("bib-validator", WEB + "/validate-bib",
     lambda: _multipart({"check_doi": "true", "check_crossref": "true", "check_s2": "false"},
                        {"file": ("probe.bib", PROBE_BIB, "application/x-bibtex")}),
     classify_validate_bib, 3),
    ("bib-builder", WEB + "/bib-from-ids",
     lambda: _multipart({"ids": PROBE_IDS}, {}),
     classify_bib_from_ids, 4),
    ("citation-check", MCP, _mcp_call, classify_citation_check, 3),
]
TOOL_NAMES = [t[0] for t in TOOLS]


def _post(url: str, body: bytes, ctype: str) -> tuple[int, str, bytes]:
    host = urllib.parse.urlsplit(url).hostname
    if host not in HOSTS:
        raise ValueError(f"refusing to probe {host}: not one of our endpoints")
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "User-Agent": USER_AGENT, "Content-Type": ctype, "Accept": "application/json, text/event-stream, */*"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
            return resp.status, resp.headers.get("Content-Type", ""), resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Content-Type", "") if e.headers else "", e.read() or b""


def summarize(tool: str, status: int, latency_s: float, counts: dict) -> dict:
    return {"tool": tool, "status": status, "latency_ms": round(latency_s * 1000), **counts}


def verdict(summaries: list[dict], max_missing: int) -> tuple[int, list[str]]:
    """Exit code and one reason per failing tool."""
    reasons = []
    for s in summaries:
        if s.get("error") or s.get("status") != 200:
            reasons.append(f"{s['tool']}: {s.get('error') or 'HTTP ' + str(s.get('status'))}")
            continue
        missing = s.get("unchecked", 0) + s.get("errors", 0)   # not_found is an answer, never a failure
        if missing > max_missing:
            reasons.append(f"{s['tool']}: {s.get('unchecked', 0)} unchecked + {s.get('errors', 0)} errors"
                           f" > {max_missing}")
    return (1 if reasons else 0), reasons


def run(names: list[str], post=_post, clock=time.monotonic, sleep=time.sleep) -> list[dict]:
    summaries, last_start = [], None
    for name, url, build, classify, expected in TOOLS:
        if name not in names:
            continue
        if last_start is not None:
            sleep(max(0.0, MIN_INTERVAL_SECONDS - (clock() - last_start)))
        body, ctype = build()
        last_start = clock()
        try:
            status, rtype, rbody = post(url, body, ctype)
        except Exception as e:  # timeouts, DNS, TLS: the tool is not reachable
            summaries.append(summarize(name, 0, clock() - last_start,
                                       {**_empty(), "error": f"{type(e).__name__}: {e}"[:200]}))
            continue
        summaries.append(summarize(name, status, clock() - last_start, classify(status, rtype, rbody, expected)))
    return summaries


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--max-missing", type=int, default=0,
                    help="unchecked+errored items allowed per tool before the run fails (default 0)")
    ap.add_argument("--only", action="append", choices=TOOL_NAMES, help="probe only this tool (repeatable)")
    args = ap.parse_args(argv)
    if args.max_missing < 0:
        ap.error("--max-missing must be 0 or more")
    summaries = run(args.only or TOOL_NAMES)
    code, reasons = verdict(summaries, args.max_missing)
    print(json.dumps({"ok": code == 0, "max_missing": args.max_missing, "failures": reasons, "tools": summaries},
                     indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
