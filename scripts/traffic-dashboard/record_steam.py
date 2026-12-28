#!/usr/bin/env python3
"""Record Steam sales, one row per day, for the traffic dashboard.

The rubblefront-steam-stats-daily task reads Steam's own sales report (partner.steampowered.com, the app's "view as .csv"
report) and saves it to a file; this turns it into days. The report has no buyer details, and none are kept here: units,
money and tax per day, not countries.

    python3 record_steam.py REPORT.csv --from 2026-12-25 --to 2026-12-31            # merge into steam_sales.json
    python3 record_steam.py REPORT.csv --from 2026-12-25 --to 2026-12-31 --dry-run  # read and print, write nothing

--from/--to are the dates the report was asked for. Every stored day in that range is replaced, because Steam revises
recent days; a day that no longer has a sale is kept as zeros, so the revenue archive is corrected too. Days outside the
range are never touched. A file that is not a Steam sales report, holds another product, or has a row outside the range
is refused and nothing is written.

Units: only copies bought on Steam ("Type" = Steam). A "Retail" row is a key being activated (press, giveaway, a key sold
elsewhere); it is counted apart as `keys`, never as a copy sold.

Money: "Net Steam Sales" is after returns, chargebacks and tax. Valve keeps 30% of it, so kept = 70%.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import os
import re
import sys
from pathlib import Path

OUT_DIR = Path(os.environ.get("PURPLELINK_TRAFFIC_DIR") or Path.home() / ".purplelink" / "traffic")
PATH = OUT_DIR / "steam_sales.json"
VALVE_SHARE = 0.30
GAMES = ("RubbleFront",)
NEEDED = ("Date", "Type", "Game", "Gross Units Sold", "Chargeback/Returns", "Net Units Sold", "Gross Steam Sales (USD)",
          "Chargeback/Returns (USD)", "VAT/Tax (USD)", "Net Steam Sales (USD)")
DAY = re.compile(r"^\d{4}-\d\d-\d\d$")


def parse_report(text: str, lo: str, hi: str) -> dict[str, dict[str, dict]]:
    """Steam's CSV -> {game: {date: {units, keys, returned, grossUsd, returnedUsd, taxUsd, netUsd, keptCents}}}."""
    lines = text.lstrip("\ufeff").splitlines()
    start = next((i for i, ln in enumerate(lines) if ln.replace(" ", "").startswith("Date,")), None)
    if start is None or not any("Steam Sales data" in ln for ln in lines[:start]):
        raise ValueError("not a Steam sales report (a sign-in page?)")
    if not any(f"{lo} - {hi}" in ln for ln in lines[:start]):
        raise ValueError(f"the report is for other dates than {lo} to {hi}")
    rows = csv.reader(io.StringIO("\n".join(lines[start:])))
    head = [h.strip() for h in next(rows)]
    missing = [c for c in NEEDED if c not in head]
    if missing:
        raise ValueError("report columns changed, missing: " + ", ".join(missing))
    out: dict[str, dict[str, dict]] = {}
    for raw in rows:
        if not any(c.strip() for c in raw):
            continue
        if len(raw) != len(head):
            raise ValueError(f"row has {len(raw)} columns, expected {len(head)}")
        r = dict(zip(head, (c.strip() for c in raw)))
        if not DAY.match(r["Date"]) or not lo <= r["Date"] <= hi:
            raise ValueError(f"row dated {r['Date']!r} is outside {lo} to {hi}")
        if r["Game"] not in GAMES:
            raise ValueError(f"unknown game {r['Game']!r}")
        d = out.setdefault(r["Game"], {}).setdefault(r["Date"], {"units": 0, "keys": 0, "returned": 0, "grossUsd": 0.0,
                                                                 "returnedUsd": 0.0, "taxUsd": 0.0, "netUsd": 0.0})
        if r["Type"] == "Retail":
            d["keys"] += int(r["Net Units Sold"])
        elif r["Type"] == "Steam":
            d["units"] += int(r["Gross Units Sold"])
            d["returned"] += abs(int(r["Chargeback/Returns"]))
        else:
            raise ValueError(f"unknown sale type {r['Type']!r}")
        d["grossUsd"] += float(r["Gross Steam Sales (USD)"])
        d["returnedUsd"] += abs(float(r["Chargeback/Returns (USD)"]))
        d["taxUsd"] += abs(float(r["VAT/Tax (USD)"]))
        d["netUsd"] += float(r["Net Steam Sales (USD)"])
    for days in out.values():
        for d in days.values():
            d["keptCents"] = round(d["netUsd"] * (1 - VALVE_SHARE) * 100)
            for k in ("grossUsd", "returnedUsd", "taxUsd", "netUsd"):
                d[k] = round(d[k], 4)
    return out


def merge(stored: dict, fresh: dict, lo: str, hi: str, now: str) -> dict:
    games = {g: dict(days) for g, days in (stored.get("games") or {}).items()}
    zero = {"units": 0, "keys": 0, "returned": 0, "grossUsd": 0.0, "returnedUsd": 0.0, "taxUsd": 0.0, "netUsd": 0.0,
            "keptCents": 0}
    for g in GAMES:
        days = games.setdefault(g, {})
        for d in [d for d in days if lo <= d <= hi]:
            days[d] = dict(zero)
        days.update(fresh.get(g, {}))
        games[g] = dict(sorted(days.items()))
    return {"asOf": now, "through": max(hi, stored.get("through") or hi), "games": games}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("report", type=Path)
    ap.add_argument("--from", dest="lo", required=True)
    ap.add_argument("--to", dest="hi", required=True)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    if not (DAY.match(a.lo) and DAY.match(a.hi) and a.lo <= a.hi):
        ap.error("--from and --to must be YYYY-MM-DD, in order")
    try:
        fresh = parse_report(a.report.read_text(encoding="utf-8"), a.lo, a.hi)
        stored = json.loads(PATH.read_text()) if PATH.exists() else {}
    except (OSError, ValueError) as exc:
        print(f"refused, nothing written: {exc}", file=sys.stderr)
        return 1
    new = merge(stored, fresh, a.lo, a.hi, dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"))
    for g, days in new["games"].items():
        print(f"{g}: {sum(d['units'] - d['returned'] for d in days.values())} copies kept, "
              f"${sum(d['keptCents'] for d in days.values()) / 100:.2f} after Valve's share, "
              f"{sum(d.get('keys', 0) for d in days.values())} key activation(s) not counted, {len(days)} day(s)")
    if not a.dry_run:
        PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(new, indent=1))
        tmp.replace(PATH)
    return 0


if __name__ == "__main__":
    sys.exit(main())
