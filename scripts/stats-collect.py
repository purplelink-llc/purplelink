#!/usr/bin/env python3
"""Collect daily stats from every photo-licensing platform into one history file.

None of these platforms offer a public API, so this drives a saved browser
session. It uses a DEDICATED Chrome profile (~/.photo-automation-chrome) so it never
conflicts with the upload profiles or your everyday browser.

SETUP (once)
  scripts/stats-collect.py --login
    ...opens a visible browser. Sign in to Fine Art America, Adobe Stock,
    Alamy, Shutterstock, Getty ESP, 123RF and Depositphotos in that window,
    then close it. Sessions persist for months.

USAGE
  scripts/stats-collect.py              # collect once, update dashboard
  scripts/stats-collect.py --show       # print the latest numbers
  scripts/stats-collect.py --login      # sign in to everything at once, up front

Each platform is collected independently: one expired login degrades that row
to "stale", it does not abort the run.

AUTO-LOGIN FALLBACK (on by default)
When a platform reports a dead session or a solvable anti-bot challenge --
never for a slow render or a genuine platform problem -- this brings that
platform's page to the front of a visible Chrome window and waits (default
180s/platform) for you to sign in or clear the challenge yourself, then
retries automatically and folds the result in as if it had worked the first
time. Nothing is solved on your behalf; it only puts the right page in front
of you at the right moment instead of failing and asking you to re-run.
Needs a headed browser to have a window to show, so it forces one on whenever
enabled -- pass --no-auto-login for the old fail-fast, always-headless behavior.
"""
import argparse, json, os, re, sys, time, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "photo-licensing-workspace" / "stats"
HISTORY = OUT / "history.json"
ANALYTICS = ROOT / "photo-licensing-workspace" / "analytics"
SNAPSHOTS = ANALYTICS / "snapshots.csv"      # tidy long format, like TikTok's growth.csv
PROFILE = Path.home() / ".photo-automation-chrome"

# What each platform pays and what it withholds until you cross the threshold.
# Money is the point of the dashboard, so this lives next to the collectors.
ECONOMICS = {
    "fineartamerica": {"royalty": "your markup over base", "payout_min": None},
    "adobe_stock":    {"royalty": "33% flat",              "payout_min": 25},
    "shutterstock":   {"royalty": "15-40% tiered",         "payout_min": 25},
    "alamy":          {"royalty": "15-40% tiered",         "payout_min": 75},
    "dreamstime":     {"royalty": "25-50%",                "payout_min": 100},
    "getty":          {"royalty": "15% non-exclusive",     "payout_min": 100},
    "123rf":          {"royalty": "30-60% tiered",         "payout_min": 50},
    "depositphotos":  {"royalty": "30-38%; subs $0.25-0.33", "payout_min": 25},
    "etsy":           {"royalty": "price less 6.5% + 3% + $0.25", "payout_min": None},
    "vecteezy":       {"royalty": "50% rev-share (Pro tier)", "payout_min": 50},
}

# Metrics that represent money, so the dashboard can total them.
MONEY_KEYS = {"balance", "earnings", "revenue", "sales_30d", "available_earnings"}
SALES_KEYS = {"sales", "sales_to_date", "downloads"}


# Adobe (and Google) refuse sign-in from a browser advertising automation.
# Dropping the automation switches makes this an ordinary Chrome window.
STEALTH = {
    "ignore_default_args": ["--enable-automation"],
    "args": [
        "--disable-blink-features=AutomationControlled",
        "--no-default-browser-check",
        "--no-first-run",
    ],
}


def load_history():
    if HISTORY.exists():
        return json.loads(HISTORY.read_text())
    return []


PENDING_DIR = Path.home() / ".purplelink-logs"


def _merge_entry(hist, entry):
    """Fold `entry` into `hist`. A platform that already has a good reading for
    that date is never replaced by a failed one, so a bad second run cannot
    erase a good first run (that happened on 2026-10-05)."""
    old = next((h for h in hist if h["date"] == entry["date"]), None)
    if old:
        for name, new in list(entry["platforms"].items()):
            prev = old["platforms"].get(name)
            if prev and prev.get("ok") and not new.get("ok"):
                entry["platforms"][name] = prev
        for name, prev in old["platforms"].items():
            entry["platforms"].setdefault(name, prev)
    hist = [h for h in hist if h["date"] != entry["date"]] + [entry]
    hist.sort(key=lambda h: h["date"])
    return hist


def save_entry(entry):
    """Write today's entry into history.json atomically.

    If the SSD is not there (it was not, at least once: FileNotFoundError on
    history.json), keep retrying for a minute, then park the day in
    ~/.purplelink-logs and import it on the next run instead of losing it."""
    last = None
    for _ in range(6):
        try:
            hist = load_history()
            for f in sorted(PENDING_DIR.glob("photostats-pending-*.json")):
                try:
                    hist = _merge_entry(hist, json.loads(f.read_text()))
                    f.unlink()
                except Exception:
                    pass
            hist = _merge_entry(hist, entry)
            OUT.mkdir(parents=True, exist_ok=True)
            tmp = HISTORY.with_name(HISTORY.name + ".tmp")
            tmp.write_text(json.dumps(hist, indent=2))
            os.replace(tmp, HISTORY)
            return hist
        except OSError as e:
            last = e
            time.sleep(10)
    PENDING_DIR.mkdir(parents=True, exist_ok=True)
    (PENDING_DIR / f"photostats-pending-{entry['date']}.json").write_text(json.dumps(entry, indent=2))
    raise last


def money(s):
    m = re.search(r"\$\s*([\d,]+\.?\d*)", s or "")
    return float(m.group(1).replace(",", "")) if m else None


def num(s):
    """First number in s. Int when it is whole, float when it has decimals.

    This used to match only [\\d,]+ and so stopped dead at the decimal point:
    num("$0.20") returned 0. Every balance below a dollar therefore read as
    zero, and Shutterstock's first two downloads (2026-08-10 and 2026-08-14)
    were recorded as $0 revenue. Cents matter here precisely because the
    numbers are small -- a payout forecast built on truncated pennies would
    never move off "no earnings yet".

    Counts stay ints so 482 does not become 482.0 in the CSV.
    """
    m = re.search(r"([\d,]+(?:\.\d+)?)", s or "")
    if not m:
        return None
    raw = m.group(1).replace(",", "")
    return float(raw) if "." in raw else int(raw)


# --- per-platform collectors -------------------------------------------------

def collect_faa(page):
    page.goto("https://fineartamerica.com/controlpanel/main", wait_until="domcontentloaded")
    page.wait_for_timeout(5000)
    if "login" in page.url.lower() or "signin" in page.url.lower():
        raise RuntimeError("not signed in")
    # FAA renders each tile as LABEL, blank lines, then the value -- so match
    # across whitespace rather than expecting the value on the next line.
    # /controlpanel/main now redirects to the heavier /controlpanel/analytics
    # page, whose tiles render async -- a fixed 5s wait sometimes beat the
    # numbers there, scraping blank labels and reporting a false "not signed
    # in" (2026-09-20). Poll for VISITORS actually landing before reading.
    body = page.inner_text("body")
    for _ in range(5):
        if re.search(r"\bVISITORS\b\s+[\$\d,\.]+", body):
            break
        page.wait_for_timeout(2000)
        body = page.inner_text("body")
    def tile(label):
        m = re.search(rf"\b{label}\b\s+([\$\d,\.]+)", body)
        return m.group(1) if m else None
    return {
        "sales_30d": money(tile("SALES")),
        "balance": money(tile("BALANCE")),
        "visitors_7d": num(tile("VISITORS")),
        "comments_7d": num(tile("COMMENTS")),
        "favorites_7d": num(tile("FAVORITES")),
        "followers": num(tile("FOLLOWERS")),
    }


# Each uploads tab is its own URL and prints its size as "File types: All (N)".
# Nothing carries a count in the tab label, so they must be visited.
ADOBE_TABS = (("", "pending_new"),               # "New" = uploaded, NOT submitted
              ("/review", "in_review"),
              ("/reminder", "reminder"),
              ("/rejected", "not_accepted"),
              ("/logs/failure", "upload_issues"))


def settled_read(page, parse, complete, error, tries=6, pause_ms=2500):
    """Read the page until `parse` gives the same complete answer twice in a row, else raise `error`.

    A half-loaded page used to count as a good read: on 2026-12-27 Adobe gave 2 downloads and no earnings
    (6 and $4.31 the day before and after), and Alamy's sales came back empty on 12-26 and 12-27, all marked ok.
    `error` should say "didn't render": the sweep then retries once and otherwise reports the platform as failed,
    so the last good figure is kept."""
    last = None
    for i in range(tries):
        got = parse(re.sub(r"[ \t]+", " ", page.inner_text("body")))
        if complete(got) and got == last:
            return got
        last = got
        if i < tries - 1:
            page.wait_for_timeout(pause_ms)
    raise RuntimeError(error)


def adobe_tiles(text):
    """The label-then-value tiles on Adobe's portfolio page."""
    out = {}
    for label, key in (("DOWNLOADS", "downloads"), ("EARNINGS", "balance"),
                       ("AVAILABLE EARNINGS", "available_earnings")):
        m = re.search(rf"^{label}\s*\n\s*\$?([\d,]+\.?\d*)\s*$", text, re.M)
        if m:
            out[key] = num(m.group(1))
    # A dash means Adobe has nothing to report yet, which is a real zero.
    if "downloads" not in out and re.search(r"^DOWNLOADS\s*\n\s*-\s*$", text, re.M):
        out["downloads"] = 0
        out["balance"] = 0.0
    return out


def collect_adobe(page):
    """Portfolio pipeline plus sales.

    Until 2026-08-17 this reported exactly one number, pending_new, frozen at
    50 for a week -- and the freeze was real, not a scrape bug: those 50 files
    are sitting in the "New" tab, uploaded but NEVER SUBMITTED for review. Only
    6 were ever submitted (1 in review, 5 not accepted). A single unchanging
    figure hid that completely.

    The old Downloads/Revenue/Views/Earnings patterns never matched anything.
    Those words are options in the Insights page's "Select Data type" dropdown,
    not printed values, so the regexes silently found nothing and the money
    keys were simply absent every day rather than reported as zero.
    """
    page.goto("https://contributor.stock.adobe.com/en/insights", wait_until="domcontentloaded")
    page.wait_for_timeout(8000)
    if "auth" in page.url or "signin" in page.url.lower():
        raise RuntimeError("not signed in")
    stats = {}
    # MONEY COMES FROM THE DASHBOARD, NOT INSIGHTS.
    # Insights only prints "You have no sales activity" until the first sale;
    # after that it shows a chart whose axis labels (Downloads, Earnings, ...)
    # are DROPDOWN OPTIONS, not values. So once Adobe actually started earning
    # on 2026-08-20 the old branch stopped matching, the fallback patterns
    # matched nothing, and the balance key simply vanished from the CSV --
    # $2.19 of real revenue reported as no data at all.
    # /en/portfolio prints the figures as plain label-then-value tiles.
    page.goto("https://contributor.stock.adobe.com/en/portfolio", wait_until="domcontentloaded")
    page.wait_for_timeout(9000)
    # The tiles open on "This year", which matched the lifetime total only while every sale was from 2026: on
    # 2027-01-01 they went blank. Every platform's figures here are lifetime ones, so ask for that.
    try:
        page.select_option("select[name=timeFrameSelect]", label="Lifetime")
    except Exception as e:
        raise RuntimeError(f"Adobe portfolio figures didn't render (no Lifetime choice: {type(e).__name__})") from e
    page.wait_for_timeout(7000)
    stats.update(settled_read(page, adobe_tiles, lambda t: "downloads" in t and "balance" in t,
                              "Adobe portfolio figures didn't render"))

    for suffix, key in ADOBE_TABS:
        page.goto(f"https://contributor.stock.adobe.com/en/uploads{suffix}",
                  wait_until="domcontentloaded")
        page.wait_for_timeout(6000)
        # A slow-rendering tab here used to raise out of the whole function,
        # throwing away the DOWNLOADS/EARNINGS/AVAILABLE EARNINGS already
        # scraped above (2026-09-20: one timed-out "review" tab lost a day's
        # real balance). One flaky tab should cost that tab's count, not
        # everything already gathered.
        try:
            body = page.inner_text("body", timeout=45_000)
        except Exception:
            stats[key] = None
            continue
        m = re.search(r"File types:\s*All\s*\((\d+)\)", body)
        stats[key] = int(m.group(1)) if m else None
    return stats


def collect_alamy(page):
    # mydashboard.aspx 404s -- the contributor dashboard is myalamy-aim.aspx.
    page.goto("https://www.alamy.com/myalamy-aim.aspx", wait_until="domcontentloaded")
    page.wait_for_timeout(7000)
    body = page.inner_text("body")
    if bot_challenged(body):
        raise RuntimeError("blocked by anti-bot human check — collect manually")
    if not re.search(r"dashboard|Cleared Balance|Logout", body, re.I):
        raise RuntimeError("not signed in")
    def after(label):
        m = re.search(rf"(\d[\d,]*)\s*\n\s*{label}", body, re.I)
        return num(m.group(1)) if m else None
    bal = re.search(r"Current Cleared Balance:\s*(\$[\d,\.]+)", body)
    sales = re.search(r"(\d[\d,]*)\s*sales to date", body)
    return {
        "balance": money(bal.group(1)) if bal else None,
        "sales_to_date": num(sales.group(1)) if sales else None,
        "on_sale_good": after("Images on sale with good or optimized discoverability"),
        "on_sale_poor": after("Images on sale with poor discoverability"),
        "not_on_sale": after("Images not on sale"),
    }


def collect_alamy_qc(page):
    """QC/pipeline state, which the dashboard doesn't show. Alamy locks images
    while 'In QC', so this is what tells us when the supertag work can start."""
    page.goto("https://www.alamy.com/myupload/Index.aspx", wait_until="domcontentloaded")
    page.wait_for_timeout(8000)
    t = page.inner_text("body")
    # Each submission in the sidebar prints its own "Passed: N" / "Failed: N" /
    # "In QC: N" line. re.search grabbed only the FIRST one (today's newest
    # submission, since the list sorts newest-first) and silently reported it
    # as the portfolio total -- caught 2026-09-04 when a fresh 285-image
    # resubmit made "passed" read as 285 right after 565 other images had
    # already passed weeks earlier. Sum every match, same fix Getty's
    # collector already uses for its per-batch breakdown.
    def total(label):
        hits = re.findall(rf"{label}:\s*(\d[\d,]*)", t, re.I)
        return sum(num(h) for h in hits) if hits else None
    # The top-of-page "Images: N" summary line is the true aggregate and comes
    # before any per-submission breakdown, so first-match is correct here --
    # summing would double-count every submission's own "Images: N" too.
    m = re.search(r"Images:\s*(\d[\d,]*)", t, re.I)
    return {"total_images": num(m.group(1)) if m else None,
            "in_qc": total("In QC"),
            "passed": total("Passed"),
            "failed": total("Failed")}


def bot_challenged(text):
    """Detect an anti-bot interstitial. These must be surfaced, never worked
    around -- solving one would be circumventing a site's access controls."""
    return bool(re.search(r"press & hold|press and hold|confirm you are\s+a?\s*human|"
                          r"are you a robot|unusual traffic", text, re.I))


def collect_alamy_measures(page):
    """Views, zooms and CTR -- the leading indicators before any sale.

    Alamy's own definitions: a VIEW is your thumbnail appearing in a page of
    search results; a ZOOM is a customer clicking it to see the larger preview.
    Zooms matter far more than views -- someone examining an image closely is
    the closest thing to buying intent this data offers.
    """
    page.goto("https://www.alamy.com/Alamysearchhistory/contributorsearch.aspx",
              wait_until="domcontentloaded")
    page.wait_for_timeout(11000)
    t = re.sub(r"[ \t]+", " ", page.inner_text("body"))
    if bot_challenged(t):
        raise RuntimeError("blocked by anti-bot human check — collect manually")
    if "Pseudonym Summary" not in t:
        raise RuntimeError("not signed in")
    def g(pat):
        m = re.search(pat, t, re.I)
        return float(m.group(1).replace(",", "")) if m else None
    return {"views": g(r"Total Views for [^:]+:\s*([\d,]+)"),
            "zooms": g(r"Total Zooms for [^:]+:\s*([\d,]+)"),
            "ctr": g(r"Average CTR for [^:]+:\s*([\d.]+)")}


def collect_alamy_sales(page):
    """Real per-sale dollar amounts from Alamy's own sales-history report --
    added 2026-09-13 after Ben checked this page by hand and found a $6.66
    sale (the page's own header rounds it to "$7") that collect_alamy()'s
    dashboard scrape had missed entirely: that scrape reads "Current Cleared
    Balance", which stays $0 until Alamy actually pays out, not the moment a
    sale happens. This is the earlier, truer signal.

    Deliberately its own metric names (lifetime_sales_amount / sales_count),
    NOT "balance" -- MONEY_KEYS-driven totals elsewhere (the dashboard's
    combined "$X total balance" card) look up "balance" per platform, and
    "alamy" already owns that key for its cleared-balance figure. Writing
    the same money under a second name here would double-count it the day
    Alamy's cleared balance finally catches up to a sale already counted
    here.

    #drpPeriod defaults to the current month; select "All" or the summary
    silently reports June's-worth of sales as if it were everything.
    """
    page.goto("https://www.alamy.com/alamycontributorreports/Reports.aspx?Rep=0",
              wait_until="domcontentloaded")
    page.wait_for_timeout(7000)
    if "login" in page.url.lower() or "signin" in page.url.lower():
        raise RuntimeError("not signed in")
    t0 = page.inner_text("body")
    if "Sales history" not in t0:
        raise RuntimeError("sales history page didn't render")
    page.select_option("#drpPeriod", label="All")
    page.wait_for_timeout(4000)
    return settled_read(page, alamy_sales_figures, bool, "Alamy sales figures didn't render")


def alamy_sales_figures(t):
    """The sale count and money on Alamy's sales-history page; empty when neither line is there."""
    out = {}
    # The "Sales to date: $X" header rounds to whole dollars ($6.66 -> "$7").
    # With the period forced to All, the itemized summary line covers the
    # exact same lifetime range but keeps the cents -- prefer it, and only
    # fall back to the rounded header if that line is somehow missing.
    m = re.search(r"\(\s*(\d+)\s*item\(s\)\s*totalling\s*\$\s*([\d,]+\.?\d*)\s*\)", t)
    if m:
        out["sales_count"] = int(m.group(1))
        out["lifetime_sales_amount"] = num(m.group(2))
    else:
        # The header is rounded to whole dollars, so it must never land in lifetime_sales_amount: on 2026-12-05 it
        # read $16 against an exact $15.92 and moved net revenue up and back down by 8 cents. Keep it under its own
        # name (no money lookup reads it); the dashboard then carries the last exact figure forward.
        m = re.search(r"Sales to date:\s*\$\s*([\d,]+\.?\d*)", t)
        if m:
            out["sales_to_date_rounded"] = num(m.group(1))
    return out


def collect_dreamstime(page):
    """Public contributor profile carries the accepted count and sales; the
    upload area carries the pipeline. Refused count matters most day to day.

    NOTE 2026-08-08: Dreamstime now serves a press-and-hold human check to this
    browser profile in both headless and headed mode, so it cannot be collected
    automatically. Check it by hand until the challenge clears.
    """
    page.goto("https://www.dreamstime.com/benampel_info", wait_until="domcontentloaded")
    page.wait_for_timeout(6000)
    t = page.inner_text("body")
    if bot_challenged(t):
        raise RuntimeError("blocked by anti-bot human check — collect manually")
    def g(pat):
        m = re.search(pat, t, re.I)
        return m.group(1).strip() if m else None
    out = {"accepted_live": num(g(r"Uploaded files:\s*\n?\s*([\d,]+)")),
           "sales": num(g(r"Total sales:\s*\n?\s*([\d,]+)")),
           "downloads_per_image": g(r"Downloads per image:\s*\n?\s*([\d.]+)")}
    # exposure = share of Dreamstime searches your portfolio appears in.
    # The closest thing they publish to an impressions metric.
    for lbl, key in (("Portfolio exposure", "portfolio_exposure_pct"),
                     ("Database exposure", "database_exposure_pct")):
        m = re.search(rf"{lbl}:?\s*\n?\s*([\d.]+)\s*%", t, re.I)
        if m:
            out[key] = float(m.group(1))
    page.goto("https://www.dreamstime.com/upload/refused-files", wait_until="domcontentloaded")
    page.wait_for_timeout(6000)
    lab = page.inner_text("body")
    m = re.search(r"(\d+) of (\d+) pages", lab)
    out["refused_pages"] = int(m.group(2)) if m else None

    # The signed-in dashboard is the only place the MONEY appears. The public
    # profile above carries the sales COUNT but never the balance, which is why
    # the first two sales (2026-08-14, $0.35 each) showed up as "sales 2" with
    # no earnings figure and the payout forecast stayed silent.
    #
    # Wrapped in try/except on purpose: Dreamstime's press-and-hold check is
    # intermittent, and a block here must not throw away the profile numbers
    # already collected above.
    try:
        page.goto("https://www.dreamstime.com/account", wait_until="domcontentloaded")
        page.wait_for_timeout(6000)
        d = page.inner_text("body")
        if not bot_challenged(d):
            def dash(label):
                m = re.search(rf"{label}\s*\n?\s*\$?\s*([\d,]+\.?\d*)", d, re.I)
                return num(m.group(1)) if m else None
            for label, key in (("CURRENT EARNINGS", "balance"),
                               ("ONLINE FILES", "online_files"),
                               ("PENDING FILES", "pending"),
                               ("REFUSED FILES", "refused")):
                v = dash(label)
                if v is not None:
                    out[key] = v
    except Exception:
        pass
    return out


def collect_shutterstock(page):
    """Pipeline tabs plus the money.

    The money was missing entirely until 2026-08-17: this only ever read the
    portfolio tabs, so two real downloads (2026-08-10 and 2026-08-14, $0.10
    each) sat uncollected while the dashboard reported Shutterstock as $0.

    "Correction needed" is the tab that explains the backlog and it was also
    never read. Those images are not stuck at random -- Shutterstock rejected
    them for COMMERCIAL use and is offering editorial instead, which needs a
    caption carrying day, month, year and location.
    """
    page.goto("https://submit.shutterstock.com/portfolio/pending/photo", wait_until="domcontentloaded")
    # Wait for the tab counts to actually render rather than sleeping a fixed
    # 8s. The portfolio got heavier as the editorial backlog moved into Pending
    # (38 -> 263 on 2026-08-17) and the fixed wait started expiring, which
    # surfaced as "no numeric fields scraped" on a page that was perfectly fine.
    #
    # A 2-attempt/60s budget still missed 3 of 4 days the week of 2026-08-24,
    # even though a standalone check outside the full run always rendered in
    # 6-10s -- session valid, page fine, tabs present. Something about running
    # after the other collectors makes THIS run slower than a fresh one; cause
    # unconfirmed (candidate: memory/tab pressure from Alamy's heavy grid
    # collector running first), so this widens the budget rather than asserting
    # a fix. If it still misses at 4 attempts, that guess is wrong.
    t = ""
    for attempt in (1, 2, 3, 4):
        for _ in range(12):
            page.wait_for_timeout(2500)
            t = page.inner_text("body")
            if re.search(r"Not submitted \(\d+\)", t):
                break
        if re.search(r"Not submitted \(\d+\)", t):
            break
        if "sign in" in t.lower()[:300]:
            raise RuntimeError("not signed in")
        if attempt < 4:
            page.reload(wait_until="domcontentloaded")
    if "sign in" in t.lower()[:300]:
        raise RuntimeError("not signed in")
    if not re.search(r"Not submitted \(\d+\)", t):
        raise RuntimeError("portfolio tabs never rendered after reload "
                           "(page slow or layout changed) — session looks valid")
    def g(label):
        m = re.search(rf"{label} \((\d+)\)", t)
        return int(m.group(1)) if m else None
    out = {"not_submitted": g("Not submitted"), "pending": g("Pending"),
           "recently_reviewed": g("Recently reviewed"),
           "marketplace_catalog": g("Marketplace catalog"),
           # The tab DISAPPEARS once the backlog is cleared rather than showing
           # (0) -- it went from 251 to absent on 2026-08-21 when the editorial
           # resubmissions were reviewed. Absent means none outstanding, which
           # is a real zero, not unknown.
           "correction_needed": g("Correction needed") or 0}

    page.goto("https://submit.shutterstock.com/earnings", wait_until="domcontentloaded")
    page.wait_for_timeout(9000)
    e = re.sub(r"[ \t]+", " ", page.inner_text("body"))
    # "Total earnings" and "Total downloads" are label-then-value on their own
    # lines; the header's "UNPAID EARNINGS: $x" is a separate running figure.
    m = re.search(r"Total earnings\s*\n?\s*\$?([\d,]+\.?\d*)", e, re.I)
    if m:
        out["balance"] = num(m.group(1))
    m = re.search(r"Total downloads\s*\n?\s*([\d,]+)", e, re.I)
    if m:
        out["downloads"] = num(m.group(1))
    return out


def collect_getty(page):
    """Getty accepted us 2026-08-08. Content lives in ESP, not on the marketing
    site: contributors.gettyimages.com is PUBLIC and says "Contributor" and
    "Upload" whether or not you're signed in, so checking it reported a healthy
    session for an account that wasn't logged in at all. Only esp.gettyimages.com
    proves the session and carries the batch counts.

    REBUILT 2026-09-18: Getty replaced the whole ESP batches UI with a MUI SPA
    that no longer renders per-batch Accepted/Rejected/In review text anywhere
    -- the old text-scraping approach (walk paginated HTML, split blocks on
    "More details", regex out labelled counts) had nothing left to scrape and
    started silently returning None/0 for everything. The SPA turned out to
    be backed by a clean JSON API the whole time
    (api/submission/v1/submission_batches), found by sniffing this page's own
    network requests. Calling it directly via page.request (which reuses the
    page's auth cookies) replaces ~110 lines of pagination/regex/block-
    splitting with one HTTP call and a few sums -- no scrolling, no "is this
    digit a real count or a stray status badge" guessing, no page-count math.
    """
    page.goto("https://esp.gettyimages.com/contribute/batches",
              wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(4000)
    if bot_challenged(page.inner_text("body")):
        raise RuntimeError("blocked by anti-bot human check — collect manually")
    if "sign-in" in page.url:
        raise RuntimeError("not signed in to ESP")

    resp = page.request.get(
        "https://esp.gettyimages.com/api/submission/v1/submission_batches"
        "?page_size=50&page=1&sort_column=created_at&sort_order=Descending")
    if resp.status != 200:
        raise RuntimeError(f"submission_batches API returned {resp.status}")
    items = resp.json().get("items", [])
    # A submission with contributions_count 0 is an empty scratch/test batch
    # (e.g. one literally named "country-test" sitting in this account) --
    # it carries no real review activity and would just be noise in the count.
    items = [it for it in items if it.get("contributions_count")]
    if not items:
        raise RuntimeError("no batches with content returned — nothing to scrape")

    # processed_contributions_count IS the accepted count, not something to
    # derive -- verified against all 15 real batches 2026-09-18:
    # processed == reviewed - rejected in every single one, with zero
    # residual, so Getty is already handing this over as its own field.
    # pending_contributions_count is the modern equivalent of the old
    # "not submitted" bucket: files added to a batch but not yet sent for
    # review at all (distinct from awaiting_review, which HAS been submitted
    # and is just waiting its turn).
    def total(field):
        return sum(it.get(field) or 0 for it in items)

    out = {
        "accepted": total("processed_contributions_count"),
        "rejected": total("rejected_contributions_count"),
        "need_revisions": total("revisable_contributions_count"),
        "in_review": total("contributions_awaiting_review_count"),
        "not_submitted": total("pending_contributions_count"),
        "batches": len(items),
    }

    # submission_type ("istock_creative_still" / "istock_editorial_still" /
    # ...) is Getty's own classification, not a name we're pattern-matching --
    # strictly better than the old "purplelink commercial 4" text-sniffing,
    # which a 2026-09-06 getty-batch.py bug had already proven unreliable
    # (batches NAMED commercial that were actually created editorial).
    for it in items:
        typ = "creative" if "creative" in it.get("submission_type", "") else \
              "editorial" if "editorial" in it.get("submission_type", "") else None
        if not typ:
            continue
        out[f"accepted_{typ}"] = out.get(f"accepted_{typ}", 0) + (it.get("processed_contributions_count") or 0)
        out[f"rejected_{typ}"] = out.get(f"rejected_{typ}", 0) + (it.get("rejected_contributions_count") or 0)

    # Money: the latest royalty statement. A statement failing to read must
    # not cost the batch counts above, so it only adds fields when it works.
    try:
        out.update(getty_royalty_statement(page))
    except Exception as e:
        print(f"  WARN getty royalties: {type(e).__name__}: {e}")
    return out


def getty_royalty_statement(page):
    """Latest monthly royalty statement from Account Management > Royalties >
    Summary (first posted for August 2026: $2.22, carried forward).

    "balance" is the statement's "Minimum payment not met and carried
    forward" figure -- the unpaid total Getty is holding toward its $100
    iStock minimum, which is what the dashboard's payout bar measures. It is
    cumulative: each statement carries the previous one's balance forward
    until a payment goes out, and then it resets. Statements post around the
    20th for the prior month, so this only moves once a month."""
    page.goto("https://accountmanagement.gettyimages.com/Reports/Statement",
              wait_until="domcontentloaded")
    page.wait_for_timeout(9000)
    t = re.sub(r"[ \t]+", " ", page.inner_text("body"))
    if "Royalty earnings" not in t:
        if "sign-in" in page.url or "Sign in" in t[:400]:
            raise RuntimeError("not signed in")
        return {}          # no statement posted yet
    money = lambda label: (lambda m: num(m.group(1)) if m else None)(
        re.search(rf"{label}\s*\n?\s*\$\s*([\d,]+\.\d\d)", t, re.I))
    out = {
        "statement_gross": money(r"Total gross earnings"),
        "statement_payment": money(r"Payment amount"),
        "balance": money(r"Minimum payment not met and carried forward") or 0.0,
    }
    month = page.evaluate("""() => { const s = document.querySelector('select[name=statementPeriod],#statementPeriod');
        return s ? s.options[s.selectedIndex].text.trim() : null }""")
    if month:
        out["statement_month"] = month
    return {k: v for k, v in out.items() if v is not None}


def collect_getty_stats(page):
    """Real download activity from ESP's own Stats page -- added 2026-09-15
    after Ben found this page showed 10 real downloads across 9 assets while
    collect_getty()'s batch-review counts (accepted/rejected/in_review) never
    surfaced any of it. Same shape of gap as the Alamy dashboard hiding a
    real sale behind "cleared balance": collect_getty() only ever looked at
    SUBMISSION review status, never at what actually sells after acceptance.

    The dollar side of this (Account Management > Royalties) explicitly
    says "Royalties data will not be available until your first transaction
    has occurred. Please try again next month" -- Getty batches payout by
    statement month, so there is no per-sale dollar figure to read yet, only
    a download count. That still beats reporting zero activity that isn't
    zero. Revisit once a royalty statement actually posts.

    Deliberately its own platform/metric names, not "downloads" under
    "getty" -- collect_getty() doesn't currently write a "downloads" field,
    so there's no double-count risk today, but keeping this data under
    "getty_stats" instead keeps that true if that ever changes.

    REBUILT 2026-09-18, one day after it shipped: Getty redesigned this page
    too, in the same overhaul that broke collect_getty(). The old tabular
    row ("MasterID TotalDownloads <7 channel columns> MM/DD/YYYY Collection
    AssetType UsageType" all on one line) is gone, replaced by one
    label:value block per asset -- actually simpler to parse, once found. A
    JSON API backs this page too (statistics/downloads_for_search, sniffed
    from network traffic the same way submission_batches was), but its exact
    query parameters didn't reproduce cleanly outside the page's own request
    context; the rendered text is simple and reliable enough here that
    chasing the API further wasn't worth it.
    """
    page.goto("https://esp.gettyimages.com/contribute/stats"
              "?assetTypes=Photo%2CVideo%2CIllustration&primaryDatePeriod=past_24_months"
              "&page=1&pageSize=50&orderResultsBy=LastDownloadDate&sortDirection=Descending",
              wait_until="domcontentloaded")
    page.wait_for_timeout(9000)
    if bot_challenged(page.inner_text("body")):
        raise RuntimeError("blocked by anti-bot human check — collect manually")
    if "sign-in" in page.url or "Content statistics" not in page.inner_text("body"):
        raise RuntimeError("not signed in to ESP")
    t = page.inner_text("body")

    # Each asset is its own block:
    #   <master id>\nCollection: X\nAsset type: Y\nUsage type: Z\n
    #   Last download: MM/DD/YYYY\nTotal downloads: N
    rows = re.findall(
        r"(\d{6,})\s*\nCollection:.*?\nAsset type:.*?\nUsage type:.*?\n"
        r"Last download:\s*(\d{2}/\d{2}/\d{4})\s*\nTotal downloads:\s*(\d+)",
        t, re.S)
    # The same page renders as a TABLE when the window is wide:
    #   <master id> <total> <7 channel counts> MM/DD/YYYY <collection> ...
    # Only the card layout was parsed, so every day the window happened to be
    # wide read as 0 downloads (the 0 / 11 / 0 flip-flop, found 2026-09-23).
    if not rows:
        rows = [(mid, date, total) for mid, total, date in re.findall(
            r"^\s*(\d{6,})\s+(\d+)\s+(?:\d+\s+){7}(\d{2}/\d{2}/\d{4})", t, re.M)]
    shown = re.search(r"Showing\s+\d+\s*-\s*\d+\s+of\s+(\d+)", t)
    if shown and int(shown.group(1)) > 0 and not rows:
        raise RuntimeError(f"stats page lists {shown.group(1)} assets but none parsed (layout changed?)")
    out = {"assets_with_downloads": len(rows),
           "downloads_total": sum(int(r[2]) for r in rows)}
    if rows:
        out["last_download_date"] = max(rows, key=lambda r: datetime.datetime.strptime(r[1], "%m/%d/%Y"))[1]
    return out


def collect_123rf(page):
    """Pipeline counts plus lifetime money. Added 2026-09-10, the day 570
    images were FTP'd to ftp.123rf.com.

    Two pages, dashboard first -- it's also LOGIN_URLS["123rf"], the page the
    auto-login fallback opens for a human to sign in on. Visiting upload-
    history (a table of individual photo IDs/thumbnails, not a sign-in-
    friendly screen) first meant a retry after signing in on the dashboard
    immediately navigated away from it. Order swapped 2026-09-13; same two
    pages, same fields, dashboard just goes first now.

    Dashboard carries "Total Earnings $x" / "Total Downloads n" and the
    "Contributor Level N" badge. upload-history renders a table whose Photos
    row is "Photos <draft> <pending> <rejected> <approved>". The level
    matters: 123RF's FAQ gates full contributor status on ID verification
    plus an initial 10-image review, and at Level 0 the FTP'd files sat
    unprocessed (0/0/0/0) -- so a stuck all-zero row here is a real account
    state, not a scrape failure. Signed-out, 123RF bounces to a login page
    rather than rendering the contributor chrome, so the absence of
    "Contributor Level" is the sign-in check.
    """
    # The dashboard and upload-history redirect to the face/liveness check
    # (/contrib/account-settings/upload-id/) once per browser session, even
    # after it has been passed before; manage-content is not gated and shows
    # the same pipeline counts (2026-09-23). So a gated session still reports
    # counts, just not the dashboard's money figures, instead of prompting.
    def counts_from_manage_content():
        page.goto("https://www.123rf.com/contributor/manage-content", wait_until="domcontentloaded")
        # The tab counts fill in progressively. Requiring just two consecutive
        # equal reads was not enough: 2026-09-25 read PENDING=286 twice in a
        # row (a stalled intermediate render) while the true, stably-displayed
        # value was 577 -- confirmed by polling the live page afterward.
        # Three consecutive matches, spaced further apart, is what it took to
        # rule that false-stable case out.
        pat = r"DRAFT\s*(\d+)\s*PENDING\s*(\d+)\s*REJECTED\s*(\d+)\s*APPROVED\s*(\d+)"
        page.wait_for_timeout(5000)
        m, streak, prev = None, 0, None
        for _ in range(15):
            t = page.inner_text("body")
            if "login" in page.url.lower():
                raise RuntimeError("not signed in")
            m = re.search(pat, t)
            cur = m.groups() if m else None
            streak = streak + 1 if cur and cur == prev else (1 if cur else 0)
            if streak >= 3:
                break
            prev = cur
            page.wait_for_timeout(4000)
        if not m:
            raise RuntimeError("manage-content counts not found (layout changed?)")
        got = dict(draft=int(m.group(1)), pending=int(m.group(2)),
                   rejected=int(m.group(3)), approved=int(m.group(4)))
        lvl = re.search(r"Contributor Level (\d+)", t, re.I)
        if lvl:
            got["contributor_level"] = int(lvl.group(1))
        return got

    page.goto("https://www.123rf.com/contributor/dashboard", wait_until="domcontentloaded")
    page.wait_for_timeout(7000)
    if "upload-id" in page.url:
        return counts_from_manage_content()
    d = re.sub(r"[ \t]+", " ", page.inner_text("body"))
    # 2026-10-05: 123RF's dashboard and earning-details pages answer with their
    # own "An unexpected error has occurred." page even for a signed-in session.
    # That page has no "Contributor Level", which used to be read as "not signed
    # in" and discarded the whole row. A signed-out visit redirects to a login
    # URL, so the error text alone is not a sign-in failure: report the counts and
    # mark the money as unmeasured (a 0 balance here would be a lie).
    dash_error = "unexpected error has occurred" in d.lower()
    if "login" in page.url.lower() or ("Contributor Level" not in d and not dash_error):
        raise RuntimeError("not signed in")
    out = {}
    if dash_error:
        out["money_unavailable"] = 1
    else:
        # Label-then-value on separate lines, same shape as Shutterstock's
        # earnings page; "Total Earnings" is lifetime, mapped to balance to match
        # how the Shutterstock collector already reports its lifetime total.
        m = re.search(r"Total Earnings\s*\n?\s*\$?([\d,]+\.?\d*)", d, re.I)
        if m:
            out["balance"] = num(m.group(1))
        m = re.search(r"Total Downloads\s*\n?\s*([\d,]+)", d, re.I)
        if m:
            out["downloads"] = num(m.group(1))
        m = re.search(r"Contributor Level (\d+)", d, re.I)
        if m:
            out["contributor_level"] = int(m.group(1))

    page.goto("https://www.123rf.com/contributor/upload-history", wait_until="domcontentloaded")
    page.wait_for_timeout(7000)
    if "upload-id" in page.url:
        out.update(counts_from_manage_content())
        return out
    t = re.sub(r"[ \t]+", " ", page.inner_text("body"))
    # One row per content type: "Photos 0 286 0 0", "Editorial photos 0 291 0 0",
    # Vectors, Videos, ... (draft pending rejected approved). Matching only the
    # first "Photos" row reported 286 instead of the true 577 pending: the
    # Editorial photos row (291) was dropped, which showed up as 291 images
    # vanishing from the pipeline on 2026-09-26. Sum every row for the totals and
    # keep the per-type pending counts so nothing hides inside the sum again.
    rows = re.findall(r"^(Photos|Mobile uploads|Editorial photos|AI Images|AI Videos|Vectors|"
                      r"Videos|Editorial videos|Audio)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s*$", t, re.M)
    if rows:
        tot = [0, 0, 0, 0]
        for name, *vals in rows:
            vals = [int(v) for v in vals]
            tot = [a + b for a, b in zip(tot, vals)]
            if vals[1]:
                out[re.sub(r"\W+", "_", name.lower()) + "_pending"] = vals[1]
        out.update(draft=tot[0], pending=tot[1], rejected=tot[2], approved=tot[3])
    if "contributor_level" not in out:
        m = re.search(r"Contributor Level (\d+)", t, re.I)
        if m:
            out["contributor_level"] = int(m.group(1))
    return out


def collect_vecteezy(page):
    """Portfolio counts plus unpaid earnings from the Vecteezy contributor site.

    Added 2026-10-05. contributors.vecteezy.com is a single-page app, so each page
    needs a few seconds before its text lands. Two pages:

      /portfolio  tab labels "Pending Review", "Approved (24)", "Not Approved (1)".
                  The pending tab prints no number while it is empty, so a missing
                  "(n)" on that tab reads as 0 only once the other two tabs have
                  rendered (otherwise the page simply was not ready).
      /earnings   "Unpaid Download & Referral Earnings", "Other Earnings",
                  "Unconfirmed Earnings" and "Total Unpaid Earnings (After Tax)",
                  all in dollars, plus "Total Downloads" for the selected period
                  (the page defaults to Month To Date, so it is downloads_mtd).
                  Amounts are estimates refreshed every 24 hours; confirmed money
                  appears under Payments after month end (paid about the 15th).

    Signed out, the site bounces to a login page and the "My Portfolio" menu item
    is absent, which is the sign-in check. A profile-completion modal overlays the
    pages for new accounts; it does not hide the text, so it needs no handling.
    """
    def read(url, ready, tries=8):
        page.goto(url, wait_until="domcontentloaded")
        t = ""
        for _ in range(tries):
            page.wait_for_timeout(2500)
            t = re.sub(r"[ \t]+", " ", page.inner_text("body"))
            if "My Portfolio" not in t and ("login" in page.url.lower() or "sign" in page.url.lower()):
                raise RuntimeError("not signed in")
            if re.search(ready, t):
                return t
        if "My Portfolio" not in t:
            raise RuntimeError("not signed in")
        raise RuntimeError(f"vecteezy page never showed {ready!r} (layout changed or slow)")

    out = {}
    t = read("https://contributors.vecteezy.com/portfolio", r"Approved\s*\((\d+)\)")
    out["approved"] = int(re.search(r"Approved\s*\((\d+)\)", t).group(1))
    m = re.search(r"Not Approved\s*\((\d+)\)", t)
    out["not_approved"] = int(m.group(1)) if m else 0
    m = re.search(r"Pending Review\s*\((\d+)\)", t)
    out["pending"] = int(m.group(1)) if m else 0

    t = read("https://contributors.vecteezy.com/earnings", r"Total Unpaid Earnings")
    def amt(label):
        m = re.search(label + r"\s*(?:\([^)]*\))?\s*\$\s*([\d,]+\.?\d*)", t, re.I)
        return float(m.group(1).replace(",", "")) if m else None
    bal = amt(r"Total Unpaid Earnings")
    if bal is not None:
        out["balance"] = bal
    for key, label in (("unpaid_download_referral", r"Unpaid Download & Referral Earnings"),
                       ("other_earnings", r"Other Earnings"),
                       ("unconfirmed_earnings", r"Unconfirmed Earnings")):
        v = amt(label)
        if v is not None:
            out[key] = v
    m = re.search(r"Total Downloads\s*\n?\s*([\d,]+)", t)
    if m:
        out["downloads_mtd"] = int(m.group(1).replace(",", ""))
    return out


def collect_depositphotos(page):
    """Seller's Menu counts plus the Sold table, read with in-page fetch().

    Depositphotos' contributor side has no public API (its API suite is
    buyer/partner only), but both pages are server-rendered, so a credentialed
    fetch() from the signed-in tab returns them in under a second each -- no
    render waits. During the examination test every seller page redirects to
    files_menu_examination.html; that is reported as examination_pending and
    there is simply no money to read (a real zero, not an error).
    """
    page.goto("https://depositphotos.com/files.html", wait_until="domcontentloaded")
    page.wait_for_timeout(1500)
    r = page.evaluate("""async () => {
      const get = async u => { const x = await fetch(u, {credentials: 'include'});
        const d = new DOMParser().parseFromString(await x.text(), 'text/html');
        return {url: x.url, text: d.body.innerText, doc: d}; };
      const f = await get('/files.html');
      const s = await get('/sales.html');
      const rows = [...s.doc.querySelectorAll('tr')].map(tr => [...tr.children].map(c => c.innerText.trim()))
                     .filter(c => c.length >= 8 && /\\d{4}/.test(c.join(' ')) && /\\$/.test(c.join(' ')));
      const earned = s.doc.querySelector('.earned-money-menu');
      return {files_url: f.url, files: f.text, sales_url: s.url, sales: s.text, rows: rows,
              earned: earned ? earned.innerText.trim() : ''};
    }""")
    t = re.sub(r"[ \t]+", " ", r["files"])
    if "/login" in r["files_url"].lower() or "Seller's Menu" not in t:
        raise RuntimeError("not signed in")
    out = {"examination_pending": "files_menu_examination" in r["files_url"]
                                  or "Examination Test" in t}
    for label, key in (("Online", "online"), ("Pending", "pending"),
                       ("Unfinished", "unfinished"), ("Rejected", "rejected"),
                       ("Deactivated", "deactivated")):
        m = re.search(rf"\b{label}\s*(\d+)", t)
        if m:
            out[key] = int(m.group(1))
    if "sales.html" in r["sales_url"]:
        # Last cell is NET EARNED; rows are one sale each. The "Balance: $0.00" in the page header is the BUYER
        # credit balance, not contributor earnings: reading it kept the balance at $0.00 through four sales
        # (2026-10-28 to 2026-12-01), so none reached the dashboard. Earnings are the sum of the Net Earned cells.
        out["sales"] = len(r["rows"])
        out["balance"] = round(sum(num(row[-1]) or 0 for row in r["rows"]), 3)
        # The account bar (.earned-money-menu) carries Depositphotos' own earnings total. The Sold table shows one page
        # of rows behind a "Load More" button, so once sales outgrow that page the row sum falls short. Keep the total
        # beside the sum and flag a gap over 10 cents (on 2026-12-10 the bar said $0.65 against a $0.612 row sum,
        # with every row shown) so a truncated table shows up instead of silently under-counting.
        earned = num(r.get("earned") or "")
        if earned is not None and re.search(r"\d", r.get("earned") or ""):
            out["earned_total"] = earned
            if earned - out["balance"] > 0.10:
                out["rows_gap"] = round(earned - out["balance"], 3)
                print(f"  WARN depositphotos: Sold table sums ${out['balance']} but the account bar says ${earned};"
                      " rows may be hidden behind Load More", file=sys.stderr, flush=True)
    return out


def parse_etsy_stats(t):
    """Read the all-time tiles from the Etsy Stats page's body text (whitespace collapsed).

    Etsy's 2026-10 redesign (seen 10-29) dropped the "Orders" tile and renamed "Item favorites" to
    "Total favorites". Orders then come from Revenue / Average order value, which the page still shows;
    with no revenue there were no orders. The old labels are still accepted in case either layout returns.
    """
    out = {}
    for labels, key in ((("Visits",), "visits"), (("Orders",), "sales"),
                        (("Item favorites", "Total favorites"), "favorites"),
                        (("Shop follows",), "followers"), (("Reviews",), "reviews")):
        for label in labels:
            m = re.search(rf"\b{label} (\d[\d,]*)", t)
            if m:
                out[key] = num(m.group(1))
                break
    m = re.search(r"\bRevenue \$([\d,]+\.\d{2})", t)
    if m:
        out["revenue"] = num(m.group(1))
    m = re.search(r"Conversion rate ([\d.]+)%", t)
    if m:
        out["conversion_pct"] = num(m.group(1))
    if "sales" not in out and "revenue" in out:
        m = re.search(r"Average order value \$([\d,]+\.\d{2})", t)
        aov = num(m.group(1)) if m else None
        if out["revenue"] == 0:
            out["sales"] = 0
        elif aov:
            out["sales"] = round(out["revenue"] / aov)
    return out


def collect_etsy(page):
    """Etsy shop PurplelinkDesigns: all-time shop stats plus active listings.

    Added 2026-09-24, the day the shop opened with printable-download
    listings. Shop Manager's Stats page takes date_range=all_time, so visits,
    orders and revenue are cumulative like every other platform's balance and
    the dashboard's day-over-day deltas mean something. Orders are recorded as
    "sales" and revenue as "revenue" so the existing money/sales rollups pick
    them up without special cases.
    """
    page.goto("https://www.etsy.com/your/shops/me/stats?date_range=all_time",
              wait_until="domcontentloaded")
    page.wait_for_timeout(7000)
    if re.search(r"signin|/login", page.url, re.I):
        raise RuntimeError("not signed in")
    t = re.sub(r"\s+", " ", page.inner_text("body"))
    if "Shop stats" not in t:
        raise RuntimeError("not signed in")
    out = parse_etsy_stats(t)
    if "visits" not in out or "sales" not in out:
        raise RuntimeError("Etsy stats layout changed: visits/orders not found")

    page.goto("https://www.etsy.com/your/shops/me/tools/listings", wait_until="domcontentloaded")
    page.wait_for_timeout(6000)
    t = re.sub(r"\s+", " ", page.inner_text("body"))
    # The authoritative count is the "Listing status" filter's Active radio
    # label ("Active43"). That sidebar is collapsed at the collector's window
    # size, so it never appears in inner_text; read the radio's label from
    # the DOM. Counting "N in stock" rows is only a last resort: the page
    # shows 40 per page, so it read 40 for a 43-listing shop (2026-09-28).
    n = page.evaluate("""() => { const r = document.querySelector('input[type=radio][value=active]');
        const m = r && ((r.closest('label') || r.parentElement).textContent || '').match(/Active\\s*(\\d+)/);
        return m ? parseInt(m[1]) : null }""")
    if n is None:
        m = re.search(r"\bActive\s*(\d+)", t)
        n = int(m.group(1)) if m else None
    if n is None:
        rows = len(re.findall(r"\d[\d,]*\s+in stock", t))
        if rows < 40:           # a full page means there may be more pages
            n = rows
    out["active_listings"] = n
    return out


# Fine Art America (collect_faa) left the daily crawl 2026-12-18 (Ben, photo overhaul plan): $0 since October, and its
# session ends server-side within hours, so it cost a sign-in a day. Each month's order profit is entered by hand with
# scripts/record-photo-month.py fineartamerica, on the same monthly reminder as Getty. collect_faa is kept.
PLATFORMS = [("adobe_stock", collect_adobe),
             ("alamy", collect_alamy), ("alamy_qc", collect_alamy_qc),
             ("alamy_measures", collect_alamy_measures),
             ("alamy_sales", collect_alamy_sales),
             ("shutterstock", collect_shutterstock),
             ("123rf", collect_123rf),
             ("depositphotos", collect_depositphotos),
             ("etsy", collect_etsy)]

# Getty (collect_getty, collect_getty_stats) dropped from the daily crawl 2026-10-18 (Ben): ESP's sign-in expired
# every few days and Getty only pays on a monthly statement anyway. Each statement's total is now entered by hand
# with scripts/record-getty-month.py, prompted by a monthly reminder. The collectors are kept for a one-off run.

# Vecteezy (collect_vecteezy) dropped from the daily crawl 2026-10-20 (Ben): its sign-in expired within a week of every
# login and it pays once a month (about the 15th, for the month before). Each month's confirmed earnings are entered
# by hand with scripts/record-photo-month.py vecteezy, on the same monthly reminder as Getty.

# Dreamstime dropped from the daily crawl 2026-09-03: its anti-bot "Press &
# Hold" challenge blocks the automation profile often enough that it stopped
# being worth the auto-login wait, and there's no contributor-side API to fall
# back to (Dreamstime's API products are all buyer-side -- see
# scripts/dreamstime-sales.py's docstring). collect_dreamstime is still
# defined above; pass --include-dreamstime to run it on a given day by hand.
DREAMSTIME = ("dreamstime", collect_dreamstime)


CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
# Not 9222-9229: something on this Mac hides any Chrome running a debug port
# in that range within a second of launch (2026-09-23: a fresh profile on
# 9225 hid, the same profile on 9234 stayed visible), which made every
# sign-in prompt vanish before it could be used.
CDP_PORT = 9340


def launch_chrome(headless=True):
    """Start an ordinary Chrome with a debug port and attach to it.

    NOT launch_persistent_context: a Playwright-launched Chrome gets fingerprinted
    and Alamy/Shutterstock/FAA answer it with 403 Forbidden or a login redirect no
    matter how valid the cookies are. Attaching over CDP to a normally-started
    Chrome is indistinguishable from the user's own browsing and sails through.
    """
    import socket, subprocess, time as _t
    def up():
        with socket.socket() as s:
            s.settimeout(0.4)
            return s.connect_ex(("127.0.0.1", CDP_PORT)) == 0

    def probe():
        """('ok'|'busy'|'dead'). An open port is NOT proof of a working browser:
        after a crash it keeps answering from a dead process with no browser
        context. But a FAILED probe is not proof of a dead one either -- when a
        second Playwright client is already attached, connect_over_cdp raises
        'Browser context management is not supported' against a completely
        healthy Chrome. Treating that as dead is what killed a browser holding
        freshly signed-in Getty and Fine Art America sessions."""
        if not up():
            return "dead"
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as _p:
                _b = _p.chromium.connect_over_cdp(f"http://127.0.0.1:{CDP_PORT}")
                _pg = _b.contexts[0].new_page()
                _pg.close()
            return "ok"
        except Exception as e:
            msg = str(e).lower()
            if "context management" in msg or "already" in msg or "target closed" in msg:
                return "busy"            # someone else is driving it — leave it alone
            return "dead"

    # A Chrome that holds the profile but never answers is hung: clear it first (at most a normal quit, then a force
    # quit), instead of failing every sweep until someone notices (2026-12-24).
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from cdp_tab import may_launch, profile_in_use, stop_browsers
    try:
        may_launch()
    except SystemExit as e:
        raise RuntimeError(str(e)) from None

    state = probe()
    if state == "dead" and up():
        # One failure is not enough to justify killing a browser that may hold
        # every session we have. Re-probe before concluding anything.
        _t.sleep(4)
        state = probe()

    if state == "ok":
        return None                      # a real browser is already there
    if state == "busy":
        raise SystemExit(
            "Another process is already attached to Chrome on port "
            f"{CDP_PORT}. Two Playwright clients cannot share one CDP endpoint.\n"
            "Wait for it to finish rather than restarting Chrome -- restarting "
            "destroys every signed-in session in the profile.")
    if up():
        # Before killing anything: a Chrome whose last tab was closed keeps the
        # port open with ZERO targets, and Playwright then fails with "Browser
        # context management is not supported" -- indistinguishable from a real
        # zombie. Opening a target through the plain CDP HTTP API revives it
        # WITHOUT a restart, which is the difference between keeping every
        # signed-in session and losing all of them.
        try:
            import urllib.request
            urllib.request.urlopen(
                urllib.request.Request(f"http://127.0.0.1:{CDP_PORT}/json/new?about:blank",
                                       method="PUT"), timeout=6).read()
            _t.sleep(3)
            if probe() == "ok":
                return None
        except Exception:
            pass
        # Genuinely a zombie: port open, no usable browser, revival failed.
        stop_browsers()
        _t.sleep(2)
    # A Chrome stuck in the kernel survives the kill and keeps the port (2026-12-20). Look for the process: the
    # hung port sometimes accepts a connection and sometimes resets it, so up() cannot tell.
    if profile_in_use():
        raise RuntimeError(f"the automation Chrome is hung and still holds port {CDP_PORT}. "
                           "Quit it; if it will not quit, restart the Mac.")
    args = [CHROME, f"--remote-debugging-port={CDP_PORT}",
            f"--user-data-dir={PROFILE}", "--no-first-run",
            "--no-default-browser-check",
            # The profile lives on the external SSD (moved 2026-10-05; ~/.photo-automation-chrome
            # is a symlink to /Volumes/Extreme SSD/Chrome-Profiles/photo-automation-chrome).
            # Chrome downloads a ~4 GB on-device AI model into the profile by default; the
            # collector never uses it, so keep it out.
            "--disable-features=OptimizationGuideOnDeviceModel,OnDeviceModelService",
            "about:blank"]
    if headless:
        args.insert(1, "--headless=new")
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(40):
        if up():
            # An open port is not a working browser: the HTTP endpoint can lag the
            # socket by a second or two, and 2026-10-09's 07:00 run died on
            # "Connection refused" from exactly that gap.
            if wait_for_cdp(30):
                return proc
            break
        _t.sleep(0.5)
    quit_chrome(proc)
    raise RuntimeError("Chrome did not open its debug port")


# FAA and Getty ESP keep their login in session-only cookies (PHPSESSID, unisess), and Chrome drops
# those whenever it quits, so both needed a fresh sign-in every day (Ben, 2026-10-10). Keep a copy of
# just those platforms' cookies, written only after a run in which they read fine, and put them back
# before the next run. No password is involved. File is outside the repo, owner-readable only.
SESSION_COOKIE_FILE = Path.home() / ".purplelink" / "session-cookies.json"
SESSION_COOKIE_SITES = {"fineartamerica": ("fineartamerica.com",), "getty": ("gettyimages.com",),
                        "getty_stats": ("gettyimages.com",)}
SESSION_COOKIE_DAYS = 30


def _cookie_domains(platforms):
    return sorted({d for k in platforms for d in SESSION_COOKIE_SITES.get(k, ())})


def save_session_cookies(platforms):
    """Save the cookies of the given platforms (names whose read just succeeded or were just signed in)."""
    domains = _cookie_domains(platforms)
    if not domains:
        return
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from cdp_tab import Tab
        t = Tab.new(background=True)
        try:
            allc = t.send("Network.getAllCookies").get("cookies", [])
        finally:
            t.close()
        keep = [c for c in allc if any(c["domain"].lstrip(".").endswith(d) for d in domains)]
        try:
            old = json.loads(SESSION_COOKIE_FILE.read_text())
        except Exception:
            old = {}
        old.update({d: [c for c in keep if c["domain"].lstrip(".").endswith(d)] for d in domains})
        SESSION_COOKIE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = SESSION_COOKIE_FILE.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            json.dump(old, fh)
        os.replace(tmp, SESSION_COOKIE_FILE)
        print(f"  saved login cookies for {', '.join(domains)} ({sum(len(v) for v in old.values())} cookies)", flush=True)
    except Exception as e:
        print(f"  WARN save cookies: {type(e).__name__}: {e}", flush=True)


def restore_session_cookies():
    """Put back saved session-only cookies that Chrome dropped. Never overwrites a cookie Chrome has now."""
    try:
        saved = json.loads(SESSION_COOKIE_FILE.read_text())
    except Exception:
        return
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from cdp_tab import Tab
        t = Tab.new(background=True)
        try:
            have = {(c["name"], c["domain"], c["path"]) for c in t.send("Network.getAllCookies").get("cookies", [])}
            n = 0
            for cookies in saved.values():
                for c in cookies:
                    if (c["name"], c["domain"], c["path"]) in have:
                        continue
                    p = {k: c[k] for k in ("name", "value", "domain", "path", "secure", "httpOnly", "sameSite") if k in c}
                    # Session-only cookies get a real expiry; persistent ones keep theirs.
                    exp = c.get("expires", -1)
                    p["expires"] = exp if exp and exp > 0 else time.time() + SESSION_COOKIE_DAYS * 86400
                    if p["expires"] < time.time():
                        continue
                    if t.send("Network.setCookie", **p).get("success"):
                        n += 1
        finally:
            t.close()
        if n:
            print(f"  restored {n} saved login cookie(s)", flush=True)
    except Exception as e:
        print(f"  WARN restore cookies: {type(e).__name__}: {e}", flush=True)



def quit_chrome(proc):
    """Terminate gracefully so Chrome flushes cookies. A hard kill loses the
    session and the next run reports everything as signed out."""
    if proc is None:
        return
    import time as _t
    proc.terminate()
    for _ in range(20):
        if proc.poll() is not None:
            return
        _t.sleep(0.5)
    proc.kill()


def wait_for_cdp(max_s=60):
    """True once Chrome's HTTP debug endpoint answers (not merely its port)."""
    import urllib.request
    t0 = time.time()
    while True:
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{CDP_PORT}/json/version", timeout=3).read()
            return True
        except Exception:
            if time.time() - t0 >= max_s:
                return False
            time.sleep(1)


def network_up(timeout=5):
    """DNS plus a TCP connect to a host that is not ours (our own site can be down)."""
    import socket
    try:
        socket.create_connection(("www.apple.com", 443), timeout=timeout).close()
        return True
    except OSError:
        return False


def wait_for_network(max_s=300):
    """Block until the network works. Seconds waited, or -1 on timeout.

    The 07:00 job often fires at wake, before Wi-Fi and DNS are back. Every page
    then fails to load, and a page that did not load looks the same as a login
    page, so a whole day was recorded as 'not signed in' (2026-10-07)."""
    t0 = time.time()
    while not network_up():
        if time.time() - t0 >= max_s:
            return -1
        time.sleep(5)
    return time.time() - t0


# Failure shapes that are about the connection or the browser, not about a dead
# session. These get one retry after the network is confirmed up.
_TRANSIENT = ("failed to fetch", "timed out", "websocket", "connection", "broken pipe",
              "net::", "err_", "didn't render", "did not render", "no numeric fields",
              "target closed", "remote end closed", "http error 5")


def _is_transient(msg):
    m = msg.lower()
    return any(t in m for t in _TRANSIENT)


# Where to send the user for each platform when a collector reports a dead
# session. ESP, not contributors.gettyimages.com -- that one is public
# marketing and looks logged-in whether or not you actually are.
LOGIN_URLS = {
    # /login.html now answers "Page Not Found" (2026-10-02). The control panel
    # redirects an anonymous visitor to a working sign-in, and lands on the
    # panel itself once signed in.
    "fineartamerica": "https://fineartamerica.com/controlpanel/main",
    "adobe_stock": "https://contributor.stock.adobe.com/en/uploads",
    "alamy": "https://www.alamy.com/log-in/",
    "dreamstime": "https://www.dreamstime.com/manage-account",
    "shutterstock": "https://submit.shutterstock.com/",
    "123rf": "https://www.123rf.com/contributor/dashboard",
    "depositphotos": "https://depositphotos.com/files.html",
    "etsy": "https://www.etsy.com/signin",
}

# Only these failure shapes get the interactive fallback. A dead session
# ("not signed in") and a solvable anti-bot challenge are things a human
# sitting at the browser can fix in seconds. Everything else -- a slow
# render, a changed layout, a genuine platform outage -- would just show the
# person a page that looks fine and waste their time waiting for nothing to
# happen, so those still fail immediately and get reported as before.
def _needs_human(err_msg):
    m = err_msg.lower()
    return "not signed in" in m or "anti-bot human check" in m


def _wait_for_fix(page, url, fn, budget_s=180, front=True):
    """Bring the login/challenge page to the front and retry fn(page) every
    few seconds until it stops raising or the budget runs out.

    This only makes sense with a HEADED browser -- bring_to_front() has
    nothing to raise on a headless one. run() forces headed whenever the
    fallback is enabled, which is the whole point of this function existing.
    """
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=60_000)
        if front:
            page.bring_to_front()
    except Exception:
        pass
    # bring_to_front() alone was not enough: verified 2026-08-27 that after a
    # run finished, Chrome WAS the frontmost app but sitting on about:blank --
    # CDP raised the tab within its own window but never made the browser
    # window itself jump above whatever else was in front (or across Spaces).
    # A real macOS "activate" on the app is the belt-and-suspenders fix.
    try:
        import subprocess as _sp
        if front:
            _sp.run(["osascript", "-e", 'tell application "Google Chrome" to activate'],
                    capture_output=True, timeout=5)
    except Exception:
        pass
    # Never call fn(page) while the person is still on a sign-in screen: every
    # collector starts with page.goto(), so retrying on a timer yanked the
    # login tab away every 5s and wiped half-typed credentials (FAA,
    # 2026-09-23: "the window hides itself too quickly"). Watch the URL
    # passively instead and only retry once it has left the login flow.
    login_markers = ("login", "signin", "sign-in", "auth", "sso", "ims-na1",
                     "upload-id", "challenge", "captcha", "verify")
    def on_login_screen():
        try:
            u = page.url.lower()
        except Exception:
            return True
        if not any(m in u for m in login_markers):
            return False
        # FAA signs you in and then drops you on "Page Not Found" at
        # /login.html (Ben, 2026-10-02): the URL still says login but the
        # login is over, so retry the collector instead of waiting on it.
        try:
            title = (page.evaluate("document.title") or "").lower()
        except Exception:
            title = ""
        return "page not found" not in title

    deadline = time.time() + budget_s
    while time.time() < deadline:
        time.sleep(3)
        if on_login_screen():
            continue
        try:
            return fn(page)
        except Exception:
            # fn navigated away; put the sign-in page back for another try.
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=60_000)
            except Exception:
                pass
    return fn(page)


def run_sequential(headless=True, auto_login=True, login_budget_s=180, include_dreamstime=False):
    from playwright.sync_api import sync_playwright
    OUT.mkdir(parents=True, exist_ok=True)
    entry = {"date": datetime.date.today().isoformat(),
             "collected_at": datetime.datetime.now().isoformat(timespec="seconds"),
             "platforms": {}}
    # A login prompt only means something if there is a window to show it in.
    # Headless Chrome has no OS window bring_to_front() can raise, so the
    # fallback silently forces headed rather than pretending to offer it.
    if auto_login:
        headless = False
    platforms = PLATFORMS + [DREAMSTIME] if include_dreamstime else PLATFORMS
    proc = launch_chrome(headless=headless)
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(f"http://127.0.0.1:{CDP_PORT}")
        ctx = browser.contexts[0]
        for name, fn in platforms:
            # A fresh tab per platform. Sharing one page let a redirect or an
            # interstitial from the previous site bleed into the next collector
            # and read as "signed out".
            page = ctx.new_page()
            recovered = False
            try:
                got = fn(page)
                # A collector that returns only nulls has silently failed --
                # usually an expired session that didn't trip the sign-in check.
                # Reporting that as OK would freeze a stale number on the
                # dashboard and look like "no change", which is worse than a gap.
                # Judge health on the NUMBERS only. A collector whose sole
                # surviving field is a string (a profile URL, a page snippet)
                # has scraped nothing useful but would otherwise pass as OK.
                nums = [v for v in got.values()
                        if isinstance(v, (int, float)) and not isinstance(v, bool)]
                if got and not nums:
                    raise RuntimeError("no numeric fields scraped (layout changed or session expired)")
                entry["platforms"][name] = {"ok": True, **got}
                print(f"  OK   {name}")
            except Exception as e:
                url = LOGIN_URLS.get(name)
                if auto_login and url and _needs_human(str(e)):
                    print(f"  ...  {name}: {str(e)[:70]} -- opening the page for you, "
                          f"waiting up to {login_budget_s}s", flush=True)
                    try:
                        got = _wait_for_fix(page, url, fn, budget_s=login_budget_s)
                        nums = [v for v in got.values()
                                if isinstance(v, (int, float)) and not isinstance(v, bool)]
                        if got and not nums:
                            raise RuntimeError("no numeric fields scraped after sign-in")
                        entry["platforms"][name] = {"ok": True, **got}
                        print(f"  OK   {name} (after sign-in)")
                        recovered = True
                    except Exception as e2:
                        entry["platforms"][name] = {"ok": False,
                                                    "error": f"{type(e2).__name__}: {e2}"[:160]}
                        print(f"  WARN {name}: still failing after waiting: "
                              f"{type(e2).__name__}: {str(e2)[:80]}")
                else:
                    entry["platforms"][name] = {"ok": False, "error": f"{type(e).__name__}: {e}"[:160]}
                    print(f"  WARN {name}: {type(e).__name__}: {str(e)[:80]}")
            finally:
                # Only close on success. A tab left open on failure is the
                # whole point of the fallback: closing it the instant the wait
                # budget expires means the login page flashes by and is gone
                # by the time anyone actually looks at the screen -- verified
                # 2026-08-27, screen showed about:blank because every platform
                # that needed a sign-in had already opened AND closed its tab
                # before the run finished. Leaving it open means a person who
                # checks a minute later, or five, still finds it waiting.
                if entry["platforms"].get(name, {}).get("ok"):
                    try:
                        page.close()
                    except Exception:
                        pass
    quit_chrome(proc)
    hist = load_history()
    hist = [h for h in hist if h["date"] != entry["date"]] + [entry]
    hist.sort(key=lambda h: h["date"])
    HISTORY.write_text(json.dumps(hist, indent=2))
    append_snapshots(entry)
    print(f"\nwrote {HISTORY} ({len(hist)} day(s) of history)")
    return entry


class CdpPage:
    """The slice of Playwright's Page API the collectors use, over raw CDP.

    Why: Playwright allows ONE client on this Chrome (a second gets "Browser
    context management is not supported") and hangs when synced extensions
    load, so the collectors could never run at the same time. Each CdpPage is
    its own tab on its own websocket, so many can run in parallel threads."""

    def __init__(self, background=True):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from cdp_tab import Tab
        self.tab = Tab.new(background=background)
        self.request = _CdpRequest(self)

    @property
    def url(self):
        return self.tab.eval("location.href") or ""

    def goto(self, url, wait_until="domcontentloaded", timeout=30000):
        self.tab.send("Page.navigate", url=url)
        time.sleep(0.5)
        end = time.time() + timeout / 1000
        while time.time() < end:
            try:
                if self.tab.eval("document.readyState") in ("interactive", "complete"):
                    return
            except Exception:
                pass
            time.sleep(0.3)
        raise TimeoutError(f"goto {url} timed out")

    def reload(self, wait_until="domcontentloaded"):
        self.tab.send("Page.reload")
        time.sleep(0.5)
        self.goto(self.url)

    def wait_for_timeout(self, ms):
        """Wait up to `ms`, but return early once the page has finished
        loading and its text has stopped changing for 2.5s (min 2s). Most
        collectors used fixed 6-11s pauses; this cuts them to what the page
        actually needs and never waits longer than the original pause."""
        end = time.time() + ms / 1000
        time.sleep(min(ms / 1000, 2.0))
        last, since = None, time.time()
        while time.time() < end:
            try:
                sig = self.tab.eval("document.readyState+'|'+(document.body?document.body.innerText.length:0)")
            except Exception:
                sig = None
            if sig != last:
                last, since = sig, time.time()
            elif sig and sig.startswith("complete|") and time.time() - since >= 2.5:
                return
            time.sleep(0.5)

    def inner_text(self, selector, timeout=None):
        return self.tab.eval(f"(document.querySelector({json.dumps(selector)})||{{}}).innerText||''") or ""

    def evaluate(self, js, arg=None):
        return self.tab.eval(f"({js})()")

    def select_option(self, selector, label=None):
        self.tab.eval(f"""(()=>{{const s=document.querySelector({json.dumps(selector)});
            const o=[...s.options].find(o=>o.text.trim()==={json.dumps(label)});
            Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,'value').set.call(s,o.value);
            s.dispatchEvent(new Event('input',{{bubbles:true}})); s.dispatchEvent(new Event('change',{{bubbles:true}}))}})()""")

    def bring_to_front(self):
        self.tab.front()

    def close(self):
        self.tab.close()


class _CdpRequest:
    def __init__(self, page):
        self.page = page

    def get(self, url, **kw):
        r = self.page.tab.eval(f"""fetch({json.dumps(url)},{{credentials:'include',headers:{{Accept:'application/json'}}}})
            .then(async r=>({{status:r.status,text:await r.text()}}))""")
        return _CdpResponse(r["status"], r["text"])


class _CdpResponse:
    def __init__(self, status, text):
        self.status, self._text = status, text
        self.ok = 200 <= status < 300

    def json(self):
        return json.loads(self._text)

    def text(self):
        return self._text


PASS_DEADLINE_S = 900          # the parallel pass has run 25 and 42 minutes when sites hung


def run(**kw):
    """_run_inner, but Chrome is always closed afterwards, even on an error."""
    state = {"proc": None}
    try:
        return _run_inner(state, **kw)
    finally:
        quit_chrome(state["proc"])


def _run_inner(state, headless=True, auto_login=True, login_budget_s=300, include_dreamstime=False, workers=6):
    """Collect every platform in parallel, each in its own tab.

    Phase 1 runs all collectors at once with no login prompts. Any that
    report "not signed in" keep their tab open, all the sign-in pages are
    put up together, and each is retried the moment its URL leaves the login
    flow, so signing in to several sites takes one pass instead of a wait per
    site."""
    from concurrent.futures import ThreadPoolExecutor
    import concurrent.futures as _cf
    import threading
    OUT.mkdir(parents=True, exist_ok=True)
    started = time.time()
    entry = {"date": datetime.date.today().isoformat(),
             "collected_at": datetime.datetime.now().isoformat(timespec="seconds"),
             "platforms": {}}
    lock = threading.Lock()
    platforms = PLATFORMS + [DREAMSTIME] if include_dreamstime else PLATFORMS
    # Pages cannot load without a network, and an unloaded page reads as signed out.
    net_wait = wait_for_network(300)
    if 0 <= net_wait < 3:
        net_wait = 0                 # a fast first check is not "the network was down"
    if net_wait != 0:
        print(f"  note: network {'came up after %.0fs' % net_wait if net_wait > 0 else 'still down after 300s; going on anyway'}", flush=True)
    # No Playwright client here, so an already-running Chrome is simply used as
    # is; launch_chrome's "another client attached" refusal doesn't apply.
    up = wait_for_cdp(3)
    state["proc"] = None if up else launch_chrome(headless=False if auto_login else headless)
    chrome_launched = not up
    restore_session_cookies()
    chrome_lock = threading.Lock()
    pages, needs_login = {}, []
    transient_fail = []

    def numeric_ok(got):
        nums = [v for v in got.values() if isinstance(v, (int, float)) and not isinstance(v, bool)]
        return (not got) or bool(nums)

    def record(name, got, note=""):
        if got and not numeric_ok(got):
            raise RuntimeError("no numeric fields scraped (layout changed or session expired)")
        with lock:
            entry["platforms"][name] = {"ok": True, **got}
            print(f"  OK   {name}{note}", flush=True)

    def open_tab():
        """A new tab, riding out Chrome still starting up and relaunching it once if it died."""
        last = None
        for attempt in range(4):
            try:
                return CdpPage(background=True)
            except Exception as e:
                last = e
                if attempt == 1 and not wait_for_cdp(3):
                    with chrome_lock:
                        if not wait_for_cdp(3):
                            print("  note: Chrome stopped answering; relaunching it", flush=True)
                            state["proc"] = launch_chrome(headless=False if auto_login else headless) or state["proc"]
                time.sleep(3 * (attempt + 1))
        raise last

    def work(item):
        name, fn = item
        err, offline = None, False
        for attempt in (1, 2):
            page = None
            try:
                page = open_tab()
                pages[name] = page
                record(name, fn(page))
                page.close()
                return
            except Exception as e:
                err = e
                offline = not network_up()
                # Retry once when the cause was the connection or a cold browser, not the account.
                # On a freshly launched Chrome the first pass read 'not signed in' on pages that
                # then loaded fine 15s later (2026-10-09: 9 of 13 platforms recovered on the retry),
                # so a signed-out result is retried when this run started Chrome or the network was down.
                retry = offline or _is_transient(str(e)) or ((net_wait != 0 or chrome_launched) and _needs_human(str(e)))
                if attempt == 1 and retry:
                    with lock:
                        print(f"  ...  {name}: {type(e).__name__}: {str(e)[:60]} -- retrying", flush=True)
                    if offline:
                        wait_for_network(180)
                    else:
                        time.sleep(15)
                    try:
                        page and page.close()
                    except Exception:
                        pass
                    continue
                break
        e = err
        url = LOGIN_URLS.get(name)
        with lock:
            if auto_login and url and _needs_human(str(e)) and not offline:
                needs_login.append((name, fn, url))
                print(f"  ...  {name}: {str(e)[:60]} -- will need you to sign in", flush=True)
            else:
                entry["platforms"][name] = {"ok": False, "error": f"{type(e).__name__}: {e}"[:160]}
                if offline or _is_transient(str(e)):
                    transient_fail.append(name)
                print(f"  WARN {name}: {type(e).__name__}: {str(e)[:80]}", flush=True)

    t0 = time.time()
    ex = ThreadPoolExecutor(max_workers=workers)
    futs = {ex.submit(work, item): item[0] for item in platforms}
    done, not_done = _cf.wait(futs, timeout=PASS_DEADLINE_S)
    for f in done:
        if f.exception() is not None:
            with lock:
                entry["platforms"][futs[f]] = {"ok": False,
                    "error": f"{type(f.exception()).__name__}: {f.exception()}"[:160]}
                transient_fail.append(futs[f])
                print(f"  WARN {futs[f]}: {type(f.exception()).__name__}: {str(f.exception())[:80]}", flush=True)
    for f in not_done:
        with lock:
            entry["platforms"].setdefault(futs[f], {"ok": False, "error": f"TimeoutError: no answer after {PASS_DEADLINE_S}s"})
            transient_fail.append(futs[f])
            print(f"  WARN {futs[f]}: still running after {PASS_DEADLINE_S}s; moving on", flush=True)
    ex.shutdown(wait=False, cancel_futures=True)
    needs_login = [n for n in needs_login if n[0] not in entry["platforms"]]
    print(f"  ({time.time() - t0:.0f}s for the parallel pass)", flush=True)

    if needs_login:
        names = ", ".join(n for n, _, _ in needs_login)
        print(f"  Sign in to: {names}. Every sign-in page is open now; each retries the "
              f"moment it sees you signed in (up to {login_budget_s}s).", flush=True)
        for name, _fn, url in needs_login:       # last one opened ends up in front
            try:
                pages[name].goto(url, timeout=60_000)
                pages[name].bring_to_front()
            except Exception:
                pass
        try:
            import subprocess as _sp
            _sp.run(["osascript", "-e", 'tell application "Google Chrome" to activate'],
                    capture_output=True, timeout=5)
        except Exception:
            pass

        def fix(item):
            name, fn, url = item
            page = pages[name]
            try:
                got = _wait_for_fix(page, url, fn, budget_s=login_budget_s, front=False)
                record(name, got, " (after sign-in)")
                page.close()
            except Exception as e2:
                with lock:
                    entry["platforms"][name] = {"ok": False, "error": f"{type(e2).__name__}: {e2}"[:160]}
                    print(f"  WARN {name}: still failing after waiting: {type(e2).__name__}: {str(e2)[:80]}", flush=True)

        with ThreadPoolExecutor(max_workers=len(needs_login)) as ex:
            list(ex.map(fix, needs_login))

    # Per-sale ledgers (Adobe, Shutterstock, Getty) while the signed-in Chrome is
    # still up. A failure here must never cost the day's snapshot.
    try:
        import subprocess as _sp
        r = _sp.run([sys.executable, str(Path(__file__).resolve().parent / "sales-ledgers.py")],
                    capture_output=True, text=True, timeout=120)
        for line in (r.stdout + r.stderr).strip().splitlines():
            print(f"  ledger {line}", flush=True)
    except Exception as e:
        print(f"  WARN sales ledgers: {type(e).__name__}: {e}", flush=True)
    save_session_cookies([k for k, v in entry["platforms"].items() if v.get("ok")])
    quit_chrome(state["proc"])
    hist = save_entry(entry)
    entry = next(h for h in hist if h["date"] == entry["date"])      # the merged day
    append_snapshots(entry)
    print(f"\nwrote {HISTORY} ({len(hist)} day(s) of history); total {time.time() - t0:.0f}s")
    plats = entry["platforms"]
    summary = {"date": entry["date"], "started": datetime.datetime.fromtimestamp(started).isoformat(timespec="seconds"),
               "seconds": round(time.time() - started), "network_wait_s": round(net_wait),
               "chrome_launched": chrome_launched,
               "ok": sorted(k for k, v in plats.items() if v.get("ok")),
               "failed": {k: v.get("error", "")[:120] for k, v in plats.items() if not v.get("ok")},
               "transient": sorted(set(transient_fail))}
    try:
        (OUT / "last-run.json").write_text(json.dumps(summary, indent=2))
    except OSError:
        pass
    entry = dict(entry); entry["_summary"] = summary
    return entry



def append_snapshots(entry):
    """Append today's numbers to a tidy long-format CSV.

    One row per (date, platform, metric). Same shape as the TikTok pipeline's
    growth.csv, so the same kind of week-over-week analysis works here.
    Re-running on the same day replaces that day's rows rather than duplicating.
    """
    import csv as _csv
    ANALYTICS.mkdir(parents=True, exist_ok=True)
    rows = []
    # Replace only the swept platforms' rows for the day. Rows for platforms entered by hand
    # (record-photo-month.py: getty, vecteezy, fineartamerica) are kept even when dated today;
    # dropping every row of the day would erase a month total entered before that day's sweep.
    swept = set(entry["platforms"])
    if SNAPSHOTS.exists():
        rows = [r for r in _csv.DictReader(open(SNAPSHOTS))
                if r["snapshot_date"] != entry["date"] or r["platform"] not in swept
                or r["metric"] == "statement_month_total" or r["note"].endswith("entered by hand")]
    for platform, data in entry["platforms"].items():
        if not data.get("ok"):
            rows.append({"snapshot_date": entry["date"], "platform": platform,
                         "metric": "collector_ok", "value": 0,
                         "note": data.get("error", "")[:80]})
            continue
        for k, v in data.items():
            if k == "ok" or v is None or isinstance(v, bool):
                continue
            if isinstance(v, str):
                continue                      # snippets aren't timeseries
            rows.append({"snapshot_date": entry["date"], "platform": platform,
                         "metric": k, "value": v, "note": ""})
        rows.append({"snapshot_date": entry["date"], "platform": platform,
                     "metric": "collector_ok", "value": 1, "note": ""})
    rows.sort(key=lambda r: (r["snapshot_date"], r["platform"], r["metric"]))
    with open(SNAPSHOTS, "w", newline="") as fh:
        w = _csv.DictWriter(fh, fieldnames=["snapshot_date", "platform", "metric", "value", "note"])
        w.writeheader(); w.writerows(rows)
    print(f"wrote {SNAPSHOTS} ({len(rows)} rows)")


def _faa_signed_in(ctx):
    """True when FAA's control panel opens without bouncing to a sign-in page (own tab, closed after)."""
    page = ctx.new_page()
    try:
        page.goto(LOGIN_URLS["fineartamerica"], wait_until="domcontentloaded", timeout=30_000)
        page.wait_for_timeout(3000)
        u = page.url.lower()
        return "fineartamerica.com/controlpanel" in u and "login" not in u and "signin" not in u
    except Exception as e:
        print(f"  (FAA check: {type(e).__name__}; treating as not signed in)")
        return False
    finally:
        page.close()


def login():
    from playwright.sync_api import sync_playwright
    # One tab per platform, taken from LOGIN_URLS so this list can never drift from
    # the collectors again (the old hard-coded list sent FAA to a dead login.html
    # and never opened 123RF, Depositphotos or Etsy). getty_stats shares the
    # getty ESP login, so it gets no tab of its own.
    swept = {k for k, _ in PLATFORMS}
    tabs = [(k, u) for k, u in LOGIN_URLS.items() if k != "getty_stats" and (k != "fineartamerica" or k in swept)]
    print("Opening a SEPARATE browser profile (~/.photo-automation-chrome), not your\n"
          "everyday Chrome. Signing in to your normal browser does NOT give the\n"
          "collector a session -- they keep different cookie stores.\n\n"
          "Sign in to each tab:")
    for i, (k, u) in enumerate(tabs, 1):
        print(f"  {i}. {k}  ({u})")
    print("Then press Enter here.")
    proc = launch_chrome(headless=False)
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(f"http://127.0.0.1:{CDP_PORT}")
        ctx = browser.contexts[0]
        for _name, url in tabs:
            try:
                ctx.new_page().goto(url, wait_until="commit", timeout=30_000)
            except Exception as e:   # a redirecting sign-in page (Adobe) aborts the first navigation; the tab is still open
                print(f"  (tab for {url}: {type(e).__name__}, leaving it open)")
        input("\nPress Enter here once you've signed in to all of them...")
        # FAA's login lives in one session-only cookie (PHPSESSID) that this script copies to
        # ~/.purplelink/session-cookies.json for the daily run. It used to copy it without looking,
        # so a signed-out FAA tab overwrote a good saved login and still printed "saved" (2026-12-14:
        # the very next run was "not signed in"). Check first; save only a login that works.
        while any(k == "fineartamerica" for k, _ in PLATFORMS) and not _faa_signed_in(ctx):
            ans = input("\nFine Art America is NOT signed in. Sign in on its tab (choose Artist),\n"
                        "then press Enter to check again, or type s and Enter to skip FAA: ")
            if ans.strip().lower().startswith("s"):
                print("  FAA skipped: its saved login was left as it was.")
                break
        else:
            if any(k == "fineartamerica" for k, _ in PLATFORMS):
                print("  FAA: signed in")
                save_session_cookies(["fineartamerica"])
    # graceful quit so the cookies actually reach disk
    quit_chrome(proc)
    print("sessions saved to", PROFILE)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--sequential", action="store_true",
                    help="old one-platform-at-a-time Playwright path (fallback)")
    ap.add_argument("--login", action="store_true")
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--headed", action="store_true", help="run visibly, for debugging")
    ap.add_argument("--no-auto-login", action="store_true",
                    help="don't pop up a login page on a dead session; just "
                         "fail like before. Auto-login is on by default and "
                         "forces a headed browser so it has a window to show.")
    ap.add_argument("--login-wait", type=int, default=300,
                    help="seconds to wait per platform for you to sign in "
                         "before giving up on it (default 180)")
    ap.add_argument("--include-dreamstime", action="store_true",
                    help="Dreamstime is off the daily crawl (its anti-bot "
                         "challenge blocks the automation profile too often "
                         "to be worth it, and there's no contributor API). "
                         "Pass this to try it anyway on a given run.")
    a = ap.parse_args()
    if a.login:
        login()
    elif a.show:
        h = load_history()
        print(json.dumps(h[-1] if h else {}, indent=2))
    else:
        rc = 0
        try:
            res = (run_sequential if a.sequential else run)(
                headless=not a.headed, auto_login=not a.no_auto_login,
                login_budget_s=a.login_wait, include_dreamstime=a.include_dreamstime)
            sm = (res or {}).get("_summary")
            if sm:
                # 0 = done; 3 = some platforms failed for connection reasons, worth retrying
                # later today; 4 = nothing collected at all.
                rc = 4 if not sm["ok"] else 3 if sm["transient"] else 0
        except BaseException as e:
            import traceback
            traceback.print_exc()
            rc = 2
        import subprocess
        # Mail second: it survives when browser sessions don't, so it fills gaps
        # the scraper leaves. Failure here must not lose the browser results.
        try:
            subprocess.run([sys.executable, str(ROOT / "scripts" / "mail-collect.py"),
                            "--days", "1"], timeout=300)
        except Exception as e:
            print(f"  WARN mail-collect: {type(e).__name__}: {e}")
        # regenerate the HTML view
        subprocess.run([sys.executable, str(ROOT / "scripts" / "photo-dashboard.py")])
        sys.stdout.flush(); sys.stderr.flush()
        os._exit(rc)
