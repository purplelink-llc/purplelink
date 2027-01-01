"""Modal app for the purplelink LaTeX tools backend."""
import asyncio
import datetime
import hashlib
import logging
import os
import sys
import time
import re
import uuid

import modal

logger = logging.getLogger(__name__)

import stripe_account as _stripe_account
from latextools import annual, lab
from latextools import core

# Buddy's facts block (latextools/buddy_facts.py) is build output, not in git: write it from site/llms.txt whenever
# this file runs here (every `modal deploy`, every test run), before Modal uploads the latextools package. In the
# container the uploaded copy is already there.
if modal.is_local():
    from latextools import buddy_build as _buddy_build
    _buddy_build.write_facts()
from latextools.durable_dict import DurableDict
from latextools.safe_exec import minimal_env, run_pandoc_plain, run_pandoc_sandboxed

# Pandoc Lua filter: replace every image with its alt text (or nothing), so no
# local path or URL named in user Markdown is ever opened or embedded.
NO_IMAGES_LUA = """
function Image(el)
  return pandoc.Span(el.caption)
end
"""

app = modal.App("purplelink-latextools")

# Debian security fixes for packages that come with Modal's base image (libpng, expat, freetype, zlib, OpenSSL ...):
# apt_install only fetches the packages it names. Modal caches a layer by its text, so change the date to refresh it.
# It goes after pip_install: a layer placed before it would reinstall the Python packages, and loose pins would move.
SYSTEM_PATCH_DATE = "2026-12-24"
SYSTEM_PATCH = (
    f"echo system packages as of {SYSTEM_PATCH_DATE}"
    " && apt-get update -qq"
    " && DEBIAN_FRONTEND=noninteractive apt-get upgrade -y -qq -o Dpkg::Options::=--force-confold"
    " && rm -rf /var/lib/apt/lists/*"
)

# Pinned TeX Live + toolchain image.
image = (
    modal.Image.debian_slim(python_version="3.11")
    .apt_install(
        "texlive-latex-recommended",
        "texlive-latex-extra",
        "texlive-fonts-recommended",
        "texlive-xetex",
        # Journal and conference classes (IEEEtran, acmart, elsarticle, llncs, revtex), siunitx and algorithm
        # packages, and pgfplots. Without them the IEEE, ACM and Elsevier templates failed with "Emergency stop"
        # (2026-10-23 replay of 16 realistic documents).
        "texlive-publishers",
        "texlive-science",
        "texlive-pictures",
        # bbm and dsfont (the \mathbbm{1} and \mathds{1} indicator functions common in ML and statistics papers) and
        # other font packages. A diff upload failed three times on 2026-11-18 with "File not found: bbm.sty".
        "texlive-fonts-extra",
        "latexmk",
        "latexdiff",
        "biber",
        "pandoc",
    )
    .apt_install("poppler-utils")
    .apt_install("ghostscript")
    .pip_install(
        # Web stack pinned explicitly so the resolved starlette and multipart are known and scannable
        # (security baseline 2026-10-16: fastapi 0.115.2 forced starlette 0.40.0 with open advisories).
        "fastapi[standard]==0.163.2",
        "starlette==1.11.2",
        "python-multipart==0.0.35",
        "anyio>=4.14.2",
        "idna>=3.15",
        "python-docx==1.1.2",
        "lxml>=6.1.0,<7",
        "bibtexparser==1.4.4",
        "httpx==0.27.2",
        "markitdown[pdf,docx,pptx,xlsx]==0.1.6",
        # Paper Review (paid) tool deps
        "pdfplumber==0.11.11",
        "pdf2image==1.17.1",
        "pillow>=13.0.0,<14",
        "pypdf==7.4.2",   # PDF annotation rendering
    )
    .run_commands(SYSTEM_PATCH)
    # Append paranoid hardening to the texmf config via the Debian texmf.d
    # mechanism, then verify it took effect at build time (fail the build if not).
    .add_local_file("texmf.cnf", "/etc/texmf/texmf.d/99-hardening.cnf", copy=True)
    .run_commands(
        "update-texmf",
        "test \"$(kpsewhich -var-value=openin_any)\" = p",
        "test \"$(kpsewhich -var-value=shell_escape)\" = f",
        "test \"$(kpsewhich -var-value=openout_any)\" = p",
    )
    .add_local_python_source("latextools")
    .add_local_python_source("stripe_account")
    # add_local_python_source ships .py files only; Wording Review's rule file is data the free page shares.
    .add_local_file("latextools/prose_rules.json", "/root/latextools/prose_rules.json")
    # AI-SCoRe (/score/submit) reads its 42-item checklist from this data file at run time.
    .add_local_file("latextools/score_checklist.json", "/root/latextools/score_checklist.json")
)

# Isolated JVM image for the free PDF-structure tool. The opendataloader-pdf
# PyPI package bundles the CLI JAR (Apache-2.0 v2.x) + LICENSE/NOTICE/
# THIRD_PARTY; we add only a JRE for it to shell out to. Kept separate from
# `image` above so the other free tools' cold starts stay unaffected. Pinned
# >= 2.0 so the core stays Apache-2.0 (pre-2.0 was MPL).
opendataloader_image = (
    modal.Image.debian_slim(python_version="3.11")
    .apt_install("openjdk-17-jre-headless")
    .pip_install("opendataloader-pdf==2.4.7")   # exact: a newer release changes the Markdown it writes
    .run_commands(SYSTEM_PATCH)
    .run_commands(
        "java -version",
        # Fail the build loudly if the bundled JAR is missing.
        "python -c \"import opendataloader_pdf, glob, os; "
        "p=os.path.dirname(opendataloader_pdf.__file__); "
        "assert glob.glob(os.path.join(p,'jar','*.jar')), 'bundled JAR missing'\"",
    )
    .add_local_python_source("latextools")
    .add_local_python_source("stripe_account")
)

# Persistent, low-volume counter store for rate limiting.
rate_dict = modal.Dict.from_name("latextools-rate", create_if_missing=True)

# ---- Paid-tool persistent storage ----------------------------------------
# Single shared token store across all paid products (Paper Review, Cover
# Letter, Anonymity Check, Citation Gap, Revision, Response Review, Volume
# Packs). Each token carries its `product` field so the submit endpoint can
# dispatch correctly. Keys are session_id from Stripe.
#   paper_tokens_dict[session_id]       = { tokens: [token, ...], product, redeemed: bool, ... }
#   paper_jobs_dict[token]              = pipeline progress / result dict
#   paper_token_claims_dict[token]      = True (written once, atomically, to
#                                          gate concurrent /submit races)
#   paper_token_index_dict[token]       = session_id (reverse index so token
#                                          lookups are O(1) instead of a full
#                                          scan of paper_tokens_dict)
# Records that must outlive modal.Dict's 7-day inactivity expiry (packs,
# unsubscribes, referral codes) also get a copy on this Volume; see
# latextools/durable_dict.py.
durable_volume = modal.Volume.from_name("paper-review-durable", create_if_missing=True)


def _is_volume_pack(entry) -> bool:
    return isinstance(entry, dict) and not entry.get("expires_at")


def _is_multi_review(entry) -> bool:
    """An order of more than one review (volume pack, plan, Publication Pack, annual reward). Its links go to
    different people, so one link's holder is not told the order's session id or given its invoice."""
    if not isinstance(entry, dict):
        return False
    if entry.get("lab_plan") or entry.get("product_key") == lab.PUBLICATION_PACK:
        return True
    cfg = entry.get("product_cfg") or PAID_PRODUCTS.get(entry.get("product_key", ""), {})
    # Replacement tokens (attempt 2 or later) do not turn a single purchase into a pack.
    attempts = entry.get("attempts") or {}
    originals = sum(1 for t in entry.get("tokens") or [] if int(attempts.get(t, 1)) == 1)
    return int(cfg.get("qty", 1) or 1) > 1 or originals > 1


paper_tokens_dict = DurableDict(
    modal.Dict.from_name("paper-review-tokens", create_if_missing=True),
    durable_volume, "paper-tokens", keep=_is_volume_pack,
)
paper_jobs_dict = modal.Dict.from_name("paper-review-jobs", create_if_missing=True)
paper_token_claims_dict = modal.Dict.from_name("paper-review-token-claims", create_if_missing=True)
paper_token_index_dict = modal.Dict.from_name("paper-review-token-index", create_if_missing=True)
# Paper Review annual plans (docs/designs/paper-review-growth.md, Part D): one record per subscription plus a
# sub:<subscription_id> index; see latextools/annual.py. Durable (a plan outlives modal.Dict's 7-day idle expiry).
annual_plans_dict = DurableDict(
    modal.Dict.from_name("paper-review-annual-plans", create_if_missing=True),
    durable_volume, "annual-plans",
)

# Permanent per-job cost ledger — unlike paper_jobs_dict (deleted on first
# status read, by design, for data minimization), this never expires. Keyed
# uniquely per job so concurrent writes never race on a shared list. Written
# once, right after a job finishes (success or failure), by both pipeline
# functions below. Used to calibrate pricing against real Anthropic usage —
# see docs/paper-review-runbook.md "Cost & margin tracking". Kept on the
# durable Volume too, so "never expires" holds past the Dict's 7-day expiry;
# scripts/traffic-dashboard reads it the same way.
#   usage_ledger_dict["<token[:16]>_<finished_at>"] = {
#       ts, product, tier, status, price_charged_usd,
#       input_tokens, output_tokens, cost_usd, models,
#       purchase, sold_as, attempt,   # job -> order link, see _order_link
#       viewed_at,                    # first time the finished report was served, see /paper-review/status
#   }
usage_ledger_dict = DurableDict(
    modal.Dict.from_name("paper-review-usage-ledger", create_if_missing=True),
    durable_volume, "usage-ledger",
)
# Daily counts of free-check runs (/paper-review/preview), for the funnel dashboard:
#   preview_counts_dict["preview:<YYYY-MM-DD>:<ok|error|limited>:<container>"] = n
# One key per container and day, so two containers never overwrite each other's increments; readers sum the keys
# that share the "preview:<day>:<outcome>:" prefix. Durable: the counts feed a rate the dashboard shows for weeks.
preview_counts_dict = DurableDict(
    modal.Dict.from_name("paper-review-preview-counts", create_if_missing=True),
    durable_volume, "preview-counts",
)
_PREVIEW_CONTAINER = uuid.uuid4().hex[:8]


# User agents that are not a person checking a paper: crawlers, link checkers, headless browsers, HTTP libraries
# and our own probe (scripts/probe_free_tools.py). Same list as the wallpaper download counter
# (netlify/functions/wallpaper-download.mjs, #938). They still get the preview; they are only left out of the count.
_PREVIEW_NOT_A_VISITOR_UA = re.compile(
    "bot|crawl|spider|slurp|preview|facebookexternalhit|headless|linkcheck|purplelink-probe|"
    "curl|wget|python-requests|python-urllib|python-httpx|aiohttp|httpclient|node-fetch|undici|axios|"
    "go-http-client|okhttp|java/|libwww-perl|scrapy|^node$",
    re.IGNORECASE,
)


def _preview_counts_visitor(user_agent: str | None) -> bool:
    """True when a free-check request should be counted: a non-empty UA that is not a bot or tool."""
    ua = (user_agent or "").strip()
    return bool(ua) and not _PREVIEW_NOT_A_VISITOR_UA.search(ua)


def _count_preview(status_code: int) -> None:
    """Bump today's counter for one free-check request: 200 ok, 429 limited,
    anything else error. Never raises: counting must not break the check."""
    outcome = "ok" if status_code == 200 else ("limited" if status_code == 429 else "error")
    key = f"preview:{datetime.datetime.utcnow().strftime('%Y-%m-%d')}:{outcome}:{_PREVIEW_CONTAINER}"
    try:
        preview_counts_dict[key] = int(preview_counts_dict.get(key, 0) or 0) + 1
    except Exception:
        logger.exception("preview counter write failed")


# Buddy, the site chat (docs/designs/buddy-chat.md): the on/off flag, spend totals, cap slots, Buddy's last
# replies per conversation (1 hour), and the free-check claims, all under prefixed keys.
buddy_dict = modal.Dict.from_name("buddy-chat", create_if_missing=True)


def _buddy_claims() -> DurableDict:
    """The `claim:` keys of buddy_dict ("one free check per inbox"), with a
    durable copy so a claim outlives the Dict's 7-day expiry. Built per call
    so it follows buddy_dict and durable_volume when tests swap them."""
    return DurableDict(buddy_dict, durable_volume, "buddy-claims", key_prefix="claim:")


def _buddy_flags() -> DurableDict:
    """The `flag:` keys of buddy_dict (chat on or off, the 20% code), with a durable copy: a quiet week used to
    expire them, which turned the code off and would have turned a switched-off chat back on.
    scripts/buddy_flag.py writes both copies."""
    return DurableDict(buddy_dict, durable_volume, "buddy-flags", key_prefix="flag:")

# Lifecycle email automation — post-purchase tips/review-request/win-back
# sequence, driven entirely by lifecycle_email_sweep() below.
#   customer_lifecycle_dict[session_id] = {
#       email, manuscript_title, purchased_at, last_stage_sent, last_sent_at,
#   }
#   lifecycle_optout_dict[email] = True   # written by /lifecycle/unsubscribe
# Both are durable: an entry can sit untouched for the 76 days between the
# review-request and win-back stages, and losing it would lose the record of
# what was already sent.
customer_lifecycle_dict = DurableDict(
    modal.Dict.from_name("paper-review-lifecycle", create_if_missing=True),
    durable_volume, "lifecycle",
)
lifecycle_optout_dict = DurableDict(
    modal.Dict.from_name("paper-review-lifecycle-optout", create_if_missing=True),
    durable_volume, "lifecycle-optout",
)


# Where each single-use tool's buyer uploads (mirrors successPath in
# netlify/functions/checkout.mjs). Paper Review uses its token link instead.
PURCHASE_UPLOAD_PATHS = {
    "cover-letter": "/tools/cover-letter/compose/",
    "anonymity-check": "/tools/anonymity-check/upload/",
    "journal-check": "/tools/paper-review/journal-check/upload/",
    "citation-gap": "/tools/citation-gap/upload/",
    "revision-review": "/tools/paper-review/revision/upload/",
    "response-review": "/tools/response-review/upload/",
    "response-draft": "/tools/response-review/draft/upload/",
    "resume-review": "/tools/resume-review/upload/",
    "prose-review": "/tools/wording-review/upload/",
    "prose-review-long": "/tools/wording-review/upload/",
}


def _purchase_start_link(session_id: str, entry: dict) -> str:
    """The link that starts a single purchase from any device."""
    from urllib.parse import quote as _q
    category = (entry.get("product_cfg") or {}).get("category", "")
    tokens = entry.get("tokens") or []
    if category == "paper-review" and tokens:
        return f"https://purplelink.llc/tools/paper-review/upload/?direct_token={_q(tokens[0])}"
    return f"https://purplelink.llc{PURCHASE_UPLOAD_PATHS.get(category, '/tools/')}?session_id={_q(session_id)}"


def _restart_link(session_id: str, entry: dict, replacement_token: str) -> str:
    """Where a buyer uses a replacement token, or "" when no page can take it. The session link opens every token of
    a purchase, so it is only given out for a single purchase."""
    from urllib.parse import quote as _q
    cfg = entry.get("product_cfg") or PAID_PRODUCTS.get(entry.get("product_key", ""), {})
    category = cfg.get("category", "")
    if not replacement_token:
        return ""
    if category == "paper-review":
        return f"https://purplelink.llc/tools/paper-review/upload/?direct_token={_q(replacement_token)}"
    if int(cfg.get("qty", 1) or 1) == 1 and category in PURCHASE_UPLOAD_PATHS:
        return f"https://purplelink.llc{PURCHASE_UPLOAD_PATHS[category]}?session_id={_q(session_id)}"
    return ""


# A single purchase still unused this long after paying gets one reminder,
# provided at least a day of its 7-day window is left.
PURCHASE_WAITING_AFTER_DAYS = 2


def _purchases_waiting(entries, now: float) -> list:
    """(session_id, entry) pairs for single purchases due a 'still waiting'
    email: paid at least PURCHASE_WAITING_AFTER_DAYS ago, never used, not
    reminded before, and more than a day from expiring. Packs never expire
    and are not included."""
    due = []
    for session_id, entry in entries:
        if not isinstance(entry, dict) or not entry.get("email"):
            continue
        expires_at = entry.get("expires_at", 0) or 0
        if not expires_at or expires_at - now < 86400:
            continue
        if entry.get("consumed_tokens") or entry.get("waiting_reminded_at"):
            continue
        if entry.get("source") in ("buddy-free", "deep-free-revision"):   # free, not a purchase: no "still waiting" email
            continue
        if now - (entry.get("created_at") or now) < PURCHASE_WAITING_AFTER_DAYS * 86400:
            continue
        due.append((session_id, entry))
    return due


def _email_key(email: str) -> str:
    """The form an address is compared in: opt-outs are stored under it and
    unsubscribe tokens are signed over it, so "Jane@Uni.edu" and
    "jane@uni.edu" are the same person everywhere."""
    return (email or "").strip().lower()

# Co-author exposure referral loop — a Paper Review buyer's completed
# report carries a personal referral code in its footer (see
# _referral_footer_md below). If a co-author they shared it with buys a
# review using that code AND a .edu email, both sides get a one-time $2
# credit (see _credit_referral, retired 2026-11-05 below). referral_dict maps code -> the original
# purchaser's email; codes only become live once that purchaser's own
# review completes (see paper_review_pipeline._run), since you can't share
# a code from a report you don't have yet.
referral_dict = DurableDict(
    modal.Dict.from_name("paper-review-referral", create_if_missing=True),
    durable_volume, "referral",
)
# Referrals for every product (latextools/referrals.py, 2026-11-05). Since then every buyer's code is live from
# their first purchase (not only after a finished review) and the .edu $2 credit is retired: a friend gets 20% off
# their first order and the referrer one free Standard review. buyer_ledger_dict: canonical email -> first paid
# order (what "first purchase" means). referral_rewards_dict: pending and paid rewards, plus the keys that stop one
# referred buyer paying out twice (shared with the annual plan's reward).
buyer_ledger_dict = DurableDict(
    modal.Dict.from_name("purplelink-buyer-ledger", create_if_missing=True),
    durable_volume, "buyer-ledger",
)
referral_rewards_dict = DurableDict(
    modal.Dict.from_name("purplelink-referral-rewards", create_if_missing=True),
    durable_volume, "referral-rewards",
)
# What each buyer paid for single Paper Reviews (canonical email -> {"purchases": [...]}), written at purchase
# time. Read only to show the annual plan comparison after a review (latextools/upgrades.py, 2026-11-05).
review_spend_dict = DurableDict(
    modal.Dict.from_name("paper-review-spend", create_if_missing=True),
    durable_volume, "review-spend",
)

# Customer feedback from the /feedback/ page (linked from the review-request
# email and the status page): a rating, an optional comment, and permission
# to quote. Keyed by a random id the page keeps so it can add the comment
# after the one-click rating. No email address is stored. Durable, since a
# quote someone allowed must still be there when it is used.
feedback_dict = DurableDict(
    modal.Dict.from_name("purplelink-feedback", create_if_missing=True),
    durable_volume, "feedback",
)
FEEDBACK_RATINGS = ("useful", "partly", "not_useful")
FEEDBACK_PRODUCTS = ("paper-review", "citation-gap", "anonymity-check", "journal-check", "cover-letter",
                     "revision-review", "response-review", "response-draft", "resume-review", "prose-review",
                     "prose-review-long", "moderntex", "other")


def _feedback_signature(session_id: str) -> str:
    """Signs a purchase's session id for the feedback links in its emails,
    so a rating from that link can be marked as from a real buyer."""
    import hashlib as _hashlib
    import hmac as _hmac
    secret = os.environ.get("SUBSCRIBE_SECRET", "")
    return _hmac.new(secret.encode(), f"feedback:{session_id}".encode(), _hashlib.sha256).hexdigest()[:32]


def _clean_feedback_text(value, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def feedback_summary(entries, recent: int = 20) -> dict:
    """Counts by product and rating, plus the latest comments, for the owner."""
    counts: dict = {}
    rows = []
    for _key, entry in entries:
        if not isinstance(entry, dict) or entry.get("rating") not in FEEDBACK_RATINGS:
            continue
        product = entry.get("product") or "other"
        counts.setdefault(product, {r: 0 for r in FEEDBACK_RATINGS})
        counts[product][entry["rating"]] += 1
        if entry.get("comment"):
            rows.append(entry)
    rows.sort(key=lambda e: e.get("at", 0), reverse=True)
    keep = ("at", "product", "rating", "comment", "quote_ok", "name", "field", "verified")
    return {"counts": counts, "recent_comments": [{k: e.get(k) for k in keep} for e in rows[:recent]]}

# Module-level (not just a local inside web()) so the scheduled sweep below
# can reference the same constant instead of hardcoding a second copy of
# the TTL.
PAPER_JOB_TTL_SECONDS = 24 * 3600          # 24h before stale jobs expire
# A job still "running" this long was killed: both pipelines stop at 1200 s, and a run stamps its own start.
PAPER_JOB_DEAD_SECONDS = 2 * 3600
PAPER_TOKEN_TTL_SECONDS = 7 * 24 * 3600    # a single purchase, and a replacement token, can be used for 7 days

# How long a completed review stays retrievable *after* it has first been
# successfully delivered. Protects against a refresh, a second tab, or a
# dropped response (backgrounded mobile tab, laptop sleep, flaky wifi)
# losing the only copy of a paid result. Short enough that we're not
# meaningfully "storing" reviews, long enough to cover a re-poll or a user
# noticing a blank tab and reloading it.
PAPER_RESULT_GRACE_SECONDS = 30 * 60       # 30 minutes after first delivery

# Free pre-payment preview (/paper-review/preview): deterministic reference
# and anonymity checks, no LLM. Counters live in rate_dict under hashed-IP
# keys, like every other limit here.
PREVIEW_HOURLY_LIMIT = 5            # per IP per UTC hour
PREVIEW_DAILY_LIMIT = 20            # per IP per UTC day
PREVIEW_GLOBAL_DAILY_LIMIT = 300    # all callers per UTC day
PREVIEW_TIMEOUT_SECONDS = 60
VALIDATE_BIB_NETWORK_BUDGET_SECONDS = 110   # the web function stops at 150 s
REQUEST_CROSSREF_IN_FLIGHT = 2              # per request, so requests share crossref_get's pacer in turn
# Keyed Semantic Scholar search answers 429 to about 4 in 10 requests at any spacing and allows 1 per second, so a
# long list is bound by that rate. Measured 2026-12-02 (50 entries, S2 only; keyless 2/50 checked in 3.8 s):
# turns/retries 1/3 -> 28/50 checked, cut at the 110 s budget; 2/1 -> 31/50 in 89 s; 2/0 -> 18/50 in 55 s;
# 1/0 -> 21/50 in 54 s. S2 is opt-in on the page, so the longer wait only reaches people who tick it.
REQUEST_S2_IN_FLIGHT = 2
VALIDATE_BIB_S2_RETRIES = 1
# A batch record (looked up by the entry's DOI) settles the S2 check only when its title clearly is the cited work;
# below this the entry gets the per-entry title search, as every entry did before the batch lookup (2026-12-02).
VALIDATE_BIB_S2_BATCH_MIN_MATCH = 0.8

# /paper-review/redeem-session limits, per hashed IP. A lookup that finds a
# paid order (a session_id or token we issued) only counts toward the high
# hourly ceiling, so a lab of buyers behind one campus NAT never runs out.
# Lookups that find nothing (404 pending, 400 malformed) carry the tighter
# limits: session ids and tokens are unguessable, so these only bound load.
# The miss limits leave room for the success page's own retries while a
# webhook is in flight (up to 15 per buyer).
REDEEM_LOOKUPS_PER_HOUR = 300       # every lookup, found or not
REDEEM_MISSES_PER_HOUR = 60         # lookups that found no order
REDEEM_MISSES_PER_DAY = 200
PREVIEW_DOCX_SECONDS = 40           # budget for converting a Word upload before the check
PREVIEW_MAX_CONCURRENT = 2          # per web container, so paid routes keep CPU

# Secrets — create via:
#   modal secret create anthropic-secret      ANTHROPIC_API_KEY="sk-ant-..."
#   modal secret create paper-review-shared   BACKEND_WEBHOOK_SECRET="<random>"
#   modal secret create stripe-secret         STRIPE_SECRET_KEY="sk_live_..."
#   modal secret create resend                RESEND_API_KEY="re_..."
# NOTE: the `resend-secret` secret exists too and holds a placeholder, not a key.
# Everything that sends mail reads `resend`. Verified 2026-09-04 by sending
# through both: `resend-secret` returns 401 invalid_api_key, `resend` returns 200.
anthropic_secret = modal.Secret.from_name("anthropic-secret")
paper_review_shared_secret = modal.Secret.from_name("paper-review-shared")
stripe_secret = modal.Secret.from_name("stripe-secret")
# New Stripe account (STRIPE_SECRET_KEY_NEW, STRIPE_NEW_ACCOUNT); the old stripe-secret stays for past buyers.
stripe_secret_new = modal.Secret.from_name("stripe-secret-new")
subscribe_secret = modal.Secret.from_name("subscribe-secret")
resend_secret = modal.Secret.from_name("resend")
# Feature flags for the coherence check (latextools/coherence.py). Holds COHERENCE_IN_REVIEW=1 since
# 2026-10-23 (Ben); edit the secret to turn it off: new containers read it at start.
coherence_flags_secret = modal.Secret.from_name("coherence-flags")
# The site chat's own key and signing secret, kept apart from anthropic-secret so the chat's spend has its
# own Console workspace limit and can never use the paid tools' key:
#   modal secret create buddy-secret BUDDY_ANTHROPIC_API_KEY="sk-ant-..." BUDDY_FREE_SECRET="<random>"
buddy_secret = modal.Secret.from_name("buddy-secret")
# OPENALEX_API_KEY (and S2_API_KEY once Semantic Scholar issues it); set with ~/.purplelink/bin/scholarly-keys.
scholarly_apis_secret = modal.Secret.from_name("scholarly-apis")

# Product catalog — single source of truth shared between the webhook
# (which maps Stripe price_id → product), the register-token endpoint
# (which mints the right number of tokens per pack), and the submit
# endpoints (which dispatch to the right pipeline). Each entry can be
# overridden by env vars at deploy time but the keys themselves are
# stable.
#
# MAX_PACK_QTY is a defensive upper bound on "qty" for any catalog entry.
# Today qty is only ever 1, 5, or 20 (static, not attacker-controlled), but
# register-token mints `qty` tokens synchronously and emails them all in one
# HTML message, so if qty is ever sourced from an env var override or a
# future admin-configurable pack size, an unbounded value could blow up the
# webhook (timeout, oversized email, Resend rejection). Enforced where qty
# is consumed in paper_review_register_token below.
MAX_PACK_QTY = 100
PAID_PRODUCTS: dict[str, dict] = {
    # Repriced 2026-07-03 for the Sonnet 4.5 -> Fable 5 model upgrade (see
    # DEFAULT_MODEL in latextools/papercheck.py). Fable 5 is ~$10/$50 per
    # MTok vs. Sonnet 4.5's $3/$15, and its newer tokenizer produces ~30%
    # more tokens for the same text — roughly 4.3x the COGS per review.
    # Prices below are sized off comment-estimated token counts (no real
    # usage data existed yet at repricing time) to leave a modest ~15-30%
    # margin after Anthropic + Stripe fees. Once backend/app.py's
    # usage_ledger_dict has real per-job cost data (see _write_usage_ledger),
    # revisit these against actual COGS — see docs/paper-review-runbook.md
    # "Cost & margin tracking".
    "paper-review-standard":    {"category": "paper-review", "tier": "standard", "qty": 1, "amount": 1400, "legacy_amounts": [900], "bundled_anonymity": True},
    "paper-review-journal":     {"category": "paper-review", "tier": "standard", "qty": 1, "amount": 2400, "legacy_amounts": [1100], "bundled_anonymity": True, "bundled_journal": True},
    "paper-review-deep":        {"category": "paper-review", "tier": "deep",     "qty": 1, "amount": 3900, "legacy_amounts": [1500], "bundled_anonymity": True, "bundled_journal": True},
    # Lab packs (2026-11-13): N Journal reviews each ($99 for 5, $349 for 20; $24 each singly). Pack tokens
    # carry the Journal tier's checklist and the anonymity scan. legacy_amounts: the old $38/$150 Standard packs,
    # accepted only so a checkout session opened before the reprice still delivers.
    "paper-review-pack-5":      {"category": "paper-review", "tier": "standard", "qty": 5,  "amount": 9900, "legacy_amounts": [3800], "bundled_anonymity": True, "bundled_journal": True},
    "paper-review-pack-20":     {"category": "paper-review", "tier": "standard", "qty": 20, "amount": 34900, "legacy_amounts": [15000], "bundled_anonymity": True, "bundled_journal": True},
    # A year of reviews: $79/year auto-renewing, 12 Journal reviews per paid year (annual.py). New sales stopped
    # 2026-11-13 (checkout gate PAPER_REVIEW_ANNUAL_OPEN); current subscribers keep renewing.
    "paper-review-annual":      {"category": "paper-review", "tier": "standard", "qty": 12, "amount": 7900, "bundled_anonymity": True, "bundled_journal": True},
    # Auxiliary paid tools — single/few-call pipelines, cheap even at Fable
    # rates, so these carry a wide margin rather than a thin one.
    "cover-letter":             {"category": "cover-letter", "qty": 1, "amount": 200},
    "anonymity-check":          {"category": "anonymity-check", "qty": 1, "amount": 200},
    # The $10 journal check offered after a Standard review (latextools/upgrades.py): the rule-based Journal
    # tier checklist for one journal, no model call. Its own category, so /paper-review/submit refuses it.
    # $10 since 2026-11-13: the gap between Standard ($14) and Journal ($24).
    "journal-check":            {"category": "journal-check", "qty": 1, "amount": 1000, "legacy_amounts": [200]},
    "citation-gap":             {"category": "citation-gap", "qty": 1, "amount": 300},
    "revision-review":          {"category": "revision-review", "qty": 1, "amount": 500, "legacy_amounts": [200]},
    "response-review":          {"category": "response-review", "qty": 1, "amount": 1200, "legacy_amounts": [600]},
    # Response Review with drafting (2026-11-13): drafts the letter, checks every stated change against the
    # revised manuscript, then runs the Response Review panel on the draft (latextools/response_draft.py).
    # Its own category, so a $12 critique token can never start a drafting run.
    "response-draft":           {"category": "response-draft", "qty": 1, "amount": 2400},
    # First non-academic product — same 3-persona-panel shape as
    # response-review (comparable cost), priced the same way ($5, between
    # citation-gap's $3 and response-review's $12) rather than a subscription,
    # to match the existing one-time-per-use pattern instead of introducing
    # a second business model on day one.
    "resume-review":            {"category": "resume-review", "qty": 1, "amount": 500},
    # Wording Review (2026-12-12, latextools/prose_review.py): sentence edits that remove AI-sounding wording, as Word
    # tracked changes, comments or a list. One model pass over the prose (about $0.25 at 12,000 words on Opus 5.5).
    # Priced by length; max_words is enforced at upload, before the token is used.
    "prose-review":             {"category": "prose-review", "qty": 1, "amount": 1200, "max_words": 12000},
    "prose-review-long":        {"category": "prose-review", "qty": 1, "amount": 2400, "max_words": 40000},
    # Lab plans (latextools/lab.py): subscriptions that grant reviews monthly. Registered by /lab/register, never by
    # register-token (which refuses them). Standard-tier reviews with anonymity and journal checks bundled.
    "lab-monthly":              {"category": "paper-review", "tier": "standard", "qty": 20, "amount": 19900,
                                 "bundled_anonymity": True, "bundled_journal": True},
    "lab-annual":               {"category": "paper-review", "tier": "standard", "qty": 20, "amount": 199000,
                                 "bundled_anonymity": True, "bundled_journal": True},
    "lab-plus-monthly":         {"category": "paper-review", "tier": "standard", "qty": 40, "amount": 34900,
                                 "bundled_anonymity": True, "bundled_journal": True},
    "lab-plus-annual":          {"category": "paper-review", "tier": "standard", "qty": 40, "amount": 349000,
                                 "bundled_anonymity": True, "bundled_journal": True},
    # Publication Pack ($59, one time): a Deep review, a Revision Review and a response letter draft, minted as
    # three entries by register-token (lab.mint_pack).
    "publication-pack":         {"category": "paper-review", "tier": "deep", "qty": 1, "amount": 5900,
                                 "bundled_anonymity": True, "bundled_journal": True},
}

ALLOWED_ORIGINS = [
    "https://purplelink.llc",
    "https://www.purplelink.llc",
]
# Allow the local dev origin only when explicitly opted in, so production does
# not advertise a cross-origin surface it never needs.
if os.environ.get("ALLOW_LOCAL_CORS") == "1":
    ALLOWED_ORIGINS.append("http://localhost:4200")


def _order_cost_ceiling(product_key: str) -> float | None:
    """Most the model calls for one order may cost: what the customer paid for it (a pack token is one unit
    of the pack), times ORDER_COST_CEILING_FACTOR (default 1.0). A normal order costs well under its price, so
    this only stops a runaway loop or an oversized input from spending more than the order brought in.
    Returns None (no ceiling) for a product with no price on file."""
    entry = PAID_PRODUCTS.get(product_key, {})
    amount = entry.get("amount")
    if not amount:
        return None
    try:
        factor = float(os.environ.get("ORDER_COST_CEILING_FACTOR", "1.0"))
    except ValueError:
        factor = 1.0
    return (amount / 100.0) / max(1, entry.get("qty", 1)) * factor


def _order_link(token: str) -> dict:
    """The job -> order link for the funnel dashboard: `purchase` is
    sha256(session_id)[:16], the same hash netlify/functions/sales.mjs puts on
    each order; `sold_as` is the product key that was bought (the ledger's own
    `product_key` is derived from tier and journal, so a pack token logs as
    standard); `attempt` counts the token's tries (a replacement token issued
    after a failed job is attempt 2). Empty when the token's session is not
    found. Never raises."""
    try:
        session_id = paper_token_index_dict.get(token)
        if not session_id:
            return {}
        entry = paper_tokens_dict.get(session_id)
        link = {"purchase": hashlib.sha256(str(session_id).encode("utf-8")).hexdigest()[:16]}
        if isinstance(entry, dict):
            link["sold_as"] = entry.get("product_key")
            link["attempt"] = int((entry.get("attempts") or {}).get(token, 1))
        return link
    except Exception:
        logger.exception("order link lookup failed for token=%s", token[:12])
        return {}


def _write_usage_ledger(token: str, product_key: str, status: str, usage) -> str | None:
    """Persist a permanent per-job cost record and return its key (None if the
    write failed). `usage` is a papercheck.UsageTracker collected around the
    job's LLM calls (may have zero records if the job errored before any
    call). Never raises — a logging failure must not take down the pipeline."""
    import time as _time

    entry = PAID_PRODUCTS.get(product_key, {})
    link = _order_link(token)
    # What this one job earns at list price: the product actually bought (a pack token logs as standard) divided by
    # its quantity, so a pack-5 review counts $19.80, not $14. Comps and discounts are in the funnel's order join.
    sold = PAID_PRODUCTS.get(link.get("sold_as") or "", entry)
    record = {
        "ts": _time.time(),
        "product_key": product_key,
        "status": status,
        "price_charged_usd": entry.get("amount", 0) / 100.0,
        "unit_price_usd": round(sold.get("amount", 0) / 100.0 / max(int(sold.get("qty", 1) or 1), 1), 2),
        "input_tokens": usage.total_input_tokens,
        "cache_read_tokens": usage.total_cache_read_tokens,
        "cache_creation_tokens": usage.total_cache_creation_tokens,
        "output_tokens": usage.total_output_tokens,
        "cost_usd": round(usage.total_cost_usd, 4),
        "cost_by_model": usage.cost_by_model() if hasattr(usage, "cost_by_model") else {},
        "models": usage.models_used(),
        **link,
    }
    key = f"{token[:16]}_{record['ts']}"
    try:
        usage_ledger_dict[key] = record
        logger.info("usage_ledger %s", record)
    except Exception:
        logger.exception("usage_ledger write failed for token=%s", token[:12])
        return None
    return key


def _prepend_source_note(markdown: str, note: str) -> str:
    """Put `note` under the report's title line, or at the top if there is none."""
    first, sep, rest = markdown.partition("\n")
    if first.startswith("# "):
        return f"{first}\n\n{note}\n{sep}{rest.lstrip(chr(10))}" if rest else f"{first}\n\n{note}\n"
    return f"{note}\n\n{markdown}"


def _purchase_for_token(token: str) -> tuple[str | None, dict | None]:
    """(session id, purchase record) that a token belongs to, or (None, None)."""
    session_id = paper_token_index_dict.get(token)
    if session_id:
        entry = paper_tokens_dict.get(session_id)
        return session_id, entry if isinstance(entry, dict) else None
    for sid, entry in list(paper_tokens_dict.items()):
        if isinstance(entry, dict) and token in (entry.get("tokens") or []):
            return sid, entry
    return None, None


def _reissue_token_on_failure(token: str) -> str | None:
    """The replacement token for a job that failed after its own token was spent.

    One failed token has exactly one replacement, however often this runs (a restarted container, the daily sweep, a
    repeat call): the first caller's candidate wins an atomic claim and every later caller gets that same token. A
    caller that finds the claim but not the token in the purchase record finishes the write, so a crash between the
    two steps, or a concurrent write of the record that dropped the token, is repaired by calling again.

    Returns None if the purchase cannot be found or the write failed. Never raises: the caller still has to record
    the job's error status."""
    import secrets as _secrets
    import time as _time

    try:
        session_id, entry = _purchase_for_token(token)
        if not session_id:
            # The customer is told replacement_token is null; without this line nothing says why.
            logger.warning("token reissue: no purchase found for failed token=%s", token[:12])
            return None
        if entry is None:
            logger.warning("token reissue: purchase record unreadable for failed token=%s", token[:12])
            return None

        replaced_by = dict(entry.get("replaced_by") or {})
        new_token = replaced_by.get(token)
        if not new_token:
            new_token = _secrets.token_urlsafe(32)
            claim = "reissue:" + token
            if not paper_token_claims_dict.put(claim, new_token, skip_if_exists=True):
                new_token = paper_token_claims_dict.get(claim)
        tokens = list(entry.get("tokens") or [])
        if token not in replaced_by or new_token not in tokens:
            now = _time.time()
            if new_token not in tokens:
                tokens.append(new_token)
            entry["tokens"] = tokens
            replaced_by[token] = new_token
            entry["replaced_by"] = replaced_by
            # The failed token is spent, the replacement is not.
            entry["consumed_tokens"] = list(set(entry.get("consumed_tokens") or []) | {token})
            entry["last_reissued_at"] = now
            # The replacement is the next attempt at the same purchase (see _order_link).
            attempts = dict(entry.get("attempts") or {})
            attempts[new_token] = int(attempts.get(token, 1)) + 1
            entry["attempts"] = attempts
            if entry.get("expires_at"):
                # A purchase near the end of its 7 days still gets 7 days to use the replacement. 0 means no expiry.
                entry["expires_at"] = max(float(entry["expires_at"]), now + PAPER_TOKEN_TTL_SECONDS)
            if entry.get("lab_plan"):
                # A lab batch's replacement token traces back to the original, so its follow-up links match.
                rf = dict(entry.get("reissued_from") or {})
                rf[new_token] = rf.get(token, token)
                entry["reissued_from"] = rf
            paper_tokens_dict[session_id] = entry
        if paper_token_index_dict.get(new_token) != session_id:
            paper_token_index_dict[new_token] = session_id
        return new_token
    except Exception:
        logger.exception("token reissue failed for token=%s", token[:12])
        return None


class _JobRecord:
    """Writes one job's entry in paper_jobs_dict.

    Every entry carries the start time the deletion sweep counts from, the product, and (until the job succeeds) who
    to tell if it fails. An error, or a "done" with nothing in it, is held back: the pipeline publishes it through
    fail(), with the replacement token, so the status page never shows an error that has no way forward."""

    def __init__(self, token: str, product: str, *, notify_email: str = "", free_check: bool = False):
        import time as _time
        self.token, self.product = token, product
        self.notify_email, self.free_check = notify_email, free_check
        self.started_at = _time.time()
        self.entry: dict = {}

    @staticmethod
    def has_result(entry: dict) -> bool:
        return entry.get("status") == "done" and bool((entry.get("result_md") or "").strip())

    def save(self, entry: dict) -> None:
        self.entry = {**entry, "started_at": entry.get("started_at") or self.started_at,
                      "product": entry.get("product") or self.product}
        if self.has_result(self.entry):
            paper_jobs_dict[self.token] = self.entry
        elif self.entry.get("status") not in ("done", "error"):
            paper_jobs_dict[self.token] = {**self.entry, **self._private()}

    def _private(self) -> dict:
        return {**({"notify_email": self.notify_email} if self.notify_email else {}),
                **({"free_check": True} if self.free_check else {})}

    def fail(self, entry: dict | None = None) -> None:
        self.entry = _fail_job(self.token, {**self.entry, **(entry or {}), **self._private(),
                                            "started_at": self.started_at, "product": self.product})


_JOB_RESULT_FIELDS = ("result_md", "result_pdf_b64", "annotated_pdf_b64", "result_files")


def _fail_job(token: str, entry: dict) -> dict:
    """Turn a job entry into its final error entry, with the replacement token, and store it."""
    import time as _time
    entry = {k: v for k, v in entry.items() if k not in _JOB_RESULT_FIELDS}
    entry.update(status="error", error=entry.get("error") or "analysis_failed", finished_at=_time.time(),
                 replacement_token=_reissue_token_on_failure(token))
    if not entry.get("free_check"):
        entry["failure_email"] = "unsent"
    paper_jobs_dict[token] = entry
    return entry


async def _send_failure_email(token: str, entry: dict) -> str:
    """Tell the buyer once that a job failed and give them the link to run it again. Returns what happened.

    The claim is taken before the send, so a retry or the daily sweep cannot send a second email. A send that Resend
    refuses gives the claim back and leaves the entry "unsent" for the sweep to try again. A send with no reply may
    have gone out: it is repeated only while Resend still remembers its idempotency key (24 hours). Never raises."""
    import hashlib as _hashlib
    import time as _time
    import httpx
    from latextools import delivery, lab

    try:
        if entry.get("failure_email") != "unsent":
            return "not_needed"
        session_id, purchase = _purchase_for_token(token)
        purchase = purchase or {}
        to = next((a.strip() for a in (entry.get("notify_email"), purchase.get("email"))
                   if isinstance(a, str) and "@" in a and len(a) <= 254), "")
        product = entry.get("product") or "paper-review"
        replacement = entry.get("replacement_token")
        if not replacement:
            logger.error("failed paid job has no replacement token: token=%s product=%s", token[:12], product)
        if not to:
            logger.error("failed paid job has nobody to email: token=%s product=%s", token[:12], product)
            return "no_address"

        claim, link = "failed-email:" + token, _restart_link(session_id or "", purchase, replacement or "")
        if purchase.get("lab_plan"):
            # The replacement goes back to the plan by itself, so one note a day per person covers any number of them.
            who = _hashlib.sha256(to.lower().encode()).hexdigest()[:16]
            claim = f"failed-email:lab:{purchase.get('plan_id')}:{who}:{int(_time.time() // 86400)}"
            plan = annual_plans_dict.get(purchase.get("plan_id"))
            link = (lab.group_url(plan) if isinstance(plan, dict) else "") or link
        no_reply_at = entry.get("failure_email_no_reply_at")
        if (no_reply_at and _time.time() - no_reply_at > 23 * 3600) \
                or not paper_token_claims_dict.put(claim, "sending", skip_if_exists=True):
            outcome = "already_sent"
            if paper_token_claims_dict.get(claim) != "sent":
                # The run that held the claim died during the send, or got no reply, so nobody knows whether the email left.
                # Sending again could send it twice; leave it to a person.
                outcome = "unknown"
                logger.error("failure email may not have been sent: token=%s product=%s", token[:12], product)
        else:
            result: dict = {}
            try:
                async with httpx.AsyncClient(timeout=10.0) as ec:
                    result = await delivery.send_email(
                        ec, to=to,
                        subject=f"Your {delivery._READY_NAMES.get(product, 'order')} did not finish",
                        html=delivery.html_review_failed(product=product, link=link if replacement else "",
                                                         error=str(entry.get("error") or "")),
                        tags=[{"name": "product", "value": product}],
                        idempotency_key="failed-email:" + token,
                    )
            except Exception:
                logger.exception("failure email raised for token=%s", token[:12])
            if result.get("status") != "ok":
                logger.warning("failure email not sent for token=%s: %s", token[:12], result)
                current = paper_jobs_dict.get(token)
                if result.get("no_reply") and not no_reply_at and isinstance(current, dict):
                    paper_jobs_dict[token] = {**current, "failure_email_no_reply_at": _time.time()}
                paper_token_claims_dict.pop(claim)
                return "failed"
            outcome = "sent"
            paper_token_claims_dict[claim] = "sent"
        current = paper_jobs_dict.get(token)
        if isinstance(current, dict) and current.get("status") == "error":
            paper_jobs_dict[token] = {**{k: v for k, v in current.items() if k != "notify_email"},
                                      "failure_email": outcome}
        return outcome
    except Exception:
        logger.exception("failure email step failed for token=%s", token[:12])
        return "failed"


def _paper_referral_code(email: str) -> str:
    """Deterministic per-email referral code, namespaced separately from
    the lifecycle-unsubscribe token (see _lifecycle_unsubscribe_token in
    web()) and the digest's own referral code — same SUBSCRIBE_SECRET
    reuse pattern, different namespace prefix, so none of these can be
    used to derive each other."""
    import hashlib as _hashlib
    import hmac as _hmac_local
    secret = os.environ.get("SUBSCRIBE_SECRET", "")
    return _hmac_local.new(
        secret.encode(), f"paper-referral:{email}".encode(), _hashlib.sha256
    ).hexdigest()[:10]


def _referral_footer_md(email: str) -> str:
    """Quiet, one-line footer appended to a completed Paper Review report
    (see paper_review_pipeline._run below). Deliberately not a banner or
    a repeated pitch — the report itself is the value; this is one line at
    the very end for a co-author reading a shared copy to notice."""
    code = _paper_referral_code(email)
    link = f"https://purplelink.llc/tools/paper-review/?ref={code}"
    return (
        f"\n\n---\n\n*Reviewed with [Purplelink Paper Review]({link}). "
        f"A colleague who buys through this link gets 20% off their first order.*\n"
    )


def _referral_link(email: str) -> str:
    """The buyer's sitewide referral link; registers the code so a friend's checkout can find it."""
    if not email or not os.environ.get("SUBSCRIBE_SECRET"):
        return ""
    from latextools import referrals as _referrals
    code = _paper_referral_code(email)
    try:
        if referral_dict.get(code) != email:
            referral_dict[code] = email
    except Exception:
        logger.exception("referral code registration failed")
        return ""
    return _referrals.link_for(code)


async def _mint_referral_promo_code(client, email: str) -> str | None:
    """Create a single-use Stripe promotion code against the shared
    'purplelink-referral-2usd' coupon (see backend/setup_referral_coupon.py)
    for one recipient. Returns the code string, or None on failure — a
    failed mint should log and skip that recipient's email, not crash the
    whole crediting flow for both sides."""
    import secrets as _secrets

    # Created in the account checkout runs on, so the code is redeemable there.
    stripe_key = _stripe_account.checkout_secret_key()
    if not stripe_key:
        logger.warning("_mint_referral_promo_code: STRIPE_SECRET_KEY not set")
        return None
    code = "REFER-" + _secrets.token_hex(4).upper()
    try:
        resp = await client.post(
            "https://api.stripe.com/v1/promotion_codes",
            auth=(stripe_key, ""),
            data={
                # This account's Stripe API version (2026-06-24.dahlia)
                # nests the coupon reference under promotion[...] rather
                # than a flat "coupon" field — verified live against a
                # 400 parameter_unknown error before landing this.
                "promotion[type]": "coupon",
                "promotion[coupon]": "purplelink-referral-2usd",
                "code": code,
                "max_redemptions": "1",
                "metadata[recipient_email]": email[:200],
            },
            timeout=15.0,
        )
        resp.raise_for_status()
        return resp.json().get("code", code)
    except Exception:
        logger.exception("_mint_referral_promo_code failed for %s", email[:40])
        return None


async def _credit_referral(referrer_email: str, referee_email: str) -> None:
    """Best-effort: mint a promo code for each side and email it. Called
    from paper_review_register_token after a new purchase's payload names
    a valid, live referral_code and a .edu buyer email — see the call site
    for the eligibility checks. Never raises; a failure here must not
    affect the purchase that's already been charged and registered."""
    import httpx

    from latextools import delivery

    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            referrer_code = await _mint_referral_promo_code(client, referrer_email)
            referee_code = await _mint_referral_promo_code(client, referee_email)

            if referrer_code:
                await delivery.send_email(
                    client, to=referrer_email,
                    subject="You've got a referral credit",
                    html=delivery.html_referral_credit(
                        promo_code=referrer_code,
                        reason="A colleague you referred bought a Paper Review with a .edu email.",
                    ),
                    tags=[{"name": "referral", "value": "referrer"}],
                )
            if referee_code:
                await delivery.send_email(
                    client, to=referee_email,
                    subject="You've got a referral credit",
                    html=delivery.html_referral_credit(
                        promo_code=referee_code,
                        reason="Thanks for using a referral link with your .edu email.",
                    ),
                    tags=[{"name": "referral", "value": "referee"}],
                )
    except Exception:
        logger.exception("_credit_referral failed for %s -> %s", referrer_email[:40], referee_email[:40])


# ---------------------------------------------------------------------------
# Paper Review pipeline (paid tool) — heavy multi-Sonnet orchestration.
#
# Lives in its own Modal function so it gets a fatter resource envelope
# (longer timeout, more memory) than the free-tool ASGI app needs. The web()
# function uses .spawn() to fire-and-forget this function; the pipeline
# itself writes progress + final result into paper_jobs_dict, and the
# polling endpoint just reads from that dict.
# ---------------------------------------------------------------------------

def _upgrade_offers_for(entry: dict, journal_used: bool) -> dict:
    """upgrades.build_offers for a token entry. Never raises: a failure means no offers."""
    try:
        from latextools import upgrades as _upgrades
        sold_as = entry.get("product_key", "")
        purchases = []
        if sold_as in _upgrades.SINGLE_REVIEW_PRODUCTS and entry.get("email"):
            canon = _buddy_canonical_email(entry["email"])
            purchases = ((review_spend_dict.get(canon) or {}).get("purchases") or []) if canon else []
        return _upgrades.build_offers(sold_as, journal_used, purchases, time.time())
    except Exception:
        logger.exception("upgrade offers failed")
        return {}


@app.function(
    image=image,
    timeout=1200,        # 20 min cap — deep tier can take 10+ min (was 900; the 7-call panel now warms a cache first)
    cpu=2.0,
    memory=4096,
    max_containers=4,
    secrets=[anthropic_secret, resend_secret, coherence_flags_secret, scholarly_apis_secret],
)
def paper_review_pipeline(
    token: str,
    pdf_bytes: bytes,
    domain: str,
    *,
    tier: str = "standard",
    journal_key: str = "",
    anonymity_check: bool = False,
    deliver_email: str = "",
    source_note: str = "",
    upgrade_offers: dict | None = None,
    followups: list | None = None,
) -> None:
    """Run the full Paper Review pipeline (any tier) and persist to dict.

    `upgrade_offers` comes from upgrades.build_offers in the submit handler: the $2 journal check after a review
    that ran without a journal, and the annual plan comparison for a repeat buyer. Shown under a finished report
    on the status page and in the ready email; never on an error.

    `followups` is set only for Lab plan batches: [{kind, name, url}] links to the Revision Review and Response
    Review that come with the review, shown in the ready email and on the status page.

    `source_note` is a line the web layer sets when the review ran on a PDF it
    converted from a Word file; it is placed at the top of the report."""
    import asyncio as _asyncio
    import base64
    import httpx

    from latextools import papercheck, journals, delivery

    journal_pack = journals.JOURNAL_SPECS.get(journal_key) if journal_key else None
    product_key = "paper-review-deep" if tier == "deep" else ("paper-review-journal" if journal_key else "paper-review-standard")

    job = _JobRecord(token, "paper-review", notify_email=deliver_email)

    def _persist(progress) -> None:
        if progress.status in ("done", "error"):
            return   # the final entry is written below, once it is complete
        d = progress.to_dict()
        d["result_md"] = None
        d["result_pdf_b64"] = None
        d["annotated_pdf_b64"] = None
        job.save(d)

    async def _run():
        with papercheck.UsageTracker(max_cost_usd=_order_cost_ceiling(product_key)) as usage:
            try:
                final = await papercheck.run_review_pipeline(
                    pdf_bytes, domain=domain, on_progress=_persist,
                    tier=tier,
                    journal_pack=journal_pack,
                    anonymity_check=anonymity_check,
                )
                # Only a finished review with text in it is a result. A failed one can still carry the panel transcript.
                job_status = "done" if job.has_result(final) else "error"
                if job_status == "error":
                    # Extraction failures, an incomplete panel and an empty synthesis all return normally.
                    # The token is spent, so they get the same replacement and email as a crash.
                    ledger_key = _write_usage_ledger(token, product_key, "error", usage)
                    job.fail({**final, **({"ledger_key": ledger_key} if ledger_key else {})})
                    await _send_failure_email(token, job.entry)
                    return
                if source_note:
                    final["result_md"] = _prepend_source_note(final["result_md"], source_note)
                from latextools import coherence as _coh
                if _coh.in_review_enabled():
                    # Behind a flag until Ben approves it for buyers; inside the same usage tracker, so it
                    # counts against this order's cost ceiling.
                    _findings_md, _bible_md = await _coherence_markdown_for_review(pdf_bytes)
                    final["result_md"] = _insert_coherence_section(final["result_md"], _findings_md)
                    if _bible_md:
                        # The Paper Bible is reference material: last, after the panel transcript.
                        final["result_md"] = final["result_md"].rstrip() + "\n\n" + _bible_md
                if deliver_email:
                    # Register this buyer's referral code and append the
                    # quiet footer now that they actually have a report to
                    # share — see referral_dict's docstring above.
                    try:
                        referral_dict[_paper_referral_code(deliver_email)] = deliver_email
                        final["result_md"] += _referral_footer_md(deliver_email)
                    except Exception:
                        logger.exception("referral footer/registration failed for token=%s", token[:12])
                # Written before the job entry so the entry can carry the ledger key: /paper-review/status uses it
                # to stamp the first view on the ledger record.
                ledger_key = _write_usage_ledger(token, product_key, job_status, usage)
                job.save({
                    **final,
                    **({"upgrade_offers": upgrade_offers} if upgrade_offers else {}),
                    **({"followups": followups} if followups else {}),
                    **({"ledger_key": ledger_key} if ledger_key else {}),
                })
                if deliver_email:
                    try:
                        # The email carries the report itself. Only the report:
                        # build_report_attachment is given the review Markdown
                        # (and its PDF rendering), never pdf_bytes or
                        # annotated_pdf_b64, both of which hold the manuscript.
                        report_pdf_b64 = final.get("result_pdf_b64")
                        if not report_pdf_b64:
                            try:
                                from latextools import report_pdf as _report_pdf
                                _rendered = _report_pdf.render_report_pdf(final["result_md"])
                                if _rendered:
                                    report_pdf_b64 = base64.b64encode(_rendered).decode("ascii")
                            except Exception:
                                logger.exception("report PDF render failed for token=%s", token[:12])
                        _attachments, _attachment_kind = delivery.build_report_attachment(
                            result_md=final["result_md"], result_pdf_b64=report_pdf_b64,
                        )
                        # Up to 20 MB of Base64 will not upload inside the
                        # 10 s budget that suits a body-only email.
                        async with httpx.AsyncClient(timeout=60.0 if _attachments else 10.0) as ec:
                            _email_result = await delivery.send_email(
                                ec,
                                to=deliver_email,
                                subject="Your Paper Review is ready",
                                html=delivery.html_review_ready(
                                    status_url=f"https://purplelink.llc/tools/paper-review/status/?token={token}",
                                    manuscript_title=(final.get("structure_summary") or {}).get("title", ""),
                                    # A pack token's refund is its share of the pack.
                                    amount_cents=(PAID_PRODUCTS.get(product_key, {}).get("amount", 1400)
                                                  // max(1, PAID_PRODUCTS.get(product_key, {}).get("qty", 1))),
                                    attachment=_attachment_kind,
                                    offers=upgrade_offers or None,
                                    followups=followups or None,
                                ),
                                attachments=_attachments or None,
                                tags=[{"name": "product", "value": "paper-review"}],
                            )
                        if _email_result.get("status") != "ok":
                            logger.warning(
                                "paper_review_pipeline delivery email not sent for token=%s: %s",
                                token[:12], _email_result,
                            )
                    except Exception:
                        logger.exception("paper_review_pipeline delivery email failed for token=%s", token[:12])
            except Exception:
                logger.exception("paper_review_pipeline failed for token=%s", token[:12])
                ledger_key = _write_usage_ledger(token, product_key, "error", usage)
                job.fail({"error": "pipeline_failed", **({"ledger_key": ledger_key} if ledger_key else {})})
                await _send_failure_email(token, job.entry)

    _asyncio.run(_run())


# Ceiling for one coherence check (internal runs and the in-review add-on). A full check measured about
# $0.5 to $1 per paper; this stops a runaway, not a normal run.
COHERENCE_COST_CEILING_USD = 3.0


async def _coherence_markdown_for_review(pdf_bytes: bytes) -> tuple[str, str]:
    """(findings section, Paper Bible section) for a paid review when COHERENCE_IN_REVIEW=1. Never raises: a
    failure returns ("", "") so the paid review is delivered without them."""
    try:
        from latextools import coherence as _coh
        ms = _coh.load_manuscript(pdf_bytes, "manuscript.pdf")
        report = await _coh.run_coherence_check(ms)
        return _coh.render_markdown(report, include_bible=False), _coh.render_bible_markdown(report)
    except Exception as e:
        logger.warning("coherence section skipped: %s", type(e).__name__)
        return "", ""


def _insert_coherence_section(report_md: str, section: str) -> str:
    """Place the coherence section right after "Data-to-Claim Contradictions" (its closest neighbour), else
    before the panel transcript, else at the end."""
    if not section:
        return report_md
    section = section.strip() + "\n\n"
    m = re.search(r"^## Data-to-Claim Contradictions\s*$", report_md, re.M)
    nxt = re.search(r"^## ", report_md[m.end():], re.M) if m else None
    if nxt:
        at = m.end() + nxt.start()
        return report_md[:at] + section + report_md[at:]
    m = re.search(r"^## Panel Transcript\s*$", report_md, re.M)
    if m:
        return report_md[:m.start()] + section + report_md[m.start():]
    return report_md.rstrip() + "\n\n" + section


@app.function(
    image=image,
    timeout=600,
    cpu=1.0,
    memory=2048,
    max_containers=2,
    secrets=[anthropic_secret],
)
def coherence_check_job(data: bytes, filename: str, use_model: bool = True) -> dict:
    """Run the coherence check on one manuscript and return {report, markdown, usage}. Called only by the
    flag-gated internal endpoint. Holds the manuscript in memory; nothing is written to a Dict."""
    import asyncio as _asyncio
    from latextools import coherence as _coh, papercheck

    async def _go() -> dict:
        ms = _coh.load_manuscript(data, filename)
        with papercheck.UsageTracker(max_cost_usd=COHERENCE_COST_CEILING_USD) as usage:
            report = await _coh.run_coherence_check(ms, use_model=use_model)
        return {"report": report, "markdown": _coh.render_markdown(report), "usage": usage.to_dict()}

    return _asyncio.run(_go())


@app.function(
    image=image,
    # Response drafting runs drafting calls, then the three-persona panel and a synthesis: allow 20 minutes.
    timeout=1200,
    cpu=1.0,
    memory=3072,
    max_containers=4,
    secrets=[anthropic_secret, resend_secret],
)
def adjacent_tool_pipeline(
    token: str,
    product: str,
    pdf_bytes: bytes = b"",
    *,
    journal_name: str = "",
    custom_note: str = "",
    original_review_md: str = "",
    reviewer_comments: str = "",
    author_response: str = "",
    author_notes: str = "",
    revised_pdf_bytes: bytes = b"",
    abstract_only: str = "",
    title_only: str = "",
    resume_filename: str = "",
    deliver_email: str = "",
    free_check: bool = False,
    journal_key: str = "",
    prose_mode: str = "track",
    prose_max_words: int = 12000,
) -> None:
    """Single dispatcher for cover-letter, anonymity-check, citation-gap,
    revision-review, response-review, resume-review and prose-review jobs. The product field
    decides which pipeline runs; all of them write progress + result into
    paper_jobs_dict keyed by token. `free_check` marks a free Citation Gap
    check from the site chat: it gets a lower cost ceiling than a paid order
    (nothing was paid, so the price-based ceiling would be none at all) and
    one line about Paper Review under the result."""
    import asyncio as _asyncio
    import base64 as _base64
    import time as _time
    import httpx

    from latextools import papercheck, paperreview_extras, response_review, response_draft, resume_review, delivery

    job = _JobRecord(token, product, notify_email=deliver_email, free_check=free_check)
    _persist = job.save

    async def _run():
      from latextools import buddy as _buddy
      ceiling = _buddy.FREE_COST_CEILING_USD if free_check else _order_cost_ceiling(product)
      with papercheck.UsageTracker(max_cost_usd=ceiling) as usage:
        try:
            if product == "cover-letter":
                # Cover letter uses pasted abstract + journal only — privacy-
                # preserving design (no full PDF retained).
                struct = papercheck.PaperStructure(
                    title=title_only or "",
                    abstract=abstract_only or "",
                )
                job.save({
                    "status": "running", "progress_pct": 30,
                    "stage": "drafting", "product": product,
                    "started_at": _time.time(),
                })
                async with httpx.AsyncClient(
                    timeout=httpx.Timeout(connect=10.0, read=180.0, write=10.0, pool=10.0),
                ) as client:
                    res = await paperreview_extras.run_cover_letter(
                        client, struct, journal_name or "the target journal",
                        custom_note=custom_note,
                    )
                job.save({
                    "status": "done" if res.get("status") == "ok" else "error",
                    "progress_pct": 100,
                    "stage": "done",
                    "product": product,
                    "result_md": res.get("text", ""),
                    "finished_at": _time.time(),
                })

            elif product in ("anonymity-check", "citation-gap"):
                job.save({
                    "status": "running", "progress_pct": 15,
                    "stage": "extracting", "product": product,
                    "started_at": _time.time(),
                })
                struct = papercheck.extract_paper(pdf_bytes)
                job.save({
                    **job.entry,
                    "progress_pct": 50, "stage": "analysing",
                })
                async with httpx.AsyncClient(
                    timeout=httpx.Timeout(connect=10.0, read=300.0, write=10.0, pool=10.0),
                ) as client:
                    if product == "anonymity-check":
                        res = await paperreview_extras.run_anonymity_check(
                            client, struct,
                        )
                        md = _format_anonymity_md(res)
                    else:
                        res = await paperreview_extras.run_citation_gap(client, struct)
                        md = _format_citation_gap_md(res)
                        if free_check and res.get("status") == "ok":
                            md += ("\n\n---\n\nThis was a free check. [Paper Review]"
                                   "(https://purplelink.llc/tools/paper-review/?utm_source=buddy&utm_medium=free-check"
                                   "&utm_content=citation-gap-result) reads the whole manuscript the way a journal "
                                   "reviewer would, from $9.\n")
                job.save({
                    "status": "done" if res.get("status") == "ok" else "error",
                    "progress_pct": 100,
                    "stage": "done",
                    "product": product,
                    "result_md": md,
                    "error": "" if res.get("status") == "ok" else "analysis_failed",
                    "raw": res,
                    "finished_at": _time.time(),
                })

            elif product == "journal-check":
                # Rule-based only (journals.check_compliance), so no model call and no cost to speak of.
                from latextools import journals as _journals, upgrades as _upgrades
                job.save({
                    "status": "running", "progress_pct": 30,
                    "stage": "extracting", "product": product,
                    "started_at": _time.time(),
                })
                struct = papercheck.extract_paper(pdf_bytes)
                res = _journals.check_compliance(struct, journal_key)
                ok = bool(res) and not res.get("error")
                job.save({
                    "status": "done" if ok else "error",
                    "progress_pct": 100,
                    "stage": "done",
                    "product": product,
                    "result_md": _upgrades.compliance_markdown(res) if ok else "",
                    "error": "" if ok else "analysis_failed",
                    "finished_at": _time.time(),
                })

            elif product == "revision-review":
                job.save({
                    "status": "running", "progress_pct": 15,
                    "stage": "extracting", "product": product,
                    "started_at": _time.time(),
                })
                struct = papercheck.extract_paper(pdf_bytes)
                job.save({
                    **job.entry,
                    "progress_pct": 50, "stage": "comparing",
                })
                async with httpx.AsyncClient(
                    timeout=httpx.Timeout(connect=10.0, read=300.0, write=10.0, pool=10.0),
                ) as client:
                    res = await paperreview_extras.run_revision_review(
                        client, struct, original_review_md or "",
                    )
                # run_revision_review distinguishes "mismatch" (pasted review
                # has no Rectification Checklist, or doesn't match this
                # manuscript) from a hard "error". Both collapse to job
                # status "error" here, but mismatch carries a specific,
                # already customer-safe message — prefix it so the frontend
                # (status.js friendlyError) can surface it verbatim instead
                # of falling back to a generic message.
                res_error = res.get("error", "")
                if res.get("status") == "mismatch" and res_error:
                    res_error = "revision_mismatch:" + res_error
                job.save({
                    "status": "done" if res.get("status") == "ok" else "error",
                    "progress_pct": 100,
                    "stage": "done",
                    "product": product,
                    "result_md": res.get("markdown", ""),
                    "error": res_error,
                    "finished_at": _time.time(),
                })

            elif product == "response-review":
                def _emit(progress) -> None:
                    job.save({
                        "status": progress.status,
                        "progress_pct": progress.progress_pct,
                        "stage": progress.stage,
                        "product": product,
                        "started_at": progress.started_at,
                        "result_md": progress.result_md if progress.status == "done" else None,
                    })
                final = await response_review.run_response_review(
                    pdf_bytes, reviewer_comments or "", author_response or "",
                    on_progress=_emit,
                )
                job.save({
                    **final, "product": product,
                })

            elif product == "response-draft":
                def _emit_draft(progress) -> None:
                    job.save({
                        "status": progress.status,
                        "progress_pct": progress.progress_pct,
                        "stage": progress.stage,
                        "product": product,
                        "started_at": progress.started_at,
                        "result_md": progress.result_md if progress.status == "done" else None,
                    })
                final = await response_draft.run_response_draft(
                    pdf_bytes, reviewer_comments or "", author_notes or "",
                    revised_pdf_bytes=revised_pdf_bytes or None,
                    on_progress=_emit_draft,
                )
                job.save({
                    **final, "product": product,
                })

            elif product == "resume-review":
                def _emit_resume(progress) -> None:
                    job.save({
                        "status": progress.status,
                        "progress_pct": progress.progress_pct,
                        "stage": progress.stage,
                        "product": product,
                        "started_at": progress.started_at,
                        "result_md": progress.result_md if progress.status == "done" else None,
                    })
                # pdf_bytes here holds whatever file the customer uploaded —
                # PDF or DOCX, both accepted (see core.validate_resume_upload)
                # — the shared param name is just inherited from the other
                # branches above, not a PDF-only assumption for this one.
                final = await resume_review.run_resume_review(
                    pdf_bytes, resume_filename or "resume.pdf",
                    on_progress=_emit_resume,
                )
                job.save({
                    **final, "product": product,
                })

            elif product in ("prose-review", "prose-review-long"):
                from latextools import prose_review as _prose

                _started = _time.time()

                def _emit_prose(done: int, total: int) -> None:
                    job.save({
                        "status": "running", "stage": "editing", "product": product, "started_at": _started,
                        "progress_pct": 10 + int(80 * done / max(1, total)),
                    })

                job.save({"status": "running", "stage": "reading", "progress_pct": 5,
                                          "product": product, "started_at": _started})
                res = await _prose.run(pdf_bytes, resume_filename or "manuscript.docx", mode=prose_mode,
                                       max_words=prose_max_words, on_progress=_emit_prose)
                if res.status == "done":
                    job.save({
                        "status": "done", "progress_pct": 100, "stage": "done", "product": product,
                        "result_md": res.report_md,
                        "result_files": [{"name": n, "b64": _base64.b64encode(b).decode("ascii")}
                                         for n, b in res.files.items()],
                        "prose_scores": {"before": res.before, "after": res.after},
                        "prose_stats": res.stats,
                        "started_at": _started, "finished_at": _time.time(),
                    })
                else:
                    job.save({"status": "error", "error": f"prose_{res.error}", "product": product,
                                              "finished_at": _time.time()})
            else:
                job.save({"status": "error", "error": f"unknown_product:{product}"})

            if not job.has_result(job.entry):
                # Every branch above can fail with a normal return. The token is spent, so it gets the same
                # replacement and email as a crash.
                job.fail()

            _write_usage_ledger(token, product, job.entry["status"], usage)

            if job.entry["status"] == "error":
                await _send_failure_email(token, job.entry)
            elif deliver_email:
                try:
                    async with httpx.AsyncClient(timeout=10.0) as ec:
                        _email_result = await delivery.send_email(
                            ec, to=deliver_email,
                            subject=f"Your {delivery._READY_NAMES.get(product, 'result')} is ready",
                            html=delivery.html_review_ready(
                                status_url=f"https://purplelink.llc/tools/paper-review/status/?token={token}&product={product}",
                                amount_cents=PAID_PRODUCTS.get(product, {}).get("amount", 1400),
                                product=product,
                            ),
                            tags=[{"name": "product", "value": product}],
                        )
                    if _email_result.get("status") != "ok":
                        logger.warning(
                            "adjacent_tool_pipeline delivery email not sent for token=%s product=%s: %s",
                            token[:12], product, _email_result,
                        )
                except Exception:
                    logger.exception("adjacent_tool_pipeline delivery email failed for token=%s product=%s", token[:12], product)
        except Exception:
            logger.exception("adjacent_tool_pipeline failed for token=%s product=%s", token[:12], product)
            job.fail({"error": "pipeline_failed"})
            _write_usage_ledger(token, product, "error", usage)
            await _send_failure_email(token, job.entry)

    _asyncio.run(_run())


# Headings for the anonymity report. str.title() on the raw category keys
# produced "Irb Number" and "Email Or Url" in delivered reports.
_ANONYMITY_CATEGORY_LABELS = {
    "author_name": "Author names",
    "institution": "Institutions",
    "funding": "Funding and grants",
    "irb_number": "IRB and ethics protocol numbers",
    "email_or_url": "Emails and URLs",
    "self_citation_pattern": "Self-citation patterns",
    "named_artifact": "Named software, datasets and systems",
    "other": "Other",
}


def _format_anonymity_md(res: dict) -> str:
    """Render the anonymity-check JSON result as a user-facing Markdown
    report. Lives here rather than in paperreview_extras so the module
    stays a pure async helper."""
    leaks = res.get("leaks", []) or []
    if not leaks:
        return (
            "# Anonymity Check\n\n"
            "**Result: no concrete leaks detected.**\n\n"
            "We scanned the manuscript body and abstract for author "
            "names, institution names, funding/grant numbers, IRB or "
            "ethics-board protocol numbers, named software or datasets, "
            "and author-owned URLs. No identifying information was "
            "flagged.\n\n"
            "This does not guarantee a fully blinded submission — please "
            "still review your acknowledgements, figures, and supplementary "
            "materials manually.\n"
        )
    parts = [
        "# Anonymity Check\n",
        f"**Result: {len(leaks)} potential leak"
        f"{'s' if len(leaks) != 1 else ''} detected.**\n",
        "Each item below should be removed or generalised before "
        "double-blind submission.\n",
    ]
    by_cat: dict[str, list] = {}
    for l in leaks:
        cat = l.get("category", "other")
        by_cat.setdefault(cat, []).append(l)
    for cat, items in by_cat.items():
        label = _ANONYMITY_CATEGORY_LABELS.get(cat) or cat.replace("_", " ").capitalize()
        parts.append(f"\n## {label}\n")
        for l in items:
            severity = (l.get("severity") or "minor").upper()
            quote = (l.get("quote") or "").replace("\n", " ").strip()[:300]
            where = l.get("where", "")
            fix = l.get("fix", "")
            parts.append(
                f"- **[{severity}]** {where}: \"{quote}\"\n"
                f"  - Fix: {fix}\n"
            )
    return "".join(parts)


def _format_citation_gap_md(res: dict) -> str:
    """Render the citation-gap JSON as user-facing Markdown."""
    gaps = res.get("gaps", []) or []
    truncation_note = ""
    if res.get("references_truncated"):
        truncation_note = (
            f"\n**Note:** only the first {res.get('n_references_reviewed', 0)} of "
            f"{res.get('n_references_total', 0)} references in the manuscript's "
            "bibliography were reviewed. Gaps flagged below may already be "
            "cited in the remainder of the reference list — verify before "
            "acting.\n"
        )
    if not gaps:
        if res.get("no_references_extracted"):
            return (
                "# Citation Gap Analysis\n\n"
                "**Result: no reference list was found in this manuscript.**\n\n"
                "We could not extract any references to check the manuscript "
                "against — this usually means the bibliography uses a "
                "non-standard heading, is formatted in a way our extractor "
                "doesn't recognise, or is a scanned/image-only section. This "
                "is NOT a confirmation that the manuscript is well cited; it "
                "means the check had nothing to verify. Please confirm your "
                "manuscript includes a machine-readable reference list and "
                "re-run this check.\n"
                + truncation_note
            )
        return (
            "# Citation Gap Analysis\n\n"
            "**Result: no obvious citation gaps detected.**\n\n"
            "The manuscript's reference list appears to cover the canonical "
            "prior work for its scope. Verify against your own field "
            "knowledge before submission — this check is a sanity net, "
            "not an exhaustive literature search.\n"
            + truncation_note
        )
    parts = [
        "# Citation Gap Analysis\n",
        f"**Result: {len(gaps)} potential gap"
        f"{'s' if len(gaps) != 1 else ''} flagged.**\n",
        "Each entry below is a citation a domain reviewer might expect to "
        "see. Verify each suggestion against your own knowledge before "
        "adding — AI recall can be wrong.\n",
        truncation_note,
    ]
    _VERIFY_LABELS = {
        "confirmed_exists": "Confirmed to exist (CrossRef match)",
        "weak_match": "CrossRef found a similar but not confident match",
        "not_found": "Not found on CrossRef — verify manually before citing",
        "crossref_unavailable": "CrossRef lookup failed — unverified",
        "network_error": "CrossRef lookup failed — unverified",
        "not_searched": "No searchable title — AI recall only, unverified",
    }
    for g in gaps:
        gap_type = g.get("gap_type", "qualitative_gap").replace("_", " ").title()
        topic = g.get("topic", "(no topic)")
        desc = g.get("expected_work_description", "")
        authors = g.get("candidate_authors") or []
        title_hint = g.get("candidate_title_hint", "")
        why = g.get("why_it_matters", "")
        where = g.get("where_in_paper", "")
        author_line = ", ".join(authors) if authors else "(unknown)"
        verification = g.get("verification") or {}
        v_status = verification.get("status", "not_searched")
        v_label = _VERIFY_LABELS.get(v_status, v_status)
        if v_status in ("confirmed_exists", "weak_match") and verification.get("found_doi"):
            v_label += f" — DOI: {verification['found_doi']}"
        parts.append(
            f"\n### {topic}\n"
            f"- **Type:** {gap_type}\n"
            f"- **Suggested authors:** {author_line}\n"
            f"- **Title hint:** {title_hint or '(unknown)'}\n"
            f"- **Verification:** {v_label}\n"
            f"- **What should be cited:** {desc}\n"
            f"- **Why a reviewer would notice:** {why}\n"
            f"- **Section to add it:** {where}\n"
        )
    return "".join(parts)


def _looks_like_abstract(text: str) -> bool:
    """Cheap sanity check that `text` resembles real abstract prose rather
    than gibberish/placeholder input (e.g. "asdf asdf asdf", "test test").
    Not a quality bar — just enough to stop obvious junk from burning a
    paid LLM call. Deliberately permissive: short but real sentences must
    still pass."""
    words = text.split()
    if len(words) < 8:
        return False
    unique_words = {w.strip(".,;:!?()\"'").lower() for w in words}
    unique_words.discard("")
    # Gibberish/placeholder text tends to repeat the same token(s) rather
    # than using varied vocabulary.
    if len(unique_words) < max(4, len(words) // 4):
        return False
    # Real abstracts contain ordinary prose words with vowels; keyboard-mash
    # strings mostly don't.
    alpha_words = [w for w in unique_words if w.isalpha()]
    if not alpha_words:
        return False
    vowelly = [w for w in alpha_words if any(c in "aeiou" for c in w)]
    if len(vowelly) / len(alpha_words) < 0.5:
        return False
    return True


@app.function(
    image=opendataloader_image,
    timeout=120,
    cpu=2.0,
    memory=3072,
    max_containers=4,
)
def pdf_structure_run(pdf_bytes: bytes) -> dict:
    """Run OpenDataLoader (default local mode) on a PDF and return
    {markdown, json, summary}. Ephemeral: writes into a temp dir deleted on
    return. No OCR / hybrid / model. Nothing is retained."""
    import subprocess
    import tempfile
    from pathlib import Path

    import opendataloader_pdf
    from latextools import pdf_structure

    with tempfile.TemporaryDirectory(dir="/tmp") as d:
        workdir = Path(d)
        in_pdf = workdir / "input.pdf"
        out_dir = workdir / "out"
        out_dir.mkdir()
        in_pdf.write_bytes(pdf_bytes)

        kwargs = pdf_structure.safe_convert_kwargs(str(in_pdf), str(out_dir))
        try:
            opendataloader_pdf.convert(**kwargs)
        except subprocess.TimeoutExpired:
            return {"error": "timeout"}
        except subprocess.CalledProcessError as e:
            return {"error": "parse", "detail": (getattr(e, "stderr", "") or "")[:500]}
        except FileNotFoundError:
            return {"error": "parse", "detail": "java runtime not found"}
        except Exception as e:  # noqa: BLE001 — surface as a generic parse failure
            return {"error": "parse", "detail": f"{type(e).__name__}: {str(e)[:200]}"}

        def _list(_):
            return [str(p.relative_to(out_dir)) for p in out_dir.rglob("*") if p.is_file()]

        def _read_rel(rel):
            return (out_dir / rel).read_text(encoding="utf-8", errors="replace")

        result = pdf_structure.parse_output_dir(out_dir, _read_rel, _list)
        if not result["markdown"] and not result["json"]:
            return {"error": "empty"}
        return result


@app.function(
    image=image,
    timeout=150,
    cpu=1.0,
    memory=2048,
    max_containers=6,
    # Web function needs: shared webhook secret (verify webhook calls),
    # Stripe key (invoice generation endpoint), Resend key (volume-pack
    # token email + invoice email), subscribe secret (HMAC-verifies
    # lifecycle unsubscribe links — reuses the digest's SUBSCRIBE_SECRET,
    # namespaced, rather than minting a new one). The paid tools' Anthropic
    # key is NOT mounted here; only the heavy pipelines need it. buddy_secret
    # carries the site chat's own, separately limited key.
    secrets=[paper_review_shared_secret, stripe_secret, stripe_secret_new, resend_secret, subscribe_secret, buddy_secret,
             scholarly_apis_secret],
)
@modal.concurrent(max_inputs=4)
@modal.asgi_app()
def web():
    import io
    import tempfile
    from pathlib import Path

    from fastapi import FastAPI, File, Form, Request, UploadFile
    from fastapi.concurrency import run_in_threadpool
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.responses import JSONResponse, Response

    from latextools import runner

    api = FastAPI()
    api.add_middleware(
        CORSMiddleware,
        allow_origins=ALLOWED_ORIGINS,
        allow_methods=["POST", "OPTIONS"],
        allow_headers=["*"],
    )

    def _client_ip(request: Request) -> str:
        fwd = request.headers.get("x-forwarded-for", "")
        peer = request.client.host if request.client else None
        return core.client_ip_from_forwarded(fwd, peer)

    def _enforce_rate_limit(request: Request, bucket: str) -> bool:
        day = datetime.datetime.utcnow().strftime("%Y-%m-%d")
        key = core.rate_limit_key(_client_ip(request), day, bucket=bucket)
        allowed, _ = core.check_and_increment(rate_dict, key)
        return allowed

    # The rate counters live in a modal.Dict, whose plain calls block the event loop for a network round trip (a get
    # and a set per counter). Every handler that limits is async, so a slow Dict call stalled every other request in
    # the container. _rate_check runs the same sync check in a worker thread. The lock keeps the checks one at a
    # time, as the blocking calls did: a check is a read then a write, and two at once could both pass a limit.
    # Async handlers use only these forms; tests/test_dict_offloop.py fails if one calls a sync form.
    _rate_lock = asyncio.Lock()
    _count_lock = asyncio.Lock()

    async def _rate_check(fn, *args):
        async with _rate_lock:
            return await asyncio.to_thread(fn, *args)

    async def _enforce_rate_limit_async(request: Request, bucket: str) -> bool:
        return await _rate_check(_enforce_rate_limit, request, bucket)

    def _too_large(request: Request, max_bytes: int) -> bool:
        """True when the declared Content-Length already exceeds the cap.

        Rejects oversized uploads before they are read into memory. This is
        an early-out only: a client can omit or understate Content-Length
        (e.g. chunked transfer-encoding), so `_read_capped` below is the
        actual enforcement point.
        """
        raw = request.headers.get("content-length")
        if not raw:
            return False
        try:
            return int(raw) > max_bytes
        except ValueError:
            return False

    class _UploadTooLarge(Exception):
        pass

    async def _read_capped(upload: UploadFile, max_bytes: int) -> bytes:
        """Read an UploadFile without buffering more than max_bytes+1.

        `_too_large` only inspects Content-Length, which a client can omit
        (chunked transfer-encoding) or understate. This reads in bounded
        chunks and aborts as soon as the cap is exceeded, so an oversized
        body is never fully buffered in memory before validation runs.
        """
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = await upload.read(1024 * 1024)
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
            if total > max_bytes:
                raise _UploadTooLarge()
        return b"".join(chunks)

    _JSON_BODY_MAX = 16 * 1024
    _MULTIPART_SLACK = 64 * 1024   # form fields and part headers around the file bytes

    async def _read_json_capped(request: Request, max_bytes: int = _JSON_BODY_MAX) -> dict:
        """The JSON object in a request body, read in bounded chunks. Raises ValueError when the body is over max_bytes,
        is not valid JSON, or is not an object, so the caller's existing invalid_json answer covers all three."""
        import json as _json
        if _too_large(request, max_bytes):
            raise ValueError("body too large")
        chunks: list[bytes] = []
        total = 0
        async for chunk in request.stream():
            total += len(chunk)
            if total > max_bytes:
                raise ValueError("body too large")
            chunks.append(chunk)
        data = _json.loads(b"".join(chunks))
        if not isinstance(data, dict):
            raise ValueError("not an object")
        return data

    async def _read_upload(upload: UploadFile) -> tuple[str | None, bytes | None]:
        """Return (tex_source, zip_bytes); exactly one is non-None."""
        try:
            data = await _read_capped(upload, core.MAX_ZIP_UPLOAD_BYTES)
        except _UploadTooLarge:
            raise core.ValidationError(f"File is too large (max {core.MAX_ZIP_UPLOAD_BYTES // (1024 * 1024)} MB).")
        fname = upload.filename or ""
        if fname.lower().endswith(".zip"):
            core.validate_zip_upload(fname, len(data))
            return None, data
        core.validate_upload(fname, len(data))
        return core.decode_tex_upload(data), None

    def _pdf_response(pdf: bytes, filename: str, notes: list[str] | None = None) -> Response:
        headers = {
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
        }
        if notes:
            headers["X-Compile-Notes"] = core.compile_notes_header(notes)
            headers["Access-Control-Expose-Headers"] = "X-Compile-Notes"
        return Response(content=pdf, media_type="application/pdf", headers=headers)

    def _log_reason(text: str) -> str:
        """A validation or compile message with any quoted user text (file names) replaced, keeping file extensions."""
        text = re.sub(r"'([^']*)'", lambda m: m.group(0) if re.fullmatch(r"\.[A-Za-z0-9]{1,8}", m.group(1)) else "'<name>'", str(text))
        return re.sub(r"`[^']*'", "`<name>'", text)[:120]

    def _invalid(e) -> Response:
        """400 for an upload that failed validation. Logs which check fired (never the file) so failed tool runs can be
        explained; the free tools record only ok/error in analytics (2026-10-22)."""
        logger.warning("tool 400 in %s: %s", sys._getframe(1).f_code.co_name, _log_reason(e))
        return JSONResponse({"error": "invalid", "detail": str(e)}, status_code=400)

    def _result_or_error(res) -> Response:
        if res.timed_out:
            logger.warning("tool 422 in %s: timeout", sys._getframe(1).f_code.co_name)
            return JSONResponse({"error": "timeout"}, status_code=422)
        if not res.ok:
            first = (res.errors or [{}])[0]
            logger.warning("tool 422 in %s: compile failed, %d errors, first: %s", sys._getframe(1).f_code.co_name,
                           len(res.errors or []), _log_reason(first.get("message", "") if isinstance(first, dict) else first))
            # Each error gains "hint" and "learn_more" where compile_explain knows the error (2026-12-09); the
            # message field is unchanged, so older pages that read only message keep working.
            from latextools import compile_explain
            route = sys._getframe(1).f_code.co_name
            tool = "latex-diff" if route.startswith("diff") else "latex-to-pdf"
            utm = f"?utm_source=tool-{tool}&utm_medium=tool&utm_campaign=compile-error"
            return JSONResponse(
                {"error": "compile", "errors": compile_explain.with_hints(res.errors, utm),
                 "log": res.log[:50_000]},
                status_code=422,
            )
        return None

    @api.post("/compile")
    async def compile_endpoint(
        request: Request,
        file: UploadFile = File(...),
        engine: str = Form("pdflatex"),
    ):
        if not await _enforce_rate_limit_async(request, "compile"):
            return JSONResponse({"error": "rate_limited"}, status_code=429)
        if _too_large(request, core.MAX_ZIP_UPLOAD_BYTES + _MULTIPART_SLACK):
            return JSONResponse({"error": "invalid", "detail": "File is too large."}, status_code=400)
        try:
            tex, zip_bytes = await _read_upload(file)
        except core.ValidationError as e:
            return _invalid(e)

        def _do():
            with tempfile.TemporaryDirectory(dir="/tmp") as d:
                workdir = Path(d)
                if zip_bytes is not None:
                    core.extract_project_zip(zip_bytes, workdir)
                    return runner.run_compile(workdir, None, engine, timeout=120)
                return runner.run_compile(workdir, tex, engine, timeout=60, figure_placeholders=True)

        try:
            res = await run_in_threadpool(_do)
        except core.ValidationError as e:
            return _invalid(e)
        return _result_or_error(res) or _pdf_response(res.pdf_bytes, "compiled.pdf", res.notes)

    @api.post("/diff")
    async def diff_endpoint(
        request: Request,
        old: UploadFile = File(...),
        new: UploadFile = File(...),
        engine: str = Form("pdflatex"),
        legend: str = Form("false"),
    ):
        if not await _enforce_rate_limit_async(request, "diff"):
            return JSONResponse({"error": "rate_limited"}, status_code=429)
        if _too_large(request, 2 * core.MAX_ZIP_UPLOAD_BYTES + _MULTIPART_SLACK):
            return JSONResponse({"error": "invalid", "detail": "File is too large."}, status_code=400)
        try:
            old_tex, old_zip = await _read_upload(old)
            new_tex, new_zip = await _read_upload(new)
        except core.ValidationError as e:
            return _invalid(e)

        def _do():
            with tempfile.TemporaryDirectory(dir="/tmp") as d:
                workdir = Path(d)

                # Set up assets and new.tex.  If new is a project ZIP, extract
                # it so its figures/styles are available for compilation; copy
                # its main.tex to new.tex.
                if new_zip is not None:
                    core.extract_project_zip(new_zip, workdir)
                    new_main = (workdir / "main.tex").read_text(encoding="utf-8")
                    (workdir / "new.tex").write_text(new_main, encoding="utf-8")
                    effective_new = None   # already written
                else:
                    effective_new = new_tex

                # Set up old.tex.  If old is a project ZIP, extract to a
                # temporary subdir and pull out just main.tex.
                if old_zip is not None:
                    old_dir = workdir / "_old"
                    old_dir.mkdir()
                    core.extract_project_zip(old_zip, old_dir)
                    old_main = (old_dir / "main.tex").read_text(encoding="utf-8")
                    (workdir / "old.tex").write_text(old_main, encoding="utf-8")
                    effective_old = None  # already written
                else:
                    effective_old = old_tex

                # Two project zips: inline each version's \input and \include files, each from its own project, so
                # an edit inside sections/intro.tex is marked. With a single .tex on either side nothing is
                # flattened: that side's included text is not there to compare.
                if old_zip is not None and new_zip is not None:
                    runner.inline_project_includes(workdir, old_dir)

                return runner.run_diff(
                    workdir, effective_old, effective_new, engine, timeout=120,
                    add_legend=(legend == "true"),
                    # Figures can only be present when the new version came as a .zip.
                    figure_placeholders=new_zip is None,
                )

        try:
            res = await run_in_threadpool(_do)
        except core.ValidationError as e:
            return _invalid(e)
        return _result_or_error(res) or _pdf_response(res.pdf_bytes, "diff.pdf", res.notes)

    _DOCX_MIME = (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )

    @api.post("/convert")
    async def convert_endpoint(
        request: Request,
        file: UploadFile = File(...),
        anonymize: str = Form("false"),
        style: str = Form("manuscript"),
    ):
        if not await _enforce_rate_limit_async(request, "convert"):
            return JSONResponse({"error": "rate_limited"}, status_code=429)
        if _too_large(request, core.MAX_ZIP_UPLOAD_BYTES + _MULTIPART_SLACK):
            return JSONResponse({"error": "invalid", "detail": "File is too large."}, status_code=400)
        if style not in ("manuscript", "preprint"):
            style = "manuscript"
        try:
            tex, zip_bytes = await _read_upload(file)
        except core.ValidationError as e:
            return _invalid(e)

        def _do():
            with tempfile.TemporaryDirectory(dir="/tmp") as d:
                workdir = Path(d)
                if zip_bytes is not None:
                    core.extract_project_zip(zip_bytes, workdir)
                    return runner.convert_to_manuscript(
                        workdir, None, anonymize=(anonymize == "true"), style=style
                    )
                return runner.convert_to_manuscript(
                    workdir, tex, anonymize=(anonymize == "true"), style=style
                )

        try:
            res = await run_in_threadpool(_do)
        except core.ValidationError as e:
            return _invalid(e)
        if not res.ok:
            return JSONResponse(
                {"error": "convert", "detail": res.error}, status_code=422
            )
        filename = "preprint.docx" if style == "preprint" else "manuscript.docx"
        return Response(
            content=res.docx_bytes,
            media_type=_DOCX_MIME,
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "X-Content-Type-Options": "nosniff",
            },
        )

    # ------------------------------------------------------------------
    # Shared async helpers for bib fetching
    # ------------------------------------------------------------------

    async def _one_at_a_time(turns, coro):
        async with turns:
            return await coro

    async def _fetch_doi_bib(client, doi: str) -> dict:
        """Fetch BibTeX for a DOI via CrossRef content negotiation."""
        from urllib.parse import quote as _urlquote
        encoded_doi = _urlquote(doi, safe="")
        try:
            # Paced and retried: fetching every DOI at once drew 429s and returned 32 of 45 as "error"
            # (2026-12-02). crossref_get keeps lookups under CrossRef's limit and retries 429/503.
            from latextools.papercheck import crossref_get
            resp = await crossref_get(
                client, f"https://api.crossref.org/works/{encoded_doi}/transform/application/x-bibtex",
                headers={
                    "User-Agent": "purplelink-bib-builder/1.0 (mailto:ben@purplelink.llc)",
                    "Accept": "application/x-bibtex",
                },
            )
            if resp.status_code == 404:
                return {"id": doi, "type": "doi", "status": "not_found", "bib": None}
            if resp.status_code != 200:
                return {"id": doi, "type": "doi", "status": "error", "bib": None}
            from latextools.bibbuilder import clean_crossref_bibtex
            bib = clean_crossref_bibtex(resp.text.strip())
            return {"id": doi, "type": "doi", "status": "ok", "bib": bib}
        except Exception:
            return {"id": doi, "type": "doi", "status": "error", "bib": None}

    async def _fetch_arxiv_bib(client, arxiv_id: str) -> dict:
        """Fetch metadata for an arXiv ID and format as BibTeX."""
        from latextools.bibbuilder import format_arxiv_bib
        try:
            resp = await client.get(
                "https://export.arxiv.org/api/query",
                params={"id_list": arxiv_id, "max_results": "1"},
            )
            if resp.status_code != 200:
                return {"id": arxiv_id, "type": "arxiv", "status": "error", "bib": None}
            bib = format_arxiv_bib(arxiv_id, resp.text)
            if bib is None:
                return {"id": arxiv_id, "type": "arxiv", "status": "not_found", "bib": None}
            return {"id": arxiv_id, "type": "arxiv", "status": "ok", "bib": bib}
        except Exception:
            return {"id": arxiv_id, "type": "arxiv", "status": "error", "bib": None}

    # ------------------------------------------------------------------
    # /word-to-latex — convert .docx to a LaTeX starting point
    # ------------------------------------------------------------------

    @api.post("/word-to-latex")
    async def word_to_latex_endpoint(
        request: Request,
        file: UploadFile = File(...),
    ):
        if not await _enforce_rate_limit_async(request, "word-to-latex"):
            return JSONResponse({"error": "rate_limited"}, status_code=429)
        if _too_large(request, core.MAX_DOCX_UPLOAD_BYTES):
            return JSONResponse({"error": "invalid", "detail": "File is too large (max 5 MB)."}, status_code=400)
        try:
            data = await _read_capped(file, core.MAX_DOCX_UPLOAD_BYTES)
        except _UploadTooLarge:
            return JSONResponse({"error": "invalid", "detail": "File is too large (max 5 MB)."}, status_code=400)
        try:
            core.validate_docx_upload(file.filename or "", len(data))
        except core.ValidationError as e:
            return _invalid(e)

        import subprocess as _sp

        def _do():
            with tempfile.TemporaryDirectory(dir="/tmp") as d:
                workdir = Path(d)
                docx_path = workdir / "input.docx"
                tex_path = workdir / "output.tex"
                docx_path.write_bytes(data)
                # --extract-media writes the document's images to ./media, which the \includegraphics lines name;
                # without it the user got a .tex whose figures could not be found (2026-12-09).
                # The image's apt pandoc (2.x) is older than the 3.12 this was checked with; if it refuses
                # --extract-media under --sandbox, convert as before (a .tex without its images) rather than fail.
                base = ["pandoc", str(docx_path), "-o", str(tex_path), "--wrap=none", "--standalone"]
                proc = run_pandoc_sandboxed(base + ["--extract-media=."], cwd=workdir, timeout=60)
                if proc.returncode != 0 or not tex_path.exists():
                    import shutil as _shutil
                    _shutil.rmtree(workdir / "media", ignore_errors=True)
                    proc = run_pandoc_sandboxed(base, cwd=workdir, timeout=60)
                if proc.returncode != 0 or not tex_path.exists():
                    return None, proc.stderr.strip()[:500] or "pandoc failed"
                return core.word_to_latex_payload(workdir, tex_path), None

        try:
            payload, err = await run_in_threadpool(_do)
        except _sp.TimeoutExpired:
            return JSONResponse({"error": "convert", "detail": "Conversion timed out."}, status_code=422)
        except (OSError, RuntimeError) as e:
            return JSONResponse({"error": "convert", "detail": "Conversion failed."}, status_code=422)
        if err:
            return JSONResponse({"error": "convert", "detail": err}, status_code=422)
        body, media_type, filename = payload
        return Response(
            content=body,
            media_type=media_type,
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "X-Content-Type-Options": "nosniff",
            },
        )

    # ------------------------------------------------------------------
    # /render-equation — compile LaTeX math to a PNG image
    # ------------------------------------------------------------------

    @api.post("/render-equation")
    async def render_equation_endpoint(
        request: Request,
        equation: str = Form(...),
        mode: str = Form("display"),
        dpi: int = Form(300),
    ):
        if not await _enforce_rate_limit_async(request, "render-equation"):
            return JSONResponse({"error": "rate_limited"}, status_code=429)
        equation = equation.strip()
        if not equation:
            return JSONResponse({"error": "invalid", "detail": "Equation is empty."}, status_code=400)
        if len(equation) > 2000:
            return JSONResponse({"error": "invalid", "detail": "Equation is too long (max 2000 chars)."}, status_code=400)
        import re as _re
        _UNSAFE_LATEX = _re.compile(
            r'\\(input|include|openin|openout|read|write|catcode|def|let|newcommand|renewcommand)\b',
            _re.IGNORECASE,
        )
        if _UNSAFE_LATEX.search(equation):
            return JSONResponse({"error": "invalid", "detail": "Equation contains disallowed LaTeX commands."}, status_code=400)
        dpi = max(72, min(dpi, 600))
        if mode not in ("display", "inline"):
            mode = "display"

        # Pasted delimiters and align/gather blocks are unwrapped; display mode is a tight box (see core).
        tex_src = core.equation_document(equation, mode)

        import subprocess as _sp

        def _do():
            with tempfile.TemporaryDirectory(dir="/tmp") as d:
                workdir = Path(d)
                (workdir / "eq.tex").write_text(tex_src, encoding="utf-8")
                # Compile with pdflatex
                proc = _sp.run(
                    ["pdflatex", "-interaction=nonstopmode", "-halt-on-error",
                     "-no-shell-escape", "eq.tex"],
                    cwd=workdir, capture_output=True, text=True, timeout=30,
                    env=minimal_env(workdir),
                )
                pdf_path = workdir / "eq.pdf"
                if proc.returncode != 0 or not pdf_path.exists():
                    log = (workdir / "eq.log").read_text(errors="replace") if (workdir / "eq.log").exists() else proc.stdout
                    # Extract first error line for a useful message
                    for line in log.splitlines():
                        if line.startswith("!"):
                            return None, line[1:].strip()[:200]
                    return None, "Equation could not be rendered — check your LaTeX syntax."
                # Convert PDF to PNG with pdftoppm
                png_stem = workdir / "eq"
                conv = _sp.run(
                    ["pdftoppm", "-png", "-r", str(dpi), "-singlefile",
                     str(pdf_path), str(png_stem)],
                    cwd=workdir, capture_output=True, timeout=15,
                    env=minimal_env(workdir),
                )
                png_path = workdir / "eq.png"
                if conv.returncode != 0 or not png_path.exists():
                    stderr = conv.stderr.strip()[:200] if conv.stderr else ""
                    return None, f"Image conversion failed.{(' ' + stderr) if stderr else ''}"
                return png_path.read_bytes(), None

        try:
            png_bytes, err = await run_in_threadpool(_do)
        except _sp.TimeoutExpired:
            return JSONResponse({"error": "render", "detail": "Rendering timed out — equation may be too complex."}, status_code=422)
        except Exception as e:
            return JSONResponse({"error": "render", "detail": "An error occurred during rendering."}, status_code=422)
        if err:
            return JSONResponse({"error": "render", "detail": err}, status_code=422)
        return Response(
            content=png_bytes,
            media_type="image/png",
            headers={
                "Content-Disposition": 'attachment; filename="equation.png"',
                "X-Content-Type-Options": "nosniff",
            },
        )

    # ------------------------------------------------------------------
    # /bib-from-ids — build a .bib file from DOIs and arXiv IDs
    # ------------------------------------------------------------------

    @api.post("/bib-from-ids")
    async def bib_from_ids_endpoint(
        request: Request,
        ids: str = Form(...),
    ):
        import asyncio
        import httpx
        from latextools.bibbuilder import parse_ids

        if not await _enforce_rate_limit_async(request, "bib-from-ids"):
            return JSONResponse({"error": "rate_limited"}, status_code=429)

        parsed = parse_ids(ids)
        if not parsed:
            return JSONResponse({"error": "invalid", "detail": "No valid DOIs or arXiv IDs found."}, status_code=400)

        async with httpx.AsyncClient(
            timeout=httpx.Timeout(connect=5.0, read=10.0, write=5.0, pool=5.0),
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=5),
        ) as client:
            coros = []
            cr_turns = asyncio.Semaphore(REQUEST_CROSSREF_IN_FLIGHT)   # see /validate-bib
            for kind, clean_id in parsed:
                if kind == "doi":
                    coros.append(_one_at_a_time(cr_turns, _fetch_doi_bib(client, clean_id)))
                else:
                    coros.append(_fetch_arxiv_bib(client, clean_id))
            results = await asyncio.gather(*coros, return_exceptions=True)

        entries = []
        for (kind, clean_id), r in zip(parsed, results):
            if isinstance(r, Exception):
                entries.append({"id": clean_id, "type": kind, "status": "error", "bib": None})
            else:
                entries.append(r)

        combined = "\n\n".join(e["bib"] for e in entries if e.get("bib"))
        return JSONResponse({"entries": entries, "combined_bib": combined})

    # ------------------------------------------------------------------
    # /validate-bib — layered BibTeX validator
    # ------------------------------------------------------------------

    async def _doi_check(client, r) -> None:
        if not r.doi:
            return
        try:
            # doi.org is a legitimate redirector, but the redirect target is
            # chosen by the (potentially attacker-controlled) DOI registrant,
            # so we must not blindly follow it (SSRF via open redirect --
            # see the identical guard used for papercheck.py's DOI lookup).
            # _resolve_doi_redirects_safely walks the chain manually and
            # vets every hop with _is_ssrf_safe_url before requesting it.
            # stop_off_doi_org: a doi.org redirect means the DOI is registered;
            # publisher pages answer servers with 403 and read as dead DOIs.
            from latextools.papercheck import _doi_unreachable, _resolve_doi_redirects_safely
            resp = await _resolve_doi_redirects_safely(client, r.doi, stop_off_doi_org=True)
            if _doi_unreachable(resp.status_code):
                return  # doi.org throttled or down: leave doi_ok as None
            r.doi_ok = resp.status_code < 400
            r.doi_status = resp.status_code
        except Exception:
            pass  # network failure / unsafe redirect -> leave doi_ok as None

    async def _crossref_check(client, r) -> None:
        from latextools.bibcheck import author_similarity, match_title
        if not r.title:
            return
        params = {
            "query.bibliographic": r.title[:200],
            "query.author": r.author[:100] if r.author else "",
            "rows": "1",
            # Pull everything we need for both verification *and* the
            # corrected-bib output in a single round trip.
            "select": "title,subtitle,DOI,author,issued,container-title,page,volume,issue,publisher",
            "mailto": "ben@purplelink.llc",
        }
        try:
            # Paced and retried: one unpaced gather of every entry's search drew 429s and left 47 of 50
            # entries unchecked (2026-12-02). crossref_get keeps searches under CrossRef's 3 per second.
            from latextools.papercheck import crossref_get
            resp = await crossref_get(
                client, "https://api.crossref.org/works", params=params,
                headers={"User-Agent": "purplelink-bib-validator/1.0 (mailto:ben@purplelink.llc)"},
            )
            if resp.status_code != 200:
                return
            items = resp.json().get("message", {}).get("items", [])
            if not items:
                r.crossref_confidence = 0.0
                return
            item = items[0]
            # Authors: CrossRef returns [{given, family, ...}, ...].
            authors_raw = item.get("author") or []
            r.crossref_authors = [
                _crossref_author_string(a) for a in authors_raw if a
            ] or None

            r.crossref_confidence, r.crossref_title, r.crossref_title_is_main_only = match_title(
                r.title, (item.get("title") or [""])[0], (item.get("subtitle") or [""])[0],
                cited_authors=r.author, found_authors=r.crossref_authors)
            r.crossref_doi = item.get("DOI", "")

            # Year is the first element of issued.date-parts[0].
            issued = item.get("issued") or {}
            parts = (issued.get("date-parts") or [[]])[0]
            if parts and isinstance(parts[0], int):
                r.crossref_year = parts[0]

            # Container title (journal/booktitle) is a list — take the first.
            ct = item.get("container-title") or []
            if ct:
                r.crossref_journal = ct[0]
            r.crossref_volume = item.get("volume") or None
            r.crossref_issue = item.get("issue") or None
            r.crossref_pages = item.get("page") or None
            r.crossref_publisher = item.get("publisher") or None

            # Author comparison (only meaningful when title actually matched).
            if r.author and r.crossref_authors:
                score = author_similarity(r.author, r.crossref_authors)
                if r.author_match is None or score > r.author_match:
                    r.author_match = score
        except Exception:
            pass

    async def _s2_check(client, r, s2_gate: "dict | None" = None) -> None:
        """S2 title match for one entry. Keyless, the first 429 (or no answer) sets s2_gate["down"] and the rest
        of the request skips S2, leaving those entries unchecked (s2_confidence None), never "not found"."""
        from latextools.bibcheck import author_similarity, title_similarity
        if not r.title:
            return
        if s2_gate is not None and s2_gate.get("down"):
            return
        params = {
            "query": r.title[:200],
            "fields": "title,authors,year,venue",
            "limit": "1",
        }
        try:
            from latextools.papercheck import s2_api_key, s2_keyed_get, s2_keyless_get
            key = s2_api_key()
            url = "https://api.semanticscholar.org/graph/v1/paper/search"
            if key:
                resp = await s2_keyed_get(client, url, key=key, params=params, retries=VALIDATE_BIB_S2_RETRIES)
            else:
                try:
                    resp = await s2_keyless_get(client, url, params=params)
                except Exception:
                    if s2_gate is not None:
                        s2_gate["down"] = True
                    raise
            if resp.status_code != 200:
                if not key and s2_gate is not None and (resp.status_code == 429 or resp.status_code >= 500):
                    s2_gate["down"] = True
                return
            papers = resp.json().get("data", [])
            if not papers:
                r.s2_confidence = 0.0
                return
            _apply_s2_paper(r, papers[0])
        except Exception:
            pass

    def _apply_s2_paper(r, found: dict) -> None:
        """Fill an entry's S2 fields from one S2 paper record (search hit or batch record)."""
        from latextools.bibcheck import author_similarity, match_title
        authors = found.get("authors") or []
        r.s2_authors = [a.get("name", "") for a in authors if a.get("name")] or None
        r.s2_confidence, r.s2_title, _ = match_title(
            r.title, found.get("title", ""), cited_authors=r.author, found_authors=r.s2_authors)
        r.s2_year = found.get("year")

        if r.author and r.s2_authors:
            score = author_similarity(r.author, r.s2_authors)
            # Prefer the higher of CrossRef / S2 author scores
            if r.author_match is None or score > r.author_match:
                r.author_match = score

    async def _s2_batch_by_doi(client, entries) -> set:
        """Settle entries that carry a DOI with POST /paper/batch: one request per 500 entries instead of one title
        search each. An entry counts as settled only when S2 has a record for its DOI and that record's title matches
        the cited title (>= VALIDATE_BIB_S2_BATCH_MIN_MATCH); everything else, and every entry when the batch call
        fails, goes on to the per-entry title search exactly as before. Returns the id()s of settled entries."""
        from latextools.bibcheck import title_similarity
        from latextools.papercheck import S2_BATCH_MAX_IDS, s2_api_key, s2_batch_post
        todo = [r for r in entries if r.title and r.doi]
        settled: set = set()
        for i in range(0, len(todo), S2_BATCH_MAX_IDS):
            chunk = todo[i:i + S2_BATCH_MAX_IDS]
            try:
                resp = await s2_batch_post(client, [f"DOI:{r.doi}" for r in chunk],
                                           fields="title,authors,year,venue", key=s2_api_key())
                if resp.status_code != 200:
                    continue
                records = resp.json()
            except Exception:
                continue
            if not isinstance(records, list) or len(records) != len(chunk):
                continue
            for r, rec in zip(chunk, records):
                if isinstance(rec, dict) and \
                        title_similarity(r.title, rec.get("title") or "") >= VALIDATE_BIB_S2_BATCH_MIN_MATCH:
                    _apply_s2_paper(r, rec)
                    settled.add(id(r))
        return settled

    async def _s2_checks(client, entries, turns, s2_gate) -> None:
        """Batch by DOI first, then title-search only the entries the batch did not settle."""
        import asyncio
        settled = await _s2_batch_by_doi(client, entries)
        await asyncio.gather(*[_one_at_a_time(turns, _s2_check(client, r, s2_gate))
                               for r in entries if id(r) not in settled])

    def _crossref_author_string(author: dict) -> str:
        """Render a CrossRef author object as "Family, Given" if possible."""
        family = (author.get("family") or "").strip()
        given = (author.get("given") or "").strip()
        name = (author.get("name") or "").strip()  # corporate / single-string author
        if family and given:
            return f"{family}, {given}"
        if family:
            return family
        return name

    @api.post("/validate-bib")
    async def validate_bib_endpoint(
        request: Request,
        file: UploadFile = File(...),
        check_doi: str = Form("false"),
        check_crossref: str = Form("false"),
        check_s2: str = Form("false"),
    ):
        import asyncio
        import httpx
        from latextools import bibcheck

        if not await _enforce_rate_limit_async(request, "validate-bib"):
            return JSONResponse({"error": "rate_limited"}, status_code=429)
        if _too_large(request, core.MAX_BIB_UPLOAD_BYTES):
            return JSONResponse({"error": "invalid", "detail": "File is too large (max 2 MB)."}, status_code=400)
        try:
            data = await _read_capped(file, core.MAX_BIB_UPLOAD_BYTES)
        except _UploadTooLarge:
            return JSONResponse({"error": "invalid", "detail": "File is too large (max 2 MB)."}, status_code=400)
        try:
            core.validate_bib_upload(file.filename or "", len(data))
        except core.ValidationError as e:
            return _invalid(e)

        bib_text = data.decode("utf-8", errors="replace")
        results = bibcheck.parse_bib(bib_text)

        do_doi = check_doi == "true"
        do_crossref = check_crossref == "true"
        do_s2 = check_s2 == "true"

        if do_doi or do_crossref or do_s2:
            net = results[: bibcheck.MAX_NETWORK_ENTRIES]
            async with httpx.AsyncClient(timeout=10.0) as client:
                coros = []
                # crossref_get's pacer is shared by every request in this container. Queue at most
                # REQUEST_CROSSREF_IN_FLIGHT checks per request at a time, so a small request is not stuck
                # behind a 100-entry one (measured 2026-12-02: 62.5 s for 5 entries started 1 s after 100).
                cr_turns = asyncio.Semaphore(REQUEST_CROSSREF_IN_FLIGHT)
                # Same for Semantic Scholar once keyed: its pacer allows one request per 1.1 s across the container.
                # Two turns, so one entry uses the pacer while another waits out a 429 backoff.
                from latextools.papercheck import s2_api_key
                # Keyless, checks go one at a time so each reads the gate only when its turn comes: the first 429
                # then stops S2 for the rest of this request instead of every queued entry drawing one.
                s2_keyed = bool(s2_api_key())
                s2_turns = asyncio.Semaphore(REQUEST_S2_IN_FLIGHT if s2_keyed else 1)
                s2_gate = None if s2_keyed else {"down": False}
                for r in net:
                    if do_doi:
                        coros.append(_doi_check(client, r))
                    if do_crossref:
                        coros.append(_one_at_a_time(cr_turns, _crossref_check(client, r)))

                if do_s2:
                    coros.append(_s2_checks(client, net, s2_turns, s2_gate))
                # Paced CrossRef checks take about 70 s for 100 entries live (2026-12-02), and the web function
                # stops at 150 s. Past the budget the unfinished checks are cancelled and their entries stay
                # unchecked, as a failed lookup would leave them, so the user still gets the parse results.
                tasks = [asyncio.ensure_future(c) for c in coros]
                if tasks:
                    done, pending = await asyncio.wait(tasks, timeout=VALIDATE_BIB_NETWORK_BUDGET_SECONDS)
                    for t in done:
                        if not t.cancelled():
                            t.exception()   # retrieved, as gather(return_exceptions=True) did; the checks catch their own
                    for t in pending:
                        t.cancel()
                    if pending:
                        await asyncio.gather(*pending, return_exceptions=True)
                        logger.warning("validate-bib: %d of %d network checks cut by the time budget",
                                       len(pending), len(tasks))

        bibcheck.discard_poor_s2_hits(results)
        return JSONResponse({
            "entries": [r.to_dict() for r in results],
            "summary": bibcheck.summarize(results),
            "annotated_bib": bibcheck.annotate_bib(bib_text, results),
            "corrected_bib": bibcheck.correct_bib(bib_text, results),
        })

    # ------------------------------------------------------------------
    # /markdown-convert — convert Markdown to PDF or Word via pandoc
    # ------------------------------------------------------------------

    @api.post("/markdown-convert")
    async def markdown_convert_endpoint(
        request: Request,
        text: str = Form(""),
        file: UploadFile = File(None),
        target: str = Form("pdf"),
    ):
        if not await _enforce_rate_limit_async(request, "markdown-convert"):
            return JSONResponse({"error": "rate_limited"}, status_code=429)
        if _too_large(request, core.MAX_MD_UPLOAD_BYTES):
            return JSONResponse({"error": "invalid", "detail": "Markdown is too large (max 2 MB)."}, status_code=400)
        if target not in ("pdf", "docx"):
            target = "pdf"

        if file is not None and (file.filename or ""):
            try:
                data = await _read_capped(file, core.MAX_MD_UPLOAD_BYTES)
            except _UploadTooLarge:
                return JSONResponse(
                    {"error": "invalid", "detail": "Markdown is too large (max 2 MB)."}, status_code=400
                )
            try:
                core.validate_md_upload(file.filename or "", len(data))
            except core.ValidationError as e:
                return _invalid(e)
            md_source = data.decode("utf-8", errors="replace")
        else:
            md_source = text
            if len(md_source.encode("utf-8")) > core.MAX_MD_UPLOAD_BYTES:
                return JSONResponse({"error": "invalid", "detail": "Markdown is too large (max 2 MB)."}, status_code=400)

        if not md_source.strip():
            return JSONResponse({"error": "invalid", "detail": "No Markdown content provided."}, status_code=400)

        import subprocess as _sp

        def _do():
            with tempfile.TemporaryDirectory(dir="/tmp") as d:
                workdir = Path(d)
                md_path = workdir / "input.md"
                out_path = workdir / f"output.{target}"
                md_path.write_text(core.markdown_block_breaks(md_source), encoding="utf-8")
                # --sandbox: the Markdown may name images by path or URL; none
                # of that may be read or fetched. It does not limit the PDF
                # engine, which is confined separately as described below.
                # The packaged pandoc's --sandbox does not stop the docx writer
                # embedding a local file named by an image path (verified live
                # on 2026-10-14), so images are replaced by their alt text in
                # the document tree before any file is read.
                filter_path = workdir / "no_images.lua"
                filter_path.write_text(NO_IMAGES_LUA, encoding="utf-8")
                cmd = ["pandoc", str(md_path), "-o", str(out_path),
                       "--standalone", "--wrap=none",
                       f"--lua-filter={filter_path}"]
                if target == "pdf":
                    # Pandoc passes raw LaTeX in the Markdown straight through to
                    # pdflatex, so this path is only as safe as the engine's
                    # confinement. Two layers enforce that: the image bakes
                    # openin_any=p / shell_escape=f into texmf.cnf (verified at
                    # build, see image .run_commands above), and we pass
                    # -no-shell-escape explicitly here so \write18 fails closed
                    # even if the global default ever regresses. Absolute/parent
                    # \input/\openin are blocked by openin_any=p.
                    cmd += ["--pdf-engine=pdflatex",
                            "--pdf-engine-opt=-no-shell-escape"]
                # Not --sandbox: it fails for the docx and pdf writers on this
                # image. The Lua filter above is the file-read control.
                proc = run_pandoc_plain(cmd, cwd=workdir, timeout=90)
                if proc.returncode != 0 or not out_path.exists():
                    return None, proc.stderr.strip()[:500] or "pandoc failed"
                return out_path.read_bytes(), None

        try:
            out_bytes, err = await run_in_threadpool(_do)
        except _sp.TimeoutExpired:
            return JSONResponse({"error": "convert", "detail": "Conversion timed out."}, status_code=422)
        except (OSError, RuntimeError):
            return JSONResponse({"error": "convert", "detail": "Conversion failed."}, status_code=422)
        if err:
            return JSONResponse({"error": "convert", "detail": err}, status_code=422)

        if target == "pdf":
            return _pdf_response(out_bytes, "converted.pdf")
        return Response(
            content=out_bytes,
            media_type=_DOCX_MIME,
            headers={
                "Content-Disposition": 'attachment; filename="converted.docx"',
                "X-Content-Type-Options": "nosniff",
            },
        )

    # ------------------------------------------------------------------
    # /pdf-compress — shrink a PDF with Ghostscript
    # ------------------------------------------------------------------

    _GS_LEVELS = {
        "screen": "/screen",
        "ebook": "/ebook",
        "printer": "/printer",
        "prepress": "/prepress",
    }

    @api.post("/pdf-compress")
    async def pdf_compress_endpoint(
        request: Request,
        file: UploadFile = File(...),
        level: str = Form("ebook"),
    ):
        if not await _enforce_rate_limit_async(request, "pdf-compress"):
            return JSONResponse({"error": "rate_limited"}, status_code=429)
        if _too_large(request, core.MAX_PDF_UPLOAD_BYTES):
            return JSONResponse({"error": "invalid", "detail": "File is too large (max 20 MB)."}, status_code=400)
        gs_setting = _GS_LEVELS.get(level, "/ebook")
        try:
            data = await _read_capped(file, core.MAX_PDF_UPLOAD_BYTES)
        except _UploadTooLarge:
            return JSONResponse({"error": "invalid", "detail": "File is too large (max 20 MB)."}, status_code=400)
        try:
            core.validate_pdf_upload(file.filename or "", len(data))
        except core.ValidationError as e:
            return _invalid(e)
        if not data.startswith(b"%PDF-"):
            return JSONResponse({"error": "invalid", "detail": "File is not a valid PDF."}, status_code=400)

        import subprocess as _sp

        def _do():
            with tempfile.TemporaryDirectory(dir="/tmp") as d:
                workdir = Path(d)
                in_path = workdir / "input.pdf"
                out_path = workdir / "output.pdf"
                in_path.write_bytes(data)
                proc = _sp.run(
                    ["gs", "-sDEVICE=pdfwrite", "-dCompatibilityLevel=1.4",
                     f"-dPDFSETTINGS={gs_setting}", "-dNOPAUSE", "-dQUIET",
                     "-dBATCH", "-dSAFER", f"-sOutputFile={out_path}", str(in_path)],
                    cwd=workdir, capture_output=True, text=True, timeout=90,
                )
                if proc.returncode != 0 or not out_path.exists():
                    return None, None, proc.stderr.strip()[:500] or "ghostscript failed"
                return out_path.read_bytes(), len(data), None

        try:
            out_bytes, original_size, err = await run_in_threadpool(_do)
        except _sp.TimeoutExpired:
            return JSONResponse({"error": "compress", "detail": "Compression timed out."}, status_code=422)
        except (OSError, RuntimeError):
            return JSONResponse({"error": "compress", "detail": "Compression failed."}, status_code=422)
        if err:
            return JSONResponse({"error": "compress", "detail": err}, status_code=422)

        return Response(
            content=out_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": 'attachment; filename="compressed.pdf"',
                "X-Content-Type-Options": "nosniff",
                "X-Original-Size": str(original_size),
                "X-Compressed-Size": str(len(out_bytes)),
                "Access-Control-Expose-Headers": "X-Original-Size, X-Compressed-Size",
            },
        )

    # ------------------------------------------------------------------
    # /file-to-markdown — convert PDF/Office/HTML/CSV/EPUB to Markdown
    # ------------------------------------------------------------------
    @api.post("/file-to-markdown")
    async def file_to_markdown_endpoint(
        request: Request,
        file: UploadFile = File(...),
    ):
        if not await _enforce_rate_limit_async(request, "file-to-markdown"):
            return JSONResponse({"error": "rate_limited"}, status_code=429)
        if _too_large(request, core.MAX_DOC2MD_UPLOAD_BYTES):
            return JSONResponse(
                {"error": "invalid", "detail": "File is too large (max 20 MB)."},
                status_code=400,
            )
        filename = file.filename or ""
        try:
            data = await _read_capped(file, core.MAX_DOC2MD_UPLOAD_BYTES)
        except _UploadTooLarge:
            return JSONResponse(
                {"error": "invalid", "detail": "File is too large (max 20 MB)."},
                status_code=400,
            )
        try:
            core.validate_doc2md_upload(filename, len(data))
        except core.ValidationError as e:
            return _invalid(e)
        if not core.doc2md_signature_ok(filename, data):
            return JSONResponse(
                {"error": "invalid", "detail": "File contents do not match its type."},
                status_code=400,
            )

        from latextools import doc2md

        def _do():
            with tempfile.TemporaryDirectory(dir="/tmp") as d:
                suffix = Path(filename).suffix.lower()
                in_path = Path(d) / f"input{suffix}"
                in_path.write_bytes(data)
                return doc2md.convert_to_markdown(str(in_path))

        try:
            md = await run_in_threadpool(_do)
        except Exception:
            # markitdown raises a variety of parser errors; the container's
            # request timeout bounds any pathological/slow input.
            logger.exception("file-to-markdown conversion failed")
            return JSONResponse(
                {"error": "convert", "detail": "Couldn't convert this file."},
                status_code=422,
            )
        if not md or not md.strip():
            return JSONResponse(
                {"error": "convert", "detail": "No text could be extracted from this file."},
                status_code=422,
            )
        return JSONResponse(
            {"markdown": md, "filename": filename},
            headers={"X-Content-Type-Options": "nosniff"},
        )

    # ------------------------------------------------------------------
    # /pdf-structure — free PDF-to-Structured-Data tool. Runs OpenDataLoader
    # (Apache-2.0, local mode) in an isolated JVM function and returns
    # reading-order Markdown + RAG-ready JSON. Nothing is retained.
    # ------------------------------------------------------------------
    @api.post("/pdf-structure")
    async def pdf_structure_endpoint(
        request: Request,
        file: UploadFile = File(...),
    ):
        if not await _enforce_rate_limit_async(request, "pdf-structure"):
            return JSONResponse({"error": "rate_limited"}, status_code=429)
        if _too_large(request, core.MAX_PDF_UPLOAD_BYTES):
            return JSONResponse(
                {"error": "invalid", "detail": "File is too large (max 20 MB)."},
                status_code=400,
            )
        try:
            data = await _read_capped(file, core.MAX_PDF_UPLOAD_BYTES)
        except _UploadTooLarge:
            return JSONResponse(
                {"error": "invalid", "detail": "File is too large (max 20 MB)."},
                status_code=400,
            )
        try:
            core.validate_pdf_upload(file.filename or "", len(data))
        except core.ValidationError as e:
            return _invalid(e)
        if not data.startswith(b"%PDF-"):
            return JSONResponse(
                {"error": "invalid", "detail": "File is not a valid PDF."},
                status_code=400,
            )

        try:
            result = await run_in_threadpool(lambda: pdf_structure_run.remote(data))
        except Exception:
            logger.exception("pdf-structure run failed")
            return JSONResponse(
                {"error": "convert", "detail": "Couldn't process this PDF."},
                status_code=422,
            )

        err = result.get("error") if isinstance(result, dict) else "convert"
        if err == "timeout":
            return JSONResponse(
                {"error": "convert", "detail": "This PDF took too long to process. Try a smaller or simpler file."},
                status_code=422,
            )
        if err in ("parse", "empty"):
            return JSONResponse(
                {"error": "convert", "detail": "No structured content could be extracted from this PDF."},
                status_code=422,
            )
        if err:
            return JSONResponse(
                {"error": "convert", "detail": "Couldn't process this PDF."},
                status_code=422,
            )

        return JSONResponse(
            {
                "markdown": result.get("markdown", ""),
                "structured": result.get("json", {}),
                "summary": result.get("summary", {}),
            },
            headers={"X-Content-Type-Options": "nosniff"},
        )

    # ------------------------------------------------------------------
    # /word-stats — free Document Insights tool. Extracts plain text from
    # an uploaded document and (for academic papers) splices it into named
    # sections. ALL statistics are computed client-side; this endpoint only
    # does the format-to-text conversion the browser can't. Retains nothing.
    # ------------------------------------------------------------------
    @api.post("/word-stats")
    async def word_stats_endpoint(
        request: Request,
        file: UploadFile = File(...),
    ):
        if not await _enforce_rate_limit_async(request, "word-stats"):
            return JSONResponse({"error": "rate_limited"}, status_code=429)
        if _too_large(request, core.MAX_DOC2MD_UPLOAD_BYTES):
            return JSONResponse(
                {"error": "invalid", "detail": "File is too large (max 20 MB)."},
                status_code=400,
            )
        filename = file.filename or ""
        try:
            data = await _read_capped(file, core.MAX_DOC2MD_UPLOAD_BYTES)
        except _UploadTooLarge:
            return JSONResponse(
                {"error": "invalid", "detail": "File is too large (max 20 MB)."},
                status_code=400,
            )
        try:
            core.validate_wordstats_upload(filename, len(data))
        except core.ValidationError as e:
            return _invalid(e)

        name_lc = filename.lower()
        is_pdf = name_lc.endswith(".pdf")
        is_plaintext = name_lc.endswith(core.WORDSTATS_PLAINTEXT_EXTENSIONS)

        # Magic-byte check for binary formats (plain-text formats skip it).
        if not is_plaintext and not core.doc2md_signature_ok(filename, data):
            # doc2md_signature_ok only knows the doc2md set; for .rtf/.odt we
            # do a lighter check (.odt is a zip; .rtf starts with "{\rtf").
            ok = True
            if name_lc.endswith(".odt"):
                ok = data[:4] == b"PK\x03\x04"
            elif name_lc.endswith(".rtf"):
                ok = data[:5] == b"{\\rtf"
            elif name_lc.endswith(core.DOC2MD_ALLOWED_EXTENSIONS):
                ok = False  # doc2md_signature_ok already said no
            if not ok:
                return JSONResponse(
                    {"error": "invalid", "detail": "File contents do not match its type."},
                    status_code=400,
                )

        from latextools import doc2md, papercheck

        def _extract():
            # Plain-text formats: decode directly (fast, no conversion).
            if is_plaintext:
                return data.decode("utf-8", errors="replace")
            # Everything else → markitdown / pdfplumber via doc2md.
            with tempfile.TemporaryDirectory(dir="/tmp") as d:
                suffix = Path(filename).suffix.lower()
                in_path = Path(d) / f"input{suffix}"
                in_path.write_bytes(data)
                return doc2md.convert_to_markdown(str(in_path))

        try:
            text = await run_in_threadpool(_extract)
        except Exception:
            logger.exception("word-stats extraction failed")
            return JSONResponse(
                {"error": "convert", "detail": "Couldn't read this file."},
                status_code=422,
            )
        if not text or not text.strip():
            return JSONResponse(
                {"error": "convert", "detail": "No text could be extracted from this file."},
                status_code=422,
            )

        # Academic section splice (best-effort). For PDFs we can also count
        # pages; for everything else page_count is null.
        sections = papercheck.splice_text_sections(text)
        # "academic" if we found at least two distinct narrative/structural
        # sections beyond the catch-all body.
        structural = [k for k in sections if k not in ("body", "figure_captions")]
        kind = "academic" if len(structural) >= 2 else "plain"

        page_count = None
        if is_pdf:
            try:
                import pdfplumber
                with pdfplumber.open(io.BytesIO(data)) as pdf:
                    page_count = len(pdf.pages)
            except Exception:
                page_count = None

        return JSONResponse(
            {
                "text": text,
                "kind": kind,
                "page_count": page_count,
                "sections": sections if kind == "academic" else None,
                "filename": filename,
            },
            headers={"X-Content-Type-Options": "nosniff"},
        )

    # ------------------------------------------------------------------
    # /paper-review/* — paid AI red-team manuscript review
    #
    # Flow:
    #   1. User pays via Stripe Checkout (Netlify Function).
    #   2. Stripe webhook (Netlify Function) calls /register-token here
    #      with the session_id and the freshly-minted job token.
    #   3. User is redirected to /tools/paper-review/upload/?session_id=…,
    #      which calls /redeem-session to get the job token.
    #   4. UI POSTs PDF + domain to /submit with the token. We .spawn() the
    #      heavy pipeline and immediately return.
    #   5. UI polls /status?token=… until status == "done".
    #   6. On first successful retrieval of result_md, the entry is kept
    #      for a short grace window (PAPER_RESULT_GRACE_SECONDS) so a
    #      dropped response, refresh, or duplicate tab can still retrieve
    #      it, then deleted — either inline on a later poll past the grace
    #      window, or by the sweep_stale_paper_jobs cron backstop.
    # ------------------------------------------------------------------

    import secrets as _secrets_module
    import time as _time_module

    # PAPER_JOB_TTL_SECONDS lives at module scope (see top of file) so the
    # scheduled sweep_stale_paper_jobs cron can share the same constant.

    def _gen_token() -> str:
        return _secrets_module.token_urlsafe(32)

    async def _register_publication_pack(session_id: str, email, amount_paid):
        """The $59 pack: a Deep review, a Revision Review and a response letter draft (three entries, none expire).
        Emails the three start links. Idempotency is the caller's earlier lookup on the session id."""
        email = email[:200] if isinstance(email, str) else ""
        minted = lab.mint_pack(_annual_store(), session_id=session_id, email=email,
                               amount_paid=int(amount_paid) if isinstance(amount_paid, int) else 0,
                               gen_token=_gen_token, now=_time_module.time())
        if email:
            try:
                from latextools import delivery as _delivery
                import httpx as _httpx
                async with _httpx.AsyncClient(timeout=10.0) as _ec:
                    _res = await _delivery.send_email(
                        _ec, to=email,
                        subject=lab.PACK_SUBJECT,
                        html=lab.html_pack_links(groups=lab.pack_groups(_annual_store(), session_id)),
                        tags=[{"name": "product", "value": lab.PUBLICATION_PACK}, {"name": "type", "value": "pack_links"}])
                if (_res or {}).get("status") != "ok":
                    logger.error("pack links email not sent for %s: %s", session_id[:16], _res)
            except Exception:
                logger.exception("pack links email failed for %s", session_id[:16])
        return JSONResponse({"tokens": [v["token"] for v in minted.values()], "product": lab.PUBLICATION_PACK,
                             "qty": 1, "status": "registered"})

    async def _register_annual_plan(payload: dict, session_id: str, product_cfg: dict, amount_paid, referral_code: str):
        """First purchase of the annual plan: the plan record, 12 tokens, and a plan email. No lifecycle seeding
        (the plan has its own reminders) and no .edu referral credit (annual pays the 6-review reward instead)."""
        sub_id = payload.get("subscription_id", "")
        term_end = payload.get("term_ends_at")
        email = payload.get("email", "")
        email = email[:200] if isinstance(email, str) else ""
        if not isinstance(sub_id, str) or not sub_id.startswith("sub_") or len(sub_id) > 100:
            return JSONResponse({"error": "missing_subscription_id"}, status_code=400)
        now = _time_module.time()
        if not isinstance(term_end, int) or term_end <= now or term_end > now + 400 * 86400:
            return JSONResponse({"error": "bad_term"}, status_code=400)
        existing_plan = annual.plan_by_subscription(annual_plans_dict, sub_id)
        if existing_plan:
            return JSONResponse({"error": "plan_exists"}, status_code=409)
        paid = int(amount_paid) if isinstance(amount_paid, int) else 0
        referral = None
        if referral_code:
            referrer_email = referral_dict.get(referral_code)
            if referrer_email:
                referral = annual.referral_block(referral_code, referrer_email, paid, now)
        fp = payload.get("card_fingerprint", "")
        plan, tokens = annual.create_plan(
            _annual_store(), root_session=session_id, email=email, subscription_id=sub_id,
            customer=str(payload.get("customer", ""))[:100], period_end=term_end, amount_paid=paid,
            cfg=product_cfg, gen_token=_gen_token, now=now, canonical_email=_buddy_canonical_email,
            referral=referral, card_fingerprint=fp[:100] if isinstance(fp, str) else "",
            invoice_id=str(payload.get("invoice_id", ""))[:100])
        entry = paper_tokens_dict.get(session_id)
        if isinstance(entry, dict):
            entry["amount_paid"] = paid
            paper_tokens_dict[session_id] = entry
        if email:
            await _annual_send_welcome(plan, tokens, renewed=False)
        return JSONResponse({"tokens": tokens, "product": annual.ANNUAL_PRODUCT, "qty": annual.PLAN_REVIEWS,
                             "plan_id": plan["plan_id"], "status": "registered"})

    @api.post("/paper-review/register-token")
    async def paper_review_register_token(request: Request):
        """Internal webhook target — called by the Netlify Stripe webhook
        after a successful Checkout payment. Header-authenticated only.

        Payload:
          { session_id, email, amount_paid, product, extras: {...} }

        Volume packs mint multiple tokens; everything else mints one. All
        tokens for a session are stored under the same session_id key so
        the buyer can retrieve them all if needed.

        Not IP-rate-limited: this is only reachable from the Netlify Stripe
        webhook (server-to-server), so the caller's IP is Netlify's function
        egress address shared across all purchases site-wide, not the buyer's.
        An IP-keyed limit here would risk 429-ing legitimate concurrent
        purchases rather than throttling an attacker. Auth is the header
        secret above; that plus Stripe's own signature check on the Netlify
        side is the real gate.
        """
        provided = request.headers.get("x-webhook-secret", "")
        expected = os.environ.get("BACKEND_WEBHOOK_SECRET", "")
        if not expected:
            return JSONResponse(
                {"error": "misconfigured", "detail": "backend secret not set"},
                status_code=500,
            )
        import hmac as _hmac
        if not _hmac.compare_digest(provided, expected):
            return JSONResponse({"error": "unauthorized"}, status_code=401)

        try:
            payload = await request.json()
        except Exception:
            return JSONResponse({"error": "invalid_json"}, status_code=400)

        session_id = (payload or {}).get("session_id", "")
        email = (payload or {}).get("email", "")
        amount_paid = (payload or {}).get("amount_paid", 0)
        # The price before discounts. A promotion code lowers amount_paid (to 0 for a free code), so the
        # mismapping check below compares the catalog price with this instead. Older webhooks omit it.
        amount_subtotal = (payload or {}).get("amount_subtotal", amount_paid)
        product_key = (payload or {}).get("product", "paper-review-standard")
        referral_code = (payload or {}).get("referral_code", "")
        referral_code = referral_code.strip()[:32] if isinstance(referral_code, str) else ""
        # The buyer's cross-sell code from stripe-webhook.mjs (netlify/lib/buyer-codes.mjs): 30% off one other
        # product, shown in the purchase email. Untrusted text, so only the code shape and a short date pass.
        import re as _re
        _buyer_code = (payload or {}).get("buyer_code", "")
        _buyer_code = _buyer_code if isinstance(_buyer_code, str) and _re.fullmatch(r"PL-[2-9A-HJKMNP-Z]{8}", _buyer_code) else ""
        _buyer_code_expires = (payload or {}).get("buyer_code_expires", "")
        _buyer_code_expires = _buyer_code_expires if isinstance(_buyer_code_expires, str) and _re.fullmatch(r"[A-Za-z]+ \d{1,2}, \d{4}", _buyer_code_expires) else ""
        if not _buyer_code_expires:
            _buyer_code = ""
        if not session_id or not isinstance(session_id, str) or len(session_id) > 200:
            return JSONResponse({"error": "missing_session_id"}, status_code=400)

        product_cfg = PAID_PRODUCTS.get(product_key)
        if not product_cfg:
            return JSONResponse(
                {"error": "unknown_product", "detail": product_key},
                status_code=400,
            )
        if product_key in lab.LAB_PRODUCTS:
            # Lab plans are subscriptions with monthly grants; they register through /lab/register only.
            return JSONResponse({"error": "use_lab_register", "detail": product_key}, status_code=400)

        # Defense-in-depth: the webhook is HMAC-authenticated, but a bug in
        # the Netlify Stripe webhook (e.g. a price_id -> product_key mapping
        # error) could still forward a product_key that doesn't match what
        # was actually charged. Cross-check amount_paid against the
        # catalog's expected amount for this product before minting tokens,
        # so a mismapped 5-pack can't mint a 20-pack's worth of tokens.
        # legacy_amounts: the price before a reprice, so a checkout session opened at the old price (or
        # recovered from one) and paid after the reprice build still delivers.
        expected_amount = product_cfg.get("amount")
        accepted_amounts = {expected_amount, *product_cfg.get("legacy_amounts", ())}
        list_amount = amount_subtotal if isinstance(amount_subtotal, int) else 0
        paid_amount = amount_paid if isinstance(amount_paid, int) else 0
        if expected_amount is not None and (list_amount not in accepted_amounts or not 0 <= paid_amount <= list_amount):
            return JSONResponse(
                {
                    "error": "amount_mismatch",
                    "detail": f"product {product_key} expects {expected_amount}, got {list_amount} (paid {paid_amount})",
                },
                status_code=400,
            )

        # Idempotent: re-registering the same session_id returns the same tokens.
        existing = paper_tokens_dict.get(session_id)
        if existing and isinstance(existing, dict):
            return JSONResponse({
                "tokens": existing.get("tokens", []),
                "product": existing.get("product_key"),
                "status": "exists",
            })

        if product_key == annual.ANNUAL_PRODUCT:
            return await _register_annual_plan(payload, session_id, product_cfg, amount_paid, referral_code)

        if product_key == lab.PUBLICATION_PACK:
            return await _register_publication_pack(session_id, email, amount_paid)

        qty = int(product_cfg.get("qty", 1))
        if qty < 1 or qty > MAX_PACK_QTY:
            logger.error(
                "product %s has out-of-bounds qty=%d (max %d); refusing to mint tokens",
                product_key, qty, MAX_PACK_QTY,
            )
            return JSONResponse({"error": "invalid_product_qty"}, status_code=500)
        tokens = [_gen_token() for _ in range(qty)]
        entry = {
            "tokens": tokens,
            "product_key": product_key,
            "product_cfg": product_cfg,
            "email": email[:200] if isinstance(email, str) else "",
            "amount_paid": int(amount_paid) if isinstance(amount_paid, int) else 0,
            "redeemed": False,
            "consumed_tokens": [],   # tokens that have been used
            "created_at": _time_module.time(),
            # Volume packs are sold as "tokens never expire" (packs page and
            # FAQ, the packs success page and email, /products/). A pack is
            # stored with no expiry (0): every expires_at check below treats
            # a falsy value as "never", and sweep_expired_paper_tokens keeps
            # the entry alive instead of purging it. Single purchases keep
            # the 7-day window to redeem.
            "expires_at": 0 if qty > 1 else _time_module.time() + PAPER_TOKEN_TTL_SECONDS,
        }
        paper_tokens_dict[session_id] = entry
        for _tok in tokens:
            paper_token_index_dict[_tok] = session_id
        # Spend on single reviews, for the annual plan comparison shown after a later review. Best effort.
        try:
            from latextools import upgrades as _upgrades
            _canon = _buddy_canonical_email(entry["email"]) if entry["email"] else ""
            _upgrades.record_spend(review_spend_dict, _canon, session_id, product_key,
                                   entry["amount_paid"], entry["created_at"])
        except Exception:
            logger.exception("review spend record failed for session=%s", session_id[:16])

        # Seed the lifecycle-email sequence for this purchase (tips, later
        # review-request, eventual win-back). Skipped if the buyer's email
        # already opted out. manuscript_title starts blank — the buyer
        # hasn't uploaded anything yet at purchase time; lifecycle_email_sweep
        # falls back to "your manuscript" when rendering.
        # Only Paper Review purchases: the sequence talks about "your review",
        # so a Cover Letter or Resume Review buyer must not get it.
        if (product_cfg.get("category") == "paper-review" and entry["email"]
                and not lifecycle_optout_dict.get(_email_key(entry["email"]))):
            customer_lifecycle_dict[session_id] = {
                "email": entry["email"],
                "manuscript_title": "",
                "purchased_at": entry["created_at"],
                "last_stage_sent": None,
                "last_sent_at": None,
            }

        # The referral reward for this order (if it came through a friend's link) is recorded by
        # /referral/register, which the Stripe webhook calls for every paid order. The .edu $2 credit that used to
        # run here was retired on 2026-11-05 so the two programs cannot stack.
        _ref_link = _referral_link(entry["email"])

        # Single purchases: email the upload link, so a buyer who paid on a
        # phone or closed the tab can come back from any device. Paper Review
        # redeems its token directly; the other tools redeem the session.
        if qty == 1 and entry["email"]:
            try:
                from latextools import delivery as _delivery
                import httpx as _httpx
                category = product_cfg.get("category", "")
                link = _purchase_start_link(session_id, entry)
                async with _httpx.AsyncClient(timeout=10.0) as _ec:
                    _email_result = await _delivery.send_email(
                        _ec,
                        to=entry["email"],
                        subject=f"Your {_delivery._READY_NAMES.get(category, 'purchase')}: link to start",
                        html=_delivery.html_purchase_link(
                            product_name=_delivery._READY_NAMES.get(category, "purchase"), link=link,
                            buyer_code=_buyer_code, buyer_code_expires=_buyer_code_expires,
                            referral_link=_ref_link),
                        tags=[{"name": "product", "value": product_key}],
                    )
                if _email_result.get("status") != "ok":
                    logger.error("purchase link email not sent for session_id=%s: %s", session_id, _email_result)
            except Exception:
                logger.exception("purchase link email send failed")

        # Volume-pack tokens: email them all immediately
        if qty > 1 and entry["email"]:
            try:
                from latextools import delivery as _delivery
                import httpx as _httpx
                async with _httpx.AsyncClient(timeout=10.0) as _ec:
                    _email_result = await _delivery.send_email(
                        _ec,
                        to=entry["email"],
                        subject=f"Your {qty}-pack of Paper Reviews",
                        html=_delivery.html_volume_pack_tokens(
                            tokens=tokens, pack_size=qty,
                            buyer_code=_buyer_code, buyer_code_expires=_buyer_code_expires,
                            referral_link=_ref_link),
                        tags=[{"name": "product", "value": product_key}],
                    )
                if _email_result.get("status") != "ok":
                    logger.error(
                        "volume pack email not sent for session_id=%s qty=%d: %s",
                        session_id, qty, _email_result,
                    )
            except Exception:
                logger.exception("volume pack email send failed")

        return JSONResponse({
            "tokens": tokens,
            "product": product_key,
            "qty": qty,
            "status": "registered",
        })

    # ---- Referrals for every product (latextools/referrals.py). Header-authenticated: only the Netlify functions
    # (stripe-webhook, checkout) call these. ------------------------------------------------------------------------

    @api.post("/referral/register")
    async def referral_register(request: Request):
        """Called by the Stripe webhook for every paid order. Records the order in the buyer ledger, makes the buyer's
        own code live, and, when the order came through someone else's link, records a pending reward for the daily
        loop. Payload: {session_id, email, product, amount_paid, referral_code}. Returns {code, link}."""
        import hmac as _hmac
        from latextools import referrals as _referrals
        expected = os.environ.get("BACKEND_WEBHOOK_SECRET", "")
        if not expected:
            return JSONResponse({"error": "misconfigured"}, status_code=500)
        if not _hmac.compare_digest(request.headers.get("x-webhook-secret", ""), expected):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        try:
            data = await request.json()
        except Exception:
            data = None
        if not isinstance(data, dict):
            return JSONResponse({"error": "invalid_json"}, status_code=400)
        session_id = data.get("session_id", "")
        email = data.get("email", "")
        if not isinstance(session_id, str) or not session_id.startswith("cs_") or len(session_id) > 200:
            return JSONResponse({"error": "bad_session"}, status_code=400)
        if not isinstance(email, str) or "@" not in email or len(email) > 200:
            return JSONResponse({"error": "bad_email"}, status_code=400)
        product = data.get("product", "")
        product = product[:80] if isinstance(product, str) else ""
        paid = data.get("amount_paid")
        paid = paid if isinstance(paid, int) and paid >= 0 else 0
        code_in = data.get("referral_code", "")
        code_in = code_in if isinstance(code_in, str) and _referrals.CODE_RE.match(code_in) else ""
        now = _time_module.time()
        canon = _buddy_canonical_email(email) or email.strip().lower()
        if paid > 0:
            _referrals.record_purchase(buyer_ledger_dict, canon, session_id, now)
        result = "no_referral"
        if code_in:
            referrer = referral_dict.get(code_in)
            if referrer:
                result = _referrals.make_pending(
                    referral_rewards_dict, session_id=session_id, referrer_email=referrer, referred_email=email,
                    product=product, paid_cents=paid, now=now, canonical_email=_buddy_canonical_email)
            else:
                result = "unknown_code"
        link = _referral_link(email)
        return JSONResponse({"code": _paper_referral_code(email) if link else "", "link": link,
                             "referral": result})

    @api.get("/referral/check")
    async def referral_check(request: Request):
        """{valid}: whether a ?ref= code belongs to a buyer. Checkout calls it before applying the friend discount."""
        import hmac as _hmac
        from latextools import referrals as _referrals
        expected = os.environ.get("BACKEND_WEBHOOK_SECRET", "")
        if not expected:
            return JSONResponse({"error": "misconfigured"}, status_code=500)
        if not _hmac.compare_digest(request.headers.get("x-webhook-secret", ""), expected):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        code = request.query_params.get("code", "")
        valid = bool(_referrals.CODE_RE.match(code or "")) and bool(referral_dict.get(code))
        return JSONResponse({"valid": valid})

    # ---- Paper Review annual plan endpoints (Part D). All header-authenticated: the Netlify functions
    # (stripe-webhook, paper-review-plan) are the only callers. -------------------------------------------------

    def _annual_auth(request: Request):
        import hmac as _hmac
        expected = os.environ.get("BACKEND_WEBHOOK_SECRET", "")
        if not expected:
            return JSONResponse({"error": "misconfigured"}, status_code=500)
        if not _hmac.compare_digest(request.headers.get("x-webhook-secret", ""), expected):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        return None

    async def _annual_json(request: Request):
        try:
            data = await request.json()
        except Exception:
            return None
        return data if isinstance(data, dict) else None

    def _annual_view_payload(plan: dict, token: str = "") -> dict:
        v = annual.plan_view(_annual_store(), plan, _time_module.time())
        if token:
            v["token"] = token
        return v

    @api.post("/paper-review/annual-renew")
    async def paper_review_annual_renew(request: Request):
        """invoice.paid (subscription_cycle) from the webhook. Re-reads the subscription from Stripe and mints the
        new year once, however many times this is called."""
        bad = _annual_auth(request)
        if bad:
            return bad
        data = await _annual_json(request)
        sub_id = (data or {}).get("subscription_id", "")
        if not isinstance(sub_id, str) or not sub_id.startswith("sub_"):
            return JSONResponse({"error": "missing_subscription_id"}, status_code=400)
        res = await _annual_renew_from_stripe(sub_id)
        if res.get("reason") == "stripe_unreadable":
            return JSONResponse({"error": "stripe_unreadable"}, status_code=502)   # webhook retries
        return JSONResponse({"ok": res.get("ok", False), "reason": res.get("reason"), "minted": res.get("minted", False)})

    @api.post("/paper-review/annual-revoke")
    async def paper_review_annual_revoke(request: Request):
        """A refund or dispute on an annual plan's invoice: stop the plan and drop its unused reviews."""
        bad = _annual_auth(request)
        if bad:
            return bad
        data = await _annual_json(request)
        sub_id = (data or {}).get("subscription_id", "")
        reason = str((data or {}).get("reason", "refund"))[:40]
        if not isinstance(sub_id, str) or not sub_id.startswith("sub_"):
            return JSONResponse({"error": "missing_subscription_id"}, status_code=400)
        dispute_id = str((data or {}).get("dispute_id") or "")[:80]
        res = annual.revoke(_annual_store(), sub_id, reason, _time_module.time(), dispute_id=dispute_id)
        # A full refund also stops the billing, or Stripe renews a plan that no longer issues reviews (as /lab/revoke).
        # A refusal is answered 502 so the webhook alerts and Stripe retries; a subscription that is already canceled
        # counts as stopped. A dispute leaves the billing alone, because a won dispute gives the plan back.
        if res["ok"] and reason != "dispute" and not await _annual_set_cancel(sub_id, True):
            snap = await _annual_fetch_subscription(sub_id)
            if not snap or snap.get("status") != "canceled":
                return JSONResponse({"error": "stripe_cancel_failed"}, status_code=502)
        return JSONResponse({"ok": res["ok"], "reason": res["reason"], "dropped": res.get("dropped", 0)})

    @api.post("/paper-review/annual-restore")
    async def paper_review_annual_restore(request: Request):
        """A dispute on an annual invoice was closed as won: give the plan back (see annual.restore)."""
        bad = _annual_auth(request)
        if bad:
            return bad
        data = await _annual_json(request)
        sub_id = (data or {}).get("subscription_id", "")
        dispute_id = str((data or {}).get("dispute_id") or "")[:80]
        if not isinstance(sub_id, str) or not sub_id.startswith("sub_"):
            return JSONResponse({"error": "missing_subscription_id"}, status_code=400)
        res = annual.restore(_annual_store(), sub_id, dispute_id, _time_module.time())
        if res.get("reason") == "restored":
            logger.info("annual: plan %s restored after a won dispute", res["plan"]["plan_id"])
        return JSONResponse({"ok": res["ok"], "reason": res["reason"], "restored": res.get("restored", 0)})

    @api.post("/paper-review/annual-status")
    async def paper_review_annual_status(request: Request):
        """customer.subscription.updated / .deleted: record cancel_at_period_end, status and the period end so a
        cancel or undo made in the Stripe portal shows at once. Records only: a past_due or unpaid status grants
        nothing, and a later period end is not a renewal (annual-renew mints, after reading a paid invoice)."""
        bad = _annual_auth(request)
        if bad:
            return bad
        data = await _annual_json(request)
        sub_id = (data or {}).get("subscription_id", "")
        if not isinstance(sub_id, str) or not sub_id.startswith("sub_"):
            return JSONResponse({"error": "missing_subscription_id"}, status_code=400)
        cancel = (data or {}).get("cancel_at_period_end")
        res = annual.apply_status(_annual_store(), {
            "subscription_id": sub_id,
            "status": (data or {}).get("status") if isinstance((data or {}).get("status"), str) else None,
            "cancel_at_period_end": cancel if isinstance(cancel, bool) else None,
        })
        return JSONResponse({"ok": res["plan"] is not None, "changed": res["changed"]})

    @api.post("/paper-review/annual-plan")
    async def paper_review_annual_plan(request: Request):
        """The plan page's read: validate the link, check Stripe live (portal changes, a missed renewal) and return
        the state. Changes nothing the buyer would notice."""
        bad = _annual_auth(request)
        if bad:
            return bad
        data = await _annual_json(request)
        token = (data or {}).get("token", "")
        plan, why = annual.plan_for_token(annual_plans_dict, _annual_secret(), token)
        if not plan:
            return JSONResponse({"error": why}, status_code=404 if why == "invalid" else 410)
        plan = await _annual_refresh(plan)
        return JSONResponse(_annual_view_payload(plan))

    async def _annual_refresh(plan: dict) -> dict:
        """Safety net behind the webhooks: read Stripe now and bring the plan in line (cancel mark, status, and a
        renewal whose invoice.paid we missed)."""
        if plan.get("revoked") or plan.get("ended"):
            return plan
        snap = await _annual_fetch_subscription(plan["subscription_id"])
        if snap:
            annual.apply_status(_annual_store(), snap)
            if snap.get("status") == "active" and isinstance(snap.get("period_end"), int) and snap["period_end"] > plan["period_end"]:
                res = annual.renew(_annual_store(), snap, cfg=PAID_PRODUCTS[annual.ANNUAL_PRODUCT],
                                   gen_token=_annual_gen_token, now=_time_module.time())
                if res.get("minted"):
                    await _annual_on_renewed(res)
        return annual_plans_dict.get(plan["plan_id"]) or plan

    async def _annual_change(request: Request, cancel: bool):
        bad = _annual_auth(request)
        if bad:
            return bad
        data = await _annual_json(request)
        token = (data or {}).get("token", "")
        plan, why = annual.plan_for_token(annual_plans_dict, _annual_secret(), token)
        if not plan:
            return JSONResponse({"error": why}, status_code=404 if why == "invalid" else 410)
        res = await _annual_apply_change(plan, cancel)
        if isinstance(res, JSONResponse):
            return res
        return JSONResponse(_annual_view_payload(plan, res))

    async def _annual_apply_change(plan: dict, cancel: bool):
        """Set or clear cancel_at_period_end at Stripe, rotate the plan link and send the confirmation email.
        Shared by the one-click link and the operator's emailed-cancel path. Returns the new plan token, or an
        error response."""
        if plan.get("revoked") or plan.get("ended") or plan.get("period_end", 0) < _time_module.time():
            return JSONResponse({"error": "plan_over"}, status_code=409)
        if not await _annual_set_cancel(plan["subscription_id"], cancel):
            return JSONResponse({"error": "stripe_failed"}, status_code=502)
        plan["cancel_at_period_end"] = cancel
        plan["nonce"] = annual.new_nonce()           # the link just used stops working; the new one is in the email
        annual_plans_dict[plan["plan_id"]] = plan
        link = annual.plan_link(_annual_secret(), plan)
        end = annual.date_label(plan["period_end"])
        await _annual_send(
            plan["email"], "Your plan will renew again" if not cancel else "Your plan will not renew",
            annual.html_plan_cancel_confirmation(end_label=end, link=link, undone=not cancel),
            "annual_undo" if not cancel else "annual_cancel")
        return link.split("?t=", 1)[1]

    @api.post("/paper-review/annual-cancel")
    async def paper_review_annual_cancel(request: Request):
        return await _annual_change(request, True)

    @api.post("/paper-review/annual-undo")
    async def paper_review_annual_undo(request: Request):
        return await _annual_change(request, False)

    @api.post("/paper-review/annual-cancel-by-email")
    async def paper_review_annual_cancel_by_email(request: Request):
        """The business email operator's path for a "cancel" reply: same effect as the one-click link (Stripe
        cancel_at_period_end, a new link, the confirmation email). Unlike annual-link it says whether a plan
        matched, because the caller must flag an unmatched sender for Ben instead of guessing. Only callers that
        hold BACKEND_WEBHOOK_SECRET reach it."""
        bad = _annual_auth(request)
        if bad:
            return bad
        data = await _annual_json(request)
        email = (data or {}).get("email", "")
        if not (isinstance(email, str) and "@" in email and len(email) <= 200):
            return JSONResponse({"error": "bad_email"}, status_code=400)
        key = _buddy_canonical_email(email) or _email_key(email)
        plan = annual.plan_by_email(list(annual_plans_dict.items()), key)
        if not plan:
            return JSONResponse({"matched": False})
        if plan.get("cancel_at_period_end"):
            return JSONResponse({"matched": True, "already": True, "plan_id": plan["plan_id"],
                                 "ends": annual.date_label(plan["period_end"])})
        res = await _annual_apply_change(plan, True)
        if isinstance(res, JSONResponse):
            return res
        logger.info("annual: cancelled by emailed request, plan %s", plan["plan_id"])
        return JSONResponse({"matched": True, "already": False, "plan_id": plan["plan_id"],
                             "ends": annual.date_label(plan["period_end"])})

    @api.post("/paper-review/annual-link")
    async def paper_review_annual_link(request: Request):
        """The plan page's email box: a fresh plan link to the address on the plan, if there is one. The answer is
        always the same, so it cannot be used to learn who has a plan."""
        bad = _annual_auth(request)
        if bad:
            return bad
        data = await _annual_json(request)
        email = (data or {}).get("email", "")
        if isinstance(email, str) and "@" in email and len(email) <= 200:
            key = _buddy_canonical_email(email) or _email_key(email)
            plan = annual.plan_by_email(list(annual_plans_dict.items()), key)
            if plan:
                plan["nonce"] = annual.new_nonce()
                annual_plans_dict[plan["plan_id"]] = plan
                await _annual_send(plan["email"], "Your plan link",
                                   annual.html_plan_link(link=annual.plan_link(_annual_secret(), plan)), "annual_link")
        return JSONResponse({"ok": True})

    # ---- Lab plan endpoints (latextools/lab.py). Same callers and auth as the annual ones above. Plan ids start
    # "lab_", so these routes and the annual routes never see each other's plans. -------------------------------

    def _lab_view_payload(plan: dict, token: str = "") -> dict:
        v = lab.plan_view(_annual_store(), plan, _time_module.time())
        if token:
            v["token"] = token
        return v

    async def _lab_apply_sync(snap: dict) -> dict:
        """lab.sync, then the emails it earned. A mail failure never undoes the grant."""
        res = lab.sync(_annual_store(), snap, gen_token=_annual_gen_token, now=_time_module.time())
        if res.get("minted") or res.get("cancel_flipped"):
            try:
                sent = await lab.notify(_annual_store(), res, secret=_annual_secret(), now=_time_module.time(),
                                        send_email=lambda **kw: _lab_send(kw["to"], kw["subject"], kw["html"], kw["tag"]))
                if (sent or {}).get("errors"):
                    # The grant stands; the customer was not told about it.
                    logger.error("lab: %d grant/cancel email(s) not sent for %s", sent["errors"],
                                 str(snap.get("subscription_id"))[:20])
            except Exception:
                logger.exception("lab: grant email failed for %s", str(snap.get("subscription_id"))[:20])
        return res

    async def _lab_refresh(plan: dict) -> dict:
        """Read Stripe now and bring the plan in line (a missed webhook, a portal change). Falls back to the stored
        plan when Stripe cannot be read."""
        if plan.get("revoked") or plan.get("ended"):
            return plan
        try:
            snap = await _lab_fetch_subscription(plan["subscription_id"])
            if snap:
                res = await _lab_apply_sync(snap)
                return res.get("plan") or plan
        except Exception:
            logger.exception("lab: refresh failed for plan %s", plan.get("plan_id"))
        return annual_plans_dict.get(plan["plan_id"]) or plan

    def _lab_plan_from_token(token):
        plan, why = lab.plan_for_token(annual_plans_dict, _annual_secret(), token, _time_module.time())
        if not plan:
            return None, JSONResponse({"error": why}, status_code=404 if why == "invalid" else 410)
        return plan, None

    async def _lab_first_grant(sub: str, snap) -> None:
        """Issue the grants that are due for a plan that exists. Never raises: the plan is registered either way,
        and the daily sweep and the plan page issue anything this call could not."""
        try:
            snap = snap or await _lab_fetch_subscription(sub)
            if snap:
                await _lab_apply_sync({**snap, "subscription_id": sub})
        except Exception:
            logger.exception("lab: first grant failed for %s", str(sub)[:20])

    @api.post("/lab/register")
    async def lab_register(request: Request):
        bad = _annual_auth(request)
        if bad:
            return bad
        data = await _annual_json(request) or {}
        sub = data.get("subscription_id")
        product = data.get("product")
        email = data.get("email")
        if not isinstance(sub, str) or not sub.strip() or len(sub) > 100:
            return JSONResponse({"error": "missing_subscription_id"}, status_code=400)
        cfg = PAID_PRODUCTS.get(product) if product in lab.LAB_PRODUCTS else None
        if not cfg:
            return JSONResponse({"error": "unknown_product"}, status_code=400)
        email = email.strip()[:200] if isinstance(email, str) else ""
        existing = lab.plan_by_subscription(annual_plans_dict, sub)
        if existing:
            # A re-sent webhook: issue whatever is still due (an earlier call may have died between the plan
            # write and the first grant), then answer as before.
            await _lab_first_grant(sub, None)
            return JSONResponse({"status": "exists", "plan_id": existing["plan_id"], "product": existing["product"]})
        if not lab.amount_ok(cfg, data.get("amount_paid"), data.get("amount_subtotal")):
            return JSONResponse({"error": "amount_mismatch"}, status_code=400)
        snap = await _lab_fetch_subscription(sub)
        if not snap:
            return JSONResponse({"error": "stripe_unreadable"}, status_code=502)
        if snap.get("latest_invoice_paid") is not True:
            return JSONResponse({"error": "unpaid"}, status_code=409)
        sid = data.get("session_id")
        root = sid if isinstance(sid, str) and sid and len(sid) <= 200 else "lab-" + sub
        res = lab.register(_annual_store(), subscription_id=sub, product=product, email=email, root=root,
                           customer=str(data.get("customer") or "")[:100], snap=snap, gen_token=_annual_gen_token,
                           now=_time_module.time(), canonical_email=_buddy_canonical_email)
        if res.get("reason") == "in_progress":
            return JSONResponse({"error": "in_progress"}, status_code=409)
        if not res.get("ok"):
            return JSONResponse({"error": res.get("reason", "unknown_product")}, status_code=400)
        plan = res["plan"]
        # The webhook calls only this route at checkout, so the first month's links are issued and mailed here.
        await _lab_first_grant(sub, snap)
        return JSONResponse({"status": "registered" if res.get("created") else "exists",
                             "plan_id": plan["plan_id"], "product": plan["product"]})

    @api.post("/lab/sync")
    async def lab_sync(request: Request):
        bad = _annual_auth(request)
        if bad:
            return bad
        data = await _annual_json(request) or {}
        sub = data.get("subscription_id")
        if not isinstance(sub, str) or not sub:
            return JSONResponse({"error": "missing_subscription_id"}, status_code=400)
        snap = await _lab_fetch_subscription(sub)
        if not snap:
            return JSONResponse({"error": "stripe_unreadable"}, status_code=502)
        # The fetched snapshot is the subscription asked for; never let a mismatched read touch another plan.
        snap = {**snap, "subscription_id": sub}
        res = await _lab_apply_sync(snap)
        if res.get("reason") == "unknown_plan":
            return JSONResponse({"ok": True, "status": "unknown_plan", "minted": 0})
        return JSONResponse({"ok": True, "status": "synced", "minted": len(res.get("minted") or [])})

    @api.post("/lab/revoke")
    async def lab_revoke(request: Request):
        bad = _annual_auth(request)
        if bad:
            return bad
        data = await _annual_json(request) or {}
        sub, reason = data.get("subscription_id"), data.get("reason")
        if not isinstance(sub, str) or not sub or reason not in ("refund", "dispute"):
            return JSONResponse({"error": "bad_request"}, status_code=400)
        dispute = data.get("dispute_id") if isinstance(data.get("dispute_id"), str) else ""
        res = lab.revoke(_annual_store(), sub, reason, _time_module.time(), dispute)
        # A full refund also stops the billing, or the next renewal charges a plan that no longer issues reviews.
        # A refusal is answered 502 so the webhook alerts and Stripe retries; a subscription that is already canceled
        # (refunded and canceled together in the Dashboard) counts as stopped.
        if res["ok"] and reason == "refund" and not await _lab_set_cancel(sub, True):
            snap = await _lab_fetch_subscription(sub)
            if not snap or snap.get("status") != "canceled":
                return JSONResponse({"error": "stripe_cancel_failed"}, status_code=502)
        return JSONResponse({"ok": res["ok"], "reason": res["reason"]})

    @api.post("/lab/restore")
    async def lab_restore(request: Request):
        bad = _annual_auth(request)
        if bad:
            return bad
        data = await _annual_json(request) or {}
        sub = data.get("subscription_id")
        dispute = data.get("dispute_id") if isinstance(data.get("dispute_id"), str) else ""
        if not isinstance(sub, str) or not sub:
            return JSONResponse({"error": "bad_request"}, status_code=400)
        res = lab.restore(_annual_store(), sub, dispute, _time_module.time())
        return JSONResponse({"ok": res["ok"], "reason": res["reason"], "restored": bool(res.get("restored"))})

    @api.post("/lab/plan")
    async def lab_plan_view(request: Request):
        bad = _annual_auth(request)
        if bad:
            return bad
        data = await _annual_json(request) or {}
        plan, err = _lab_plan_from_token(data.get("token", ""))
        if err:
            return err
        plan = await _lab_refresh(plan)
        return JSONResponse(_lab_view_payload(plan))

    async def _lab_change(request: Request, cancel: bool):
        bad = _annual_auth(request)
        if bad:
            return bad
        data = await _annual_json(request) or {}
        plan, err = _lab_plan_from_token(data.get("token", ""))
        if err:
            return err
        if plan.get("revoked") or plan.get("ended") or plan.get("period_end", 0) < _time_module.time():
            return JSONResponse({"error": "plan_over"}, status_code=409)
        if not await _lab_set_cancel(plan["subscription_id"], cancel):
            return JSONResponse({"error": "stripe_failed"}, status_code=502)
        plan["cancel_at_period_end"] = cancel
        lab.rotate_nonce(_annual_store(), plan)       # the link just used stops working; the new one is in the email
        link = lab.plan_link(_annual_secret(), plan, _time_module.time())
        await _lab_send(
            plan["email"],
            lab.cancel_subject(not cancel),
            lab.html_cancel_confirmation(end_label=lab.date_label(plan["period_end"]), link=link, undone=not cancel),
            "lab_undo" if not cancel else "lab_cancel")
        return JSONResponse(_lab_view_payload(plan, link.split("?t=", 1)[1]))

    @api.post("/lab/cancel")
    async def lab_cancel(request: Request):
        return await _lab_change(request, True)

    @api.post("/lab/undo")
    async def lab_undo(request: Request):
        return await _lab_change(request, False)

    @api.post("/lab/rotate-group-link")
    async def lab_rotate_group_link(request: Request):
        bad = _annual_auth(request)
        if bad:
            return bad
        data = await _annual_json(request) or {}
        token = data.get("token", "")
        plan, err = _lab_plan_from_token(token)
        if err:
            return err
        if plan.get("tier") != "lab-plus":
            return JSONResponse({"error": "not_plus"}, status_code=409)
        plan = lab.rotate_group(_annual_store(), plan)
        return JSONResponse(_lab_view_payload(plan, token))

    @api.post("/lab/link")
    async def lab_link(request: Request):
        """Always the same answer, so it cannot be used to learn who has a plan."""
        bad = _annual_auth(request)
        if bad:
            return bad
        data = await _annual_json(request) or {}
        email = data.get("email", "")
        if isinstance(email, str) and "@" in email and len(email) <= 200:
            key = _buddy_canonical_email(email) or _email_key(email)
            plan = lab.plan_by_email(list(annual_plans_dict.items()), key)
            if plan:
                lab.rotate_nonce(_annual_store(), plan)
                await _lab_send(plan["email"], lab.LINK_SUBJECT,
                                lab.html_link(link=lab.plan_link(_annual_secret(), plan, _time_module.time())), "lab_link")
        return JSONResponse({"ok": True})

    import re as _lab_re
    _LAB_GROUP_RE = _lab_re.compile(r"^lg_[A-Za-z0-9_-]{16,64}$")

    def _lab_group_plan(data: dict):
        key = data.get("k")
        if not isinstance(key, str) or not _LAB_GROUP_RE.match(key):
            return None
        return lab.plan_by_group(annual_plans_dict, key)

    @api.post("/lab/group-view")
    async def lab_group_view(request: Request):
        bad = _annual_auth(request)
        if bad:
            return bad
        plan = _lab_group_plan(await _annual_json(request) or {})
        if not plan:
            return JSONResponse({"error": "invalid"}, status_code=404)
        plan = await _lab_refresh(plan)
        now = _time_module.time()
        nxt = lab.next_grant(plan, now)
        return JSONResponse({"ok": True, "plan_name": lab.LAB_PRODUCTS.get(plan.get("product"), {}).get("name", "Lab"),
                             "available": lab.available(_annual_store(), plan, paper_token_claims_dict, now),
                             "state": lab.plan_state(plan, now), "next_grant": lab.date_label(nxt) if nxt else ""})

    @api.post("/lab/member-claim")
    async def lab_member_claim(request: Request):
        bad = _annual_auth(request)
        if bad:
            return bad
        plan = _lab_group_plan(await _annual_json(request) or {})
        if not plan:
            return JSONResponse({"error": "invalid"}, status_code=404)
        now = _time_module.time()
        if lab.plan_state(plan, now) not in ("active", "cancelling"):
            return JSONResponse({"error": "plan_over"}, status_code=410)
        tok = lab.member_claim(_annual_store(), plan, now)
        if not tok:
            nxt = lab.next_grant(plan, now)
            return JSONResponse({"error": "none_left", "next_grant": lab.date_label(nxt) if nxt else ""}, status_code=409)
        return JSONResponse({"start_url": lab.start_url(tok)})

    @api.post("/paper-review/revoke-order")
    async def paper_review_revoke_order(request: Request):
        """A refund or dispute on a one-time order (single review, pack, Publication Pack)."""
        bad = _annual_auth(request)
        if bad:
            return bad
        data = await _annual_json(request) or {}
        sid, reason = data.get("session_id"), data.get("reason")
        if not isinstance(sid, str) or not sid or len(sid) > 200 or reason not in ("refund", "dispute"):
            return JSONResponse({"error": "bad_request"}, status_code=400)
        dispute = data.get("dispute_id") if isinstance(data.get("dispute_id"), str) else ""
        res = lab.revoke_order(_annual_store(), sid, reason, _time_module.time(), dispute)
        return JSONResponse({"ok": res["ok"], "reason": res["reason"]})

    @api.post("/paper-review/restore-order")
    async def paper_review_restore_order(request: Request):
        bad = _annual_auth(request)
        if bad:
            return bad
        data = await _annual_json(request) or {}
        sid = data.get("session_id")
        dispute = data.get("dispute_id") if isinstance(data.get("dispute_id"), str) else ""
        if not isinstance(sid, str) or not sid or len(sid) > 200:
            return JSONResponse({"error": "bad_request"}, status_code=400)
        res = lab.restore_order(_annual_store(), sid, dispute, _time_module.time())
        return JSONResponse({"ok": res["ok"], "reason": res["reason"], "restored": bool(res.get("restored"))})

    def _lifecycle_unsubscribe_token(email: str) -> str:
        """Namespaced so lifecycle-unsubscribe tokens can't be replayed
        against the digest's own unsubscribe link (or vice versa), while
        still reusing SUBSCRIBE_SECRET instead of minting a new secret."""
        import hashlib as _hashlib
        import hmac as _hmac_local
        secret = os.environ.get("SUBSCRIBE_SECRET", "")
        return _hmac_local.new(
            secret.encode(), f"lifecycle:{_email_key(email)}".encode(), _hashlib.sha256
        ).hexdigest()

    def _lifecycle_unsubscribe_url(email: str) -> str:
        token = _lifecycle_unsubscribe_token(email)
        from urllib.parse import quote as _quote
        return (
            "https://purplelink.llc/paper-review/lifecycle/unsubscribe"
            f"?email={_quote(_email_key(email))}&token={token}"
        )

    def _lifecycle_page(title: str, heading: str, body_html: str, status: int = 200) -> "HTMLResponse":
        from fastapi.responses import HTMLResponse
        html = f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>{title} | Purplelink LLC</title>
    <link rel="icon" href="/assets/purplelink-logo.png" type="image/png">
    <meta name="theme-color" content="#19141d">
    <link rel="stylesheet" href="/styles.css">
    <script src="/site.js" defer></script>
  </head>
  <body>
    <a class="skip-link" href="#main-content">Skip to content</a>
    <header class="topbar">
      <a class="brand" href="/" aria-label="Purplelink home">
        <img src="/assets/purplelink-mark.svg" alt="" width="30" height="30">
        <span>Purplelink</span>
      </a>
      <nav aria-label="Primary navigation">
        <a href="/products/">Products</a>
        <a href="/tools/">Tools</a>
        <a href="/guides/">Guides</a>
        <a href="/about/">About</a>
      </nav>
    </header>
    <div id="main-content" class="post-hero">
      <h1>{heading}</h1>
      {body_html}
    </div>
    <footer class="footer">
      <div class="footer-grid">
        <div class="footer-about">
          <a class="footer-brand" href="/">
            <img src="/assets/purplelink-mark.svg" alt="" width="26" height="26">
            <span>Purplelink LLC</span>
          </a>
          <p class="footer-blurb">Apps and tools made by a one-person studio in Atlanta, Georgia.</p>
          <a class="footer-mail" href="mailto:ben@purplelink.llc">ben@purplelink.llc</a>
        </div>
        <nav class="footer-col" aria-label="Products">
          <p class="footer-head">Products</p>
          <ul>
            <li><a href="/moderntex/">ModernTex</a></li>
            <li><a href="/vitae/">Vitae</a></li>
            <li><a href="/tools/paper-review/">Paper Review</a></li>
            <li><a href="/scholar-utility-belt/">Scholar Utility Belt</a></li>
            <li><a href="/globepin/">GlobePin</a></li>
            <li><a href="/haea/">haea</a></li>
            <li><a href="/kits/">Kits</a></li>
            <li><a href="/products/">All products</a></li>
          </ul>
        </nav>
        <nav class="footer-col" aria-label="Free tools">
          <p class="footer-head">Free tools</p>
          <ul>
            <li><a href="/tools/latex-to-pdf/">LaTeX to PDF</a></li>
            <li><a href="/tools/bib-validator/">BibTeX Validator</a></li>
            <li><a href="/tools/citation-generator/">Citation Generator</a></li>
            <li><a href="/tools/latex-diff/">LaTeX Diff</a></li>
            <li><a href="/tools/word-counter/">Word Counter</a></li>
            <li><a href="/tools/">All tools</a></li>
          </ul>
        </nav>
        <nav class="footer-col" aria-label="Learn">
          <p class="footer-head">Learn</p>
          <ul>
            <li><a href="/guides/">Guides</a></li>
            <li><a href="/format/">Reference formats</a></li>
            <li><a href="/blog/">Blog</a></li>
            <li><a href="/blog/digest/">Daily Digest</a></li>
            <li><a href="/changelog/">Changelog</a></li>
          </ul>
        </nav>
        <nav class="footer-col" aria-label="Company">
          <p class="footer-head">Company</p>
          <ul>
            <li><a href="/about/">About</a></li>
            <li><a href="/press/">Press</a></li>
            <li><a href="/contact/">Contact</a></li>
            <li><a href="/privacy/">Privacy</a></li>
            <li><a href="/terms/">Terms</a></li>
            <li><a href="/recover/">Find a purchase</a></li>
            <li><a href="/labs/">For labs</a></li>
          </ul>
        </nav>
      </div>
      <div class="footer-bottom">
        <span>&copy; 2026 Purplelink LLC</span>
        <span class="footer-loc">Atlanta, Georgia · Est. 2026</span>
      </div>
    </footer>
  </body>
</html>"""
        return HTMLResponse(html, status_code=status)

    @api.post("/lifecycle/register")
    async def lifecycle_register(request: Request):
        """Internal webhook target: seed the follow-up email sequence for a
        purchase that is delivered outside this backend (today, ModernTex,
        whose download and license key the Netlify webhook sends itself).

        Payload: { session_id, email, product }. Header-authenticated with
        the same secret as register-token. Idempotent: a second call for the
        same session leaves the existing entry alone, and an address that
        unsubscribed is not re-added.
        """
        provided = request.headers.get("x-webhook-secret", "")
        expected = os.environ.get("BACKEND_WEBHOOK_SECRET", "")
        if not expected:
            return JSONResponse(
                {"error": "misconfigured", "detail": "backend secret not set"},
                status_code=500,
            )
        import hmac as _hmac
        if not _hmac.compare_digest(provided, expected):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        try:
            payload = await request.json()
        except Exception:
            return JSONResponse({"error": "invalid_json"}, status_code=400)

        session_id = str((payload or {}).get("session_id", "")).strip()
        email = str((payload or {}).get("email", "")).strip()
        product = str((payload or {}).get("product", "")).strip()
        if not session_id or not email or "@" not in email:
            return JSONResponse({"error": "missing_fields"}, status_code=400)
        if product not in LIFECYCLE_STAGES_BY_PRODUCT or product == "paper-review" or product in NON_PURCHASE_LIFECYCLE_PRODUCTS:
            # Paper Review entries are seeded by register-token itself.
            return JSONResponse({"error": "unknown_product", "product": product}, status_code=400)
        if product == "moderntex":
            # A buyer who signed up for trial emails gets no more of them.
            trial_key = _trial_lifecycle_key(email)
            trial = customer_lifecycle_dict.get(trial_key)
            if isinstance(trial, dict) and trial.get("last_stage_sent") != TRIAL_LIFECYCLE_STAGES[-1][0]:
                trial["last_stage_sent"] = TRIAL_LIFECYCLE_STAGES[-1][0]
                trial["converted_at"] = _time_module.time()
                customer_lifecycle_dict[trial_key] = trial
        if lifecycle_optout_dict.get(_email_key(email)):
            return {"status": "opted_out"}
        if product == "moderntex":
            customer_lifecycle_dict[_owner_marker_key(email)] = _owner_marker(email, _time_module.time())
        if customer_lifecycle_dict.get(session_id):
            return {"status": "exists"}
        customer_lifecycle_dict[session_id] = {
            "email": email,
            "product": product,
            "manuscript_title": "",
            "purchased_at": _time_module.time(),
            "last_stage_sent": None,
            "last_sent_at": None,
        }
        return {"status": "registered"}

    @api.get("/lifecycle/stats")
    async def lifecycle_stats(request: Request):
        """Owner-only counts for the follow-up emails, read by sales.mjs for
        the traffic dashboard. Header-authenticated like register-token.
        Counts only; no addresses leave this endpoint."""
        provided = request.headers.get("x-webhook-secret", "")
        expected = os.environ.get("BACKEND_WEBHOOK_SECRET", "")
        import hmac as _hmac
        if not expected or not _hmac.compare_digest(provided, expected):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        summary = lifecycle_summary(list(customer_lifecycle_dict.items()),
                                    sum(1 for _ in lifecycle_optout_dict.items()))
        summary["feedback"] = feedback_summary(list(feedback_dict.items()))
        return summary

    @api.post("/feedback")
    async def feedback_submit(request: Request):
        """Public: a rating from the feedback page, then optionally a comment.

        Payload: { rating, product, comment, quote_ok, name, field, id, s, k,
        token, website }. The first call (no id) stores the rating and
        returns an id; a later call with that id adds or changes the comment.
        `s`/`k` (a purchase's session id and its signature, from the email
        link) or `token` (a Paper Review token, from the status page) mark
        the feedback as coming from a buyer; neither is stored.
        """
        if not await _enforce_rate_limit_async(request, "feedback"):
            return JSONResponse({"error": "rate_limited"}, status_code=429)
        try:
            payload = await _read_json_capped(request)
        except Exception:
            return JSONResponse({"error": "invalid_json"}, status_code=400)
        payload = payload if isinstance(payload, dict) else {}
        if payload.get("website"):
            return {"status": "ok", "id": ""}
        rating = str(payload.get("rating", ""))
        if rating not in FEEDBACK_RATINGS:
            return JSONResponse({"error": "invalid_rating"}, status_code=400)
        product = str(payload.get("product", "other"))
        if product not in FEEDBACK_PRODUCTS:
            product = "other"

        import hmac as _hmac
        import secrets as _secrets
        fid = str(payload.get("id", ""))[:40]
        entry = feedback_dict.get(fid) if fid else None
        if not isinstance(entry, dict):
            verified = False
            s_id, sig = str(payload.get("s", ""))[:200], str(payload.get("k", ""))[:64]
            if s_id and sig and os.environ.get("SUBSCRIBE_SECRET"):
                verified = _hmac.compare_digest(sig, _feedback_signature(s_id))
            token = str(payload.get("token", ""))[:200]
            if not verified and token:
                try:
                    verified = paper_token_index_dict.get(token) is not None
                except Exception:
                    verified = False
            fid = _secrets.token_hex(12)
            entry = {"at": _time_module.time(), "product": product, "verified": verified}
        entry["rating"] = rating
        entry["comment"] = str(payload.get("comment", "") or "").strip()[:2000]
        entry["quote_ok"] = bool(payload.get("quote_ok")) and bool(entry["comment"])
        entry["name"] = _clean_feedback_text(payload.get("name"), 60)
        entry["field"] = _clean_feedback_text(payload.get("field"), 80)
        feedback_dict[fid] = entry
        return {"status": "ok", "id": fid}

    @api.get("/feedback/list")
    async def feedback_list(request: Request):
        """Owner-only: every feedback entry, newest first."""
        provided = request.headers.get("x-webhook-secret", "")
        expected = os.environ.get("BACKEND_WEBHOOK_SECRET", "")
        import hmac as _hmac
        if not expected or not _hmac.compare_digest(provided, expected):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        rows = [e for _k, e in feedback_dict.items() if isinstance(e, dict)]
        rows.sort(key=lambda e: e.get("at", 0), reverse=True)
        return {"feedback": rows}

    @api.post("/lifecycle/trial")
    async def lifecycle_trial_signup(request: Request):
        """Public: someone downloading the ModernTex trial asks for a setup
        email and a reminder before the trial ends.

        Payload: { email, website }. `website` is a honeypot that people never
        fill. The response is the same whether or not the address was new,
        opted out, or already a buyer, so it reveals nothing about an address.
        The setup email is sent now; the sweep sends the other two.
        """
        if not await _enforce_rate_limit_async(request, "trial-signup"):
            return JSONResponse({"error": "rate_limited"}, status_code=429)
        try:
            payload = await _read_json_capped(request)
        except Exception:
            return JSONResponse({"error": "invalid_json"}, status_code=400)
        email = str((payload or {}).get("email", "")).strip()[:254]
        if (payload or {}).get("website"):
            return {"status": "ok"}
        from latextools import delivery as _delivery
        if not _delivery._is_valid_email(email):
            return JSONResponse({"error": "invalid_email"}, status_code=400)

        key = _trial_lifecycle_key(email)
        if lifecycle_optout_dict.get(_email_key(email)) or customer_lifecycle_dict.get(key):
            return {"status": "ok"}
        if customer_lifecycle_dict.get(_OWNER_READY_KEY):
            if customer_lifecycle_dict.get(_owner_marker_key(email)):
                return {"status": "ok"}  # already owns ModernTex
        else:
            # The sweep has not built the owner markers yet: ask the long way, as before.
            lowered = email.lower()
            for _sid, other in list(customer_lifecycle_dict.items()):
                if (isinstance(other, dict) and other.get("product") == "moderntex"
                        and (other.get("email") or "").strip().lower() == lowered):
                    return {"status": "ok"}  # already owns ModernTex

        now = _time_module.time()
        entry = {
            "email": email,
            "product": "moderntex-trial",
            "manuscript_title": "",
            "purchased_at": now,  # sign-up time; drives the stage schedule
            "last_stage_sent": None,
            "last_sent_at": None,
        }
        customer_lifecycle_dict[key] = entry

        import hashlib as _hashlib
        import hmac as _hmac_local
        from urllib.parse import quote as _quote
        import httpx
        token = _hmac_local.new(
            os.environ.get("SUBSCRIBE_SECRET", "").encode(),
            f"lifecycle:{_email_key(email)}".encode(), _hashlib.sha256,
        ).hexdigest()
        unsubscribe_url = (
            "https://purplelink.llc/paper-review/lifecycle/unsubscribe"
            f"?email={_quote(_email_key(email))}&token={token}"
        )
        async with httpx.AsyncClient(timeout=10.0) as client:
            result = await _delivery.send_email(
                client,
                to=email,
                subject=LIFECYCLE_SUBJECTS["trial_setup"],
                html=_delivery.html_lifecycle_trial_setup(unsubscribe_url=unsubscribe_url),
                tags=[{"name": "lifecycle_stage", "value": "trial_setup"}],
                from_name="Purplelink",
            )
        if result.get("status") == "ok":
            entry["last_stage_sent"] = "trial_setup"
            entry["last_sent_at"] = now
            customer_lifecycle_dict[key] = entry
        # Otherwise the daily sweep sends the setup email on its next run.
        return {"status": "ok"}

    @api.post("/lifecycle/deadline")
    async def lifecycle_deadline_signup(request: Request):
        """Public: someone on the submission checklist asks for one email a
        week before their deadline.

        Payload: { email, deadline: "YYYY-MM-DD", venue, website }. `website`
        is a honeypot. Nothing is sent now; the daily sweep sends the one
        email when it is due. A second sign-up from the same address replaces
        the first, so an address has at most one reminder waiting. Answers
        the same way for opted-out and new addresses.
        """
        if not await _enforce_rate_limit_async(request, "deadline-signup"):
            return JSONResponse({"error": "rate_limited"}, status_code=429)
        try:
            payload = await _read_json_capped(request)
        except Exception:
            return JSONResponse({"error": "invalid_json"}, status_code=400)
        payload = payload if isinstance(payload, dict) else {}
        email = str(payload.get("email", "")).strip()[:254]
        if payload.get("website"):
            return {"status": "ok"}
        from latextools import delivery as _delivery
        if not _delivery._is_valid_email(email):
            return JSONResponse({"error": "invalid_email"}, status_code=400)
        entry, error = _deadline_entry(email, payload.get("deadline", ""),
                                       payload.get("venue", ""), _time_module.time(),
                                       str(payload.get("kind", "submission")))
        if error:
            return JSONResponse({"error": error}, status_code=400)
        if lifecycle_optout_dict.get(_email_key(email)):
            return {"status": "ok"}
        customer_lifecycle_dict[_deadline_lifecycle_key(email)] = entry
        return {"status": "ok"}

    @api.get("/paper-review/lifecycle/unsubscribe")
    async def paper_review_lifecycle_unsubscribe(request: Request):
        """One-click unsubscribe for lifecycle purchase emails. Mirrors
        netlify/functions/unsubscribe.mjs's HMAC pattern but writes to
        lifecycle_optout_dict (a Modal Dict) instead of Netlify Blobs, so
        the write and the cron read that respects it live on one system."""
        raw_email = (request.query_params.get("email") or "").strip()
        email = _email_key(raw_email)
        token = request.query_params.get("token") or ""

        if not email or not token or not os.environ.get("SUBSCRIBE_SECRET"):
            return _lifecycle_page(
                "Invalid link", "Invalid link",
                "<p>This unsubscribe link is missing required parameters.</p>",
                status=400,
            )

        import hmac as _hmac_local
        expected = _lifecycle_unsubscribe_token(email)
        # Links sent before addresses were normalised were signed over the
        # address exactly as Stripe stored it; accept those too.
        import hashlib as _hashlib_legacy
        legacy = _hmac_local.new(
            os.environ.get("SUBSCRIBE_SECRET", "").encode(),
            f"lifecycle:{raw_email}".encode(), _hashlib_legacy.sha256,
        ).hexdigest()
        if not (_hmac_local.compare_digest(token, expected) or _hmac_local.compare_digest(token, legacy)):
            return _lifecycle_page(
                "Invalid link", "Invalid link",
                "<p>This unsubscribe link is not valid. It may have been altered.</p>",
                status=400,
            )

        lifecycle_optout_dict[email] = True
        import html as _html_module
        return _lifecycle_page(
            "Unsubscribed", "Unsubscribed",
            "<p class=\"post-lede\">You've been unsubscribed from Purplelink's "
            f"follow-up emails. No more will be sent to {_html_module.escape(email)}.</p>",
        )

    def _already_used_409(token: str = "", error: str = "already_used") -> JSONResponse:
        """409 for a token that already started a review. Carries the status
        page link and a plain sentence so the upload page can send the
        customer there instead of showing a bare code."""
        from urllib.parse import quote as _q
        body = {
            "error": error,
            "detail": "A review was already started with this link. Open its status page to follow it or read the report.",
        }
        if error == "all_used" and not token:
            body["detail"] = "Every review in this pack has been started. Open the status link we emailed for each one."
        if token and isinstance(token, str) and len(token) <= 200:
            body["status_url"] = f"/tools/paper-review/status/?token={_q(token, safe='')}"
        return JSONResponse(body, status_code=409)

    @api.post("/paper-review/redeem-session")
    async def paper_review_redeem_session(request: Request):
        """Exchange a Stripe session_id (or an already-issued job token) for
        the job token(s).

        By session_id: returns the first unconsumed token for single-purchase
        products, or the full list for volume packs. By token: returns that
        token only. Marks the session as redeemed.

        Volume-pack buyers who saved a token from a previous redemption (the
        "Use this token" link on the pack success page) can also look their
        entry up by that token directly, without re-supplying the original
        Stripe session_id — the token itself is already an unguessable,
        payment-gated credential (see /paper-review/submit, which accepts
        it directly), so trusting it here for lookup only is no weaker.
        """
        _now = datetime.datetime.utcnow()
        _ip = _client_ip(request)
        _hour = _now.strftime("%Y-%m-%dT%H")
        _day = _now.strftime("%Y-%m-%d")
        _to_next_hour = 3600 - (_now.minute * 60 + _now.second)
        _to_next_day = 86400 - (_now.hour * 3600 + _now.minute * 60 + _now.second)

        def _rate_limited(retry_after: int) -> JSONResponse:
            retry_after = max(1, int(retry_after))
            return JSONResponse(
                {"error": "rate_limited", "retry_after": retry_after},
                status_code=429,
                headers={"Retry-After": str(retry_after)},
            )

        def _miss(body: dict, status: int) -> JSONResponse:
            # Found no order: count it against the miss limits first.
            hit = core.check_limits_and_increment(rate_dict, [
                (core.rate_limit_key(_ip, _hour, bucket="redeem-miss-hour"), REDEEM_MISSES_PER_HOUR),
                (core.rate_limit_key(_ip, _day, bucket="redeem-miss-day"), REDEEM_MISSES_PER_DAY),
            ])
            if hit is not None:
                return _rate_limited(_to_next_hour if hit == 0 else _to_next_day)
            return JSONResponse(body, status_code=status)

        _ok, _ = await _rate_check(
            core.check_and_increment,
            rate_dict,
            core.rate_limit_key(_ip, _hour, bucket="redeem-lookup-hour"),
            REDEEM_LOOKUPS_PER_HOUR,
        )
        if not _ok:
            return _rate_limited(_to_next_hour)
        try:
            payload = await _read_json_capped(request)
        except Exception:
            return _miss({"error": "invalid_json"}, 400)
        session_id = (payload or {}).get("session_id", "")
        token_lookup = (payload or {}).get("token", "")

        if session_id and isinstance(session_id, str) and len(session_id) <= 200:
            entry = paper_tokens_dict.get(session_id)
        elif token_lookup and isinstance(token_lookup, str) and len(token_lookup) <= 200:
            session_id, entry = _lookup_token(token_lookup)
        else:
            return _miss({"error": "missing_session_id"}, 400)

        if not entry or not isinstance(entry, dict):
            return _miss({"error": "pending"}, 404)
        if entry.get("plan_id") and str(entry["plan_id"]).startswith("pl_") and not token_lookup:
            session_id, entry = await _annual_current_entry(session_id, entry)
        _term_refusal = annual.term_refusal(_annual_store(), entry, _time_module.time())
        if _term_refusal:
            return JSONResponse({"error": _term_refusal}, status_code=410)
        if entry.get("expires_at", 0) and entry["expires_at"] < _time_module.time():
            # Purge on the app's own clock rather than relying on Modal
            # Dict's inactivity-based TTL, which resets on any read/write
            # to the dict (including unrelated lookups) and therefore
            # cannot be trusted to actually evict logically-expired entries.
            _expire_token_entry(session_id, entry)
            return JSONResponse({"error": "expired"}, status_code=410)
        if token_lookup and token_lookup in (entry.get("consumed_tokens") or []):
            return _already_used_409(token_lookup)

        tokens: list[str] = entry.get("tokens") or []
        consumed = set(entry.get("consumed_tokens") or [])
        unused = [t for t in tokens if t not in consumed]
        _want_groups = bool((payload or {}).get("want_groups")) and bool(entry.get("pack_siblings")) and not token_lookup
        if _want_groups:
            # Publication Pack success page: the three start links (also when the root's own token is used).
            return JSONResponse({
                "groups": lab.pack_groups(_annual_store(), session_id, entry),
                "product": entry.get("product_key", lab.PUBLICATION_PACK),
                "status": "ok",
            })
        if not unused:
            resp = _already_used_409(tokens[0] if len(tokens) == 1 else "", error="all_used")
            return resp

        if not entry.get("redeemed"):
            entry["redeemed"] = True
            paper_tokens_dict[session_id] = entry

        product_key = entry.get("product_key", "paper-review-standard")
        product_cfg = entry.get("product_cfg") or PAID_PRODUCTS.get(product_key, {})

        _lab_fields = {}
        _lab_tokens = tokens
        _lab_unused = unused
        _lab_first = unused[0]
        if entry.get("lab_plan"):
            _lab_fields = {
                "lab_plan": True,
                "plan_name": lab.LAB_PRODUCTS.get(product_key, {}).get("name", "Lab"),
                "valid_until": lab.date_label(entry.get("term_ends_at") or 0),
            }
        if token_lookup and token_lookup in tokens:
            # Looked up by one token: that token only, never the rest of the order.
            _lab_tokens, _lab_unused, _lab_first = [token_lookup], [token_lookup], token_lookup

        return JSONResponse({
            **_lab_fields,
            "token": _lab_first,
            "tokens": _lab_tokens,      # full list (for volume packs)
            "unused_tokens": _lab_unused,
            "product": product_key,
            "category": product_cfg.get("category", "paper-review"),
            "tier": product_cfg.get("tier", "standard"),
            "bundled_anonymity": product_cfg.get("bundled_anonymity", False),
            "bundled_journal": product_cfg.get("bundled_journal", False),
            "qty": product_cfg.get("qty", 1),
            "status": "ok",
        })

    def _expire_token_entry(session_id: str, entry: dict) -> None:
        """Actively purge a logically-expired token entry.

        modal.Dict has its own inactivity-based eviction (~7 days since the
        *store* was last touched), which is independent of and cannot be
        relied on to match our application-level `expires_at` field —
        unrelated reads (e.g. `_lookup_token`'s fallback scan) keep expired
        entries alive indefinitely, and idle entries with no traffic could
        theoretically be evicted before `expires_at` even without ever being
        marked expired here. We never rely on Modal's TTL for correctness;
        this makes deletion of expired entries deterministic instead.
        """
        try:
            for _tok in (entry.get("tokens") or []):
                try:
                    del paper_token_index_dict[_tok]
                except Exception:
                    pass
            del paper_tokens_dict[session_id]
        except Exception:
            pass

    def _lookup_token(token: str):
        """Find the tokens entry containing this token. Returns
        (session_id, entry) or (None, None). For volume packs the entry
        contains many tokens — we still return the same entry.

        Uses the token->session_id reverse index (paper_token_index_dict)
        for an O(1) lookup. Falls back to a full linear scan of
        paper_tokens_dict only for entries registered before the index
        existed (or if the index is otherwise missing an entry), so older
        in-flight sessions keep working during rollout.

        Does NOT purge logically-expired entries itself — it still returns
        them so callers can tell "expired" (410) apart from "never existed"
        (404), matching the existing API contract. Callers that already
        check `expires_at` are responsible for calling `_expire_token_entry`
        once they've made that determination (see submit / redeem-session).
        """
        if not token or not isinstance(token, str) or len(token) > 200:
            return None, None

        session_id = paper_token_index_dict.get(token)
        if session_id:
            entry = paper_tokens_dict.get(session_id)
            if isinstance(entry, dict) and token in (entry.get("tokens") or []):
                return session_id, entry

        # Fallback: pre-index entries or a stale/missing index record.
        for session_id, entry in list(paper_tokens_dict.items()):
            if not isinstance(entry, dict):
                continue
            if token in (entry.get("tokens") or []):
                # Backfill the index so subsequent lookups are O(1).
                paper_token_index_dict[token] = session_id
                return session_id, entry
        return None, None

    def _claim_token(token: str) -> bool:
        """Atomically claim a token for a single in-flight submission.

        Backed by Modal Dict's compare-and-set `put(..., skip_if_exists=True)`,
        which is atomic server-side. Returns True iff this call is the one
        that created the claim (i.e. won the race); returns False if some
        other concurrent request already holds it. Callers MUST check the
        return value and bail out (without spawning a pipeline job) on False
        — this is what prevents N concurrent requests for the same token
        from all passing the "already_used" check and all spawning billable
        pipeline runs.
        """
        return paper_token_claims_dict.put(token, _time_module.time(), skip_if_exists=True)

    def _consume_token(token: str, session_id: str, entry: dict) -> None:
        """Mark a single token within a session entry as consumed.

        This only updates the (eventually-consistent, non-atomic) bookkeeping
        used for UI/status purposes. Billing-critical exclusivity is enforced
        separately by `_claim_token`, which callers must invoke first.

        Volume packs share one `entry` dict across all their tokens, so two
        concurrent submissions for different tokens in the same pack can each
        read the entry before the other's write lands. To avoid a last-write-
        wins overwrite that silently drops the other request's consumed-token
        bookkeeping, re-fetch the freshest copy of the entry from the dict
        immediately before writing and union the consumed-token sets instead
        of blindly replacing with the (possibly stale) `entry` passed in.
        """
        latest = paper_tokens_dict.get(session_id)
        base = latest if isinstance(latest, dict) else entry
        consumed = set(base.get("consumed_tokens") or [])
        consumed |= set(entry.get("consumed_tokens") or [])
        consumed.add(token)
        base["consumed_tokens"] = list(consumed)
        base["last_consumed_at"] = _time_module.time()
        paper_tokens_dict[session_id] = base
        # A job that failed at once can have added its replacement between the read and the write above.
        replacement = paper_token_claims_dict.get("reissue:" + token)
        if replacement and replacement not in (base.get("tokens") or []):
            _reissue_token_on_failure(token)

    @api.post("/paper-review/submit")
    async def paper_review_submit(
        request: Request,
        token: str = Form(...),
        file: UploadFile = File(...),
        domain: str = Form("general"),
        journal_key: str = Form(""),
        anonymity_check: str = Form("false"),
        email: str = Form(""),
        remind_weeks: str = Form(""),
    ):
        """Validate the token + PDF and spawn the Paper Review pipeline.

        The tier / bundled options are inferred from the token's product
        config (set at register-token time based on which Stripe price the
        customer paid). The submit form can additionally request an
        anonymity scan on its own, supply a journal_key for compliance, or
        provide an email for completion notification.
        """
        if not await _enforce_rate_limit_async(request, "paper-review"):
            return JSONResponse({"error": "rate_limited"}, status_code=429)
        if _too_large(request, core.MAX_PAPER_UPLOAD_BYTES):
            return JSONResponse(
                {"error": "invalid", "detail": "File is too large (max 20 MB)."},
                status_code=400,
            )

        session_id, entry = _lookup_token(token)
        if entry is None:
            return JSONResponse({"error": "unknown_token"}, status_code=404)
        if token in (entry.get("consumed_tokens") or []):
            return _already_used_409(token)
        _term_refusal = annual.term_refusal(_annual_store(), entry, _time_module.time())
        if _term_refusal:
            return JSONResponse({"error": _term_refusal}, status_code=410)
        if entry.get("expires_at", 0) and entry["expires_at"] < _time_module.time():
            # Purge on the app's own clock rather than relying on Modal
            # Dict's inactivity-based TTL (see _expire_token_entry).
            _expire_token_entry(session_id, entry)
            return JSONResponse({"error": "expired"}, status_code=410)

        product_cfg = entry.get("product_cfg") or {}
        if product_cfg.get("category") != "paper-review":
            return JSONResponse(
                {"error": "wrong_product",
                 "detail": "This token is for a different product."},
                status_code=400,
            )

        # Atomically claim the token before doing any expensive work. This
        # closes the check-then-act race: only one concurrent request for
        # the same token can win this CAS, so only one pipeline run is ever
        # spawned per token, no matter how many requests race in.
        if not _claim_token(token):
            return _already_used_409(token)

        async def _reject(detail: str, status_code: int = 400, error: str = "invalid"):
            """Release the claim taken above before refusing the upload, so a customer
            who chose the wrong file can try again with the right one."""
            try:
                await paper_token_claims_dict.pop.aio(token)
            except Exception:
                logger.exception("could not release the claim for token=%s", token[:12])
            return JSONResponse({"error": error, "detail": detail}, status_code=status_code)

        try:
            data = await _read_capped(file, core.MAX_PAPER_UPLOAD_BYTES)
        except _UploadTooLarge:
            return await _reject("File is too large (max 20 MB).")
        try:
            kind = core.validate_manuscript_upload(file.filename or "", len(data))
        except core.ValidationError as e:
            return await _reject(str(e))
        source_note = ""
        if kind == "pdf":
            if not data.startswith(b"%PDF-"):
                return await _reject("File is not a valid PDF.")
        else:
            from latextools import docx_to_pdf as _d2p
            try:
                converted = await run_in_threadpool(_d2p.convert, data)
            except _d2p.DocxError as e:
                return await _reject(str(e), 422, "convert")
            except Exception:
                logger.exception("docx conversion crashed for token=%s", token[:12])
                return await _reject(
                    "That Word file could not be converted. Export it to PDF from Word and upload the PDF.",
                    422, "convert",
                )
            data = converted.pdf
            source_note = converted.note

        if domain not in (
            "general", "machine_learning", "biomedicine",
            "psychology_social", "chemistry_materials",
            "nca",  # AI-SCoRe: SCoRe checklist evaluation for NCA studies
        ):
            domain = "general"

        # Tier comes from the product config (set at purchase time).
        tier = product_cfg.get("tier", "standard")
        do_anonymity = (
            anonymity_check == "true" or bool(product_cfg.get("bundled_anonymity"))
        )
        chosen_journal = ""
        if product_cfg.get("bundled_journal"):
            from latextools import journals as _jnl
            if journal_key and journal_key in _jnl.JOURNAL_SPECS:
                chosen_journal = journal_key

        # The finished report is emailed as an attachment. It goes to the
        # address typed on the upload form or, when that is blank, to the
        # address on the Stripe receipt for this purchase, so every buyer
        # holds a copy that outlives the 30-minute online window.
        def _usable_email(addr) -> str:
            return addr if isinstance(addr, str) and "@" in addr and len(addr) <= 254 else ""
        # A pack is bought by one person and its tokens are handed to others
        # (a PI and their students), so a pack token never falls back to the
        # buyer's address: the uploader's report would reach someone they did
        # not send it to. Pack uploads are emailed only to an address typed here.
        _pack_cfg = entry.get("product_cfg") or PAID_PRODUCTS.get(entry.get("product_key", ""), {})
        # A replacement token (attempt 2 or later) does not turn a single purchase into a pack.
        _attempts = entry.get("attempts") or {}
        _is_pack = int(_pack_cfg.get("qty", 1) or 1) > 1 \
            or sum(1 for t in entry.get("tokens") or [] if int(_attempts.get(t, 1)) == 1) > 1
        _deliver_to = _usable_email(email.strip() if isinstance(email, str) else "") \
            or ("" if _is_pack else _usable_email(entry.get("email")))

        # Initialise the jobs_dict entry so the UI can poll immediately.
        # Uses the async Modal client (.put.aio / .spawn.aio) — calling the
        # blocking equivalents from inside this async handler silently drops
        # the write/spawn under load (confirmed via live testing: real
        # customer submissions never actually enqueued the pipeline, leaving
        # them stuck on "unknown_token" with no job ever created).
        await paper_jobs_dict.put.aio(token, {
            "status": "queued",
            "stage": "queued",
            "progress_pct": 0,
            "started_at": _time_module.time(),
            "finished_at": None,
            "error": None,
            "result_md": None,
            "result_pdf_b64": None,
            "annotated_pdf_b64": None,
            "layer_status": {},
            "tier": tier,
            "product": "paper-review",
            # Who to tell if the job never finishes. Dropped once it does; the status endpoint never returns it.
            **({"notify_email": _deliver_to} if _deliver_to else {}),
        })

        # Only mark the token consumed once the pipeline has actually been
        # handed off. If `.spawn()` itself throws (Modal control-plane
        # error, container pool exhausted, serialization failure, etc.),
        # release the claim so the token is still redeemable and report a
        # 500 instead of silently burning the customer's paid credit on a
        # job that never started.
        # Lab plan batches: the follow-up links (revision review, response draft) are fixed by the batch's original
        # token, so they are known before the spawn and go into the report email. Only lab entries pass this kwarg.
        _lab_spawn_kw = {}
        if entry.get("lab_plan"):
            try:
                _fu_links = lab.followup_links(lab.followup_keys(lab.followup_root(entry, token)))
                if _fu_links:
                    _lab_spawn_kw["followups"] = _fu_links
            except Exception:
                logger.exception("lab follow-up links failed for token=%s", token[:12])
        try:
            await paper_review_pipeline.spawn.aio(
                token, data, domain,
                tier=tier,
                journal_key=chosen_journal,
                anonymity_check=do_anonymity,
                deliver_email=_deliver_to,
                source_note=source_note,
                upgrade_offers=_upgrade_offers_for(entry, bool(chosen_journal)),
                **_lab_spawn_kw,
            )
        except Exception:
            logger.exception("paper_review_pipeline.spawn failed for token=%s", token[:12])
            try:
                await paper_jobs_dict.pop.aio(token)
            except Exception:
                pass
            try:
                await paper_token_claims_dict.pop.aio(token)
            except Exception:
                pass
            return JSONResponse(
                {"error": "spawn_failed", "detail": "Could not start the review. Your token has not been used — please try again."},
                status_code=500,
            )

        _consume_token(token, session_id, entry)

        if entry.get("lab_plan"):
            # Create the follow-up entries the report email links to. Never fails the submission.
            try:
                _lab_plan_rec = annual_plans_dict.get(entry.get("plan_id"))
                if isinstance(_lab_plan_rec, dict):
                    lab.mint_followups(_annual_store(), _lab_plan_rec, entry, token, _gen_token, _time_module.time())
            except Exception:
                logger.exception("lab follow-up mint failed for token=%s", token[:12])

        # Optional: "when do you expect a decision?" on the upload page. One
        # email then, about the tools for answering reviewers. Never fails
        # the submission.
        if isinstance(remind_weeks, str) and remind_weeks in ("4", "8", "12"):
            try:
                _schedule_decision_reminder(session_id, int(remind_weeks))
            except Exception:
                logger.warning("decision reminder not scheduled for session %s", session_id[:12])

        return JSONResponse({
            "token": token,
            "tier": tier,
            "anonymity_check": do_anonymity,
            "journal_key": chosen_journal,
            "status_url": f"/paper-review/status?token={token}",
        })

    # --- AI-SCoRe (NCA) dedicated endpoint -------------------------------------
    # Thin alias over the review pipeline's `nca` domain. Reuses all token / billing /
    # job-status plumbing; the only difference is the domain is fixed to AI-SCoRe.
    #
    # There is no dedicated 'aiscore' product category today — AI-SCoRe is sold
    # as part of the paper-review catalog (same tokens, same tiers), so a
    # 'paper-review' token is the only category this endpoint accepts. This
    # gate is enforced here (not just inside paper_review_submit's own check)
    # so the category this endpoint is willing to accept is explicit and
    # doesn't silently widen if paper_review_submit's own gate is ever relaxed
    # or a new adjacent-tool category is added to PAID_PRODUCTS.
    @api.post("/score/submit")
    async def aiscore_submit(
        request: Request,
        token: str = Form(...),
        file: UploadFile = File(...),
        email: str = Form(""),
    ):
        _, entry = _lookup_token(token)
        if entry is not None:
            product_cfg = entry.get("product_cfg") or {}
            if product_cfg.get("category") != "paper-review":
                return JSONResponse(
                    {"error": "wrong_product",
                     "detail": "This token is for a different product."},
                    status_code=400,
                )
        return await paper_review_submit(
            request, token=token, file=file, domain="nca", email=email,
        )

    @api.get("/score/status")
    async def aiscore_status(request: Request, token: str):
        return await paper_review_status(request, token=token)

    @api.get("/paper-review/status")
    async def paper_review_status(request: Request, token: str):
        if not token or not isinstance(token, str) or len(token) > 200:
            return JSONResponse({"error": "invalid_token"}, status_code=400)
        entry = paper_jobs_dict.get(token)
        if not entry or not isinstance(entry, dict):
            return JSONResponse({"error": "unknown_token"}, status_code=404)

        status = entry.get("status", "running")
        if status == "done" and entry.get("result_md"):
            # Completed review. We used to atomically pop() the record on
            # the very first successful retrieval so we'd hold zero copies
            # of the review at rest. In practice that made delivery
            # non-idempotent: a dropped response (backgrounded/throttled
            # mobile tab, laptop sleep, flaky wifi eating the 200 after it
            # left the server) or a second tab polling the same token would
            # permanently lose the result even though the customer paid for
            # it and never actually received it.
            #
            # Instead: keep serving the cached result for a short retrieval
            # grace window after the first delivery, so refreshes/duplicate
            # tabs/retries within that window still get it. The record is
            # still deleted well before PAPER_JOB_TTL_SECONDS — either by
            # this handler once the grace window elapses, or by the
            # sweep_stale_paper_jobs cron as a backstop — so we don't retain
            # manuscripts indefinitely.
            now = _time_module.time()
            delivered_at = entry.get("delivered_at")
            if delivered_at is not None and (now - delivered_at) > PAPER_RESULT_GRACE_SECONDS:
                # Grace window elapsed — this is a late poll arriving well
                # after delivery. Clean up now rather than waiting for the
                # daily sweep.
                try:
                    await paper_jobs_dict.pop.aio(token, None)
                except Exception:
                    pass
                return JSONResponse({"error": "unknown_token"}, status_code=404)

            if delivered_at is None:
                # First successful retrieval — stamp it as delivered instead
                # of deleting it. Written back with .put.aio so concurrent
                # pollers (double-tab, retry) converge on the same
                # delivered_at rather than racing a get-and-delete.
                entry = {**entry, "delivered_at": now}
                try:
                    await paper_jobs_dict.put.aio(token, entry)
                except Exception:
                    logger.exception("failed to stamp delivered_at for token=%s", token[:12])
                # First view, for the funnel dashboard: stamp it on the permanent ledger record too. Best effort;
                # the report is served whatever happens here.
                try:
                    _lk = entry.get("ledger_key")
                    if _lk:
                        _rec = usage_ledger_dict.get(_lk)
                        if isinstance(_rec, dict) and not _rec.get("viewed_at"):
                            usage_ledger_dict[_lk] = {**_rec, "viewed_at": now}
                except Exception:
                    logger.exception("failed to stamp viewed_at for token=%s", token[:12])

            # Resolve the Stripe session_id server-side so the "Get invoice"
            # button on the status page can work at all. Single orders only. We deliberately
            # never put session_id in the status URL (it's a bearer
            # credential for /paper-review/redeem-session — see upload.js —
            # and would otherwise leak into browser history / Referer
            # headers), so this is the only place the frontend can get it.
            # By this point the token has already been consumed to produce
            # this very result, so returning the session_id it belongs to
            # reveals nothing the token holder doesn't already control.
            session_id_for_invoice, _status_entry = _lookup_token(token)

            payload = {
                "status": "done",
                "progress_pct": 100,
                "stage": "done",
                "product": entry.get("product", "paper-review"),
                "tier": entry.get("tier", "standard"),
                "result_md": entry.get("result_md", ""),
                "annotated_pdf_b64": entry.get("annotated_pdf_b64"),
                "result_files": entry.get("result_files"),
                "prose_scores": entry.get("prose_scores"),
                "structure_summary": entry.get("structure_summary", {}),
                "l1_summary": entry.get("l1_summary"),
                "l2_summary": entry.get("l2_summary"),
                "l3_summary": entry.get("l3_summary"),
                "compliance_result": entry.get("compliance_result"),
                "anonymity_result": entry.get("anonymity_result"),
                "deterministic_findings": entry.get("deterministic_findings"),
                "upgrade_offers": entry.get("upgrade_offers"),
                "followups": entry.get("followups"),
                # The session id of a multi-review order opens every review in it, so a link holder never receives it.
                "session_id": None if _is_multi_review(_status_entry) else session_id_for_invoice,
                "_note": "This result will be deleted from server storage shortly. Save it now.",
            }
            return JSONResponse({k: v for k, v in payload.items() if v is not None or k in ("annotated_pdf_b64",)})

        restart_url = None
        if status == "error" and entry.get("replacement_token"):
            _sid, _purchase = _lookup_token(entry["replacement_token"])
            if isinstance(_purchase, dict):
                restart_url = _restart_link(_sid, _purchase, entry["replacement_token"]) or None
                if restart_url and "?session_id=" in restart_url and _is_multi_review(_purchase):
                    restart_url = None
        return JSONResponse({
            "status": status,
            "progress_pct": entry.get("progress_pct", 0),
            "stage": entry.get("stage", "running"),
            "product": entry.get("product", "paper-review"),
            "tier": entry.get("tier", "standard"),
            "error": entry.get("error"),
            "layer_status": entry.get("layer_status", {}),
            # Set only when a post-spawn pipeline crash burned the original
            # token; a fresh, unconsumed token the customer can resubmit
            # with instead of emailing support. See _reissue_token_on_failure.
            "replacement_token": entry.get("replacement_token"),
            # The page that takes the replacement, for every product (None when no page can).
            "restart_url": restart_url,
        })

    # ------------------------------------------------------------------
    # /paper-review/preview — free check before payment. No token, no LLM,
    # no Anthropic call (this function does not even mount the Anthropic
    # secret). The PDF is parsed in memory and the answer returned; nothing
    # is written to paper_jobs_dict or any other store except the hashed-IP
    # rate counters, and no manuscript text is logged.
    # ------------------------------------------------------------------
    import asyncio as _preview_asyncio
    _preview_slots = _preview_asyncio.Semaphore(PREVIEW_MAX_CONCURRENT)

    def _preview_error(code: str, detail: str, status: int) -> JSONResponse:
        return JSONResponse({"error": code, "detail": detail}, status_code=status)

    @api.post("/paper-review/preview")
    async def paper_review_preview(request: Request, file: UploadFile = File(...)):
        response = await _paper_review_preview(request, file)
        if _preview_counts_visitor(request.headers.get("user-agent")):
            async with _count_lock:
                await asyncio.to_thread(_count_preview, response.status_code)
        return response

    async def _paper_review_preview(request: Request, file: UploadFile):
        too_large = "File is too large (max 20 MB)."
        if _too_large(request, core.MAX_PAPER_UPLOAD_BYTES):
            return _preview_error("invalid", too_large, 400)

        # Rate limits first, before any bytes are read. Fail closed: if the
        # counter store is unreachable the preview is refused, not waved on.
        now = datetime.datetime.utcnow()
        day, hour = now.strftime("%Y-%m-%d"), now.strftime("%Y-%m-%dT%H")
        ip = _client_ip(request)
        try:
            blocked = await _rate_check(core.check_limits_and_increment, rate_dict, [
                (core.rate_limit_key(ip, hour, bucket="paper-preview-hour"), PREVIEW_HOURLY_LIMIT),
                (core.rate_limit_key(ip, day, bucket="paper-preview-day"), PREVIEW_DAILY_LIMIT),
                (f"rl:paper-preview-global:{day}", PREVIEW_GLOBAL_DAILY_LIMIT),
            ])
        except Exception:
            logger.exception("paper preview: rate-limit store unavailable")
            return _preview_error("unavailable", "The free check is unavailable right now. Please try again later.", 503)
        if blocked is not None:
            detail = (
                "You have used the free checks for this hour. Try again later.",
                "You have used today's free checks. Try again tomorrow.",
                "The free check has reached its daily limit for everyone. Try again tomorrow.",
            )[blocked]
            return _preview_error("rate_limited", detail, 429)

        try:
            data = await _read_capped(file, core.MAX_PAPER_UPLOAD_BYTES)
        except _UploadTooLarge:
            return _preview_error("invalid", too_large, 400)
        try:
            kind = core.validate_manuscript_upload(file.filename or "", len(data))
        except core.ValidationError as e:
            return _preview_error("invalid", str(e), 400)
        if kind == "pdf" and not data.startswith(b"%PDF-"):
            return _preview_error("invalid", "File is not a valid PDF.", 400)

        if _preview_slots.locked():
            return _preview_error("busy", "The free check is busy. Please try again in a minute.", 503)

        from latextools import papercheck as _pc, preview as _preview
        async with _preview_slots:
            if kind == "docx":
                # Same conversion the paid review uses, on a shorter budget: the
                # free check is rate limited and must not tie up the server.
                from latextools import docx_to_pdf as _d2p
                try:
                    data = (await run_in_threadpool(_d2p.convert, data, PREVIEW_DOCX_SECONDS)).pdf
                except _d2p.DocxError as e:
                    return _preview_error("convert", str(e), 422)
                except Exception:
                    logger.error("paper preview: docx conversion crashed")
                    return _preview_error("convert", "That Word file could not be converted. Export it to PDF from Word and upload the PDF.", 422)
            try:
                result = await _preview_asyncio.wait_for(
                    _preview.run_preview(data), timeout=PREVIEW_TIMEOUT_SECONDS,
                )
            except _preview_asyncio.TimeoutError:
                return _preview_error("timeout", "The check took longer than 60 seconds and was stopped. Try a shorter PDF.", 504)
            except _pc.PaperExtractionError as e:
                return _preview_error("unreadable", str(e), 422)
            except Exception as e:
                # Type only: the message can carry text from the PDF.
                logger.error("paper preview failed: %s", type(e).__name__)
                return _preview_error("failed", "This PDF could not be read. Export it again from your editor and retry.", 422)
        return JSONResponse(result, headers={"Cache-Control": "no-store"})

    # ------------------------------------------------------------------
    # /paper-review/coherence/internal — coherence check (Paper Bible), not
    # sold yet. Off unless COHERENCE_CHECK_ENABLED=1, and even then only for
    # callers holding BACKEND_WEBHOOK_SECRET. mode=rules runs the free rule
    # checks here; mode=full runs the model stages in coherence_check_job,
    # which mounts the Anthropic key this function does not. Nothing is
    # stored and no manuscript text is logged.
    # ------------------------------------------------------------------
    @api.post("/paper-review/coherence/internal")
    async def paper_review_coherence_internal(
        request: Request, file: UploadFile = File(...), mode: str = Form("rules"),
    ):
        from latextools import coherence as _coh
        if not _coh.check_enabled():
            return JSONResponse({"error": "not_found"}, status_code=404)
        expected = os.environ.get("BACKEND_WEBHOOK_SECRET", "")
        import hmac as _hmac
        if not expected or not _hmac.compare_digest(request.headers.get("x-webhook-secret", ""), expected):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        if _too_large(request, core.MAX_PAPER_UPLOAD_BYTES):
            return JSONResponse({"error": "invalid", "detail": "File is too large (max 20 MB)."}, status_code=400)
        try:
            data = await _read_capped(file, core.MAX_PAPER_UPLOAD_BYTES)
        except _UploadTooLarge:
            return JSONResponse({"error": "invalid", "detail": "File is too large (max 20 MB)."}, status_code=400)
        filename = file.filename or ""
        if not data or not filename.lower().endswith((".pdf", ".docx", ".tex")):
            return JSONResponse({"error": "invalid", "detail": "Upload a .tex, .docx or .pdf manuscript."},
                                status_code=400)
        if mode == "full":
            try:
                out = await coherence_check_job.remote.aio(data, filename, True)
            except Exception as e:
                logger.error("coherence job failed: %s", type(e).__name__)
                return JSONResponse({"error": "failed"}, status_code=500)
            return JSONResponse(out, headers={"Cache-Control": "no-store"})
        try:
            ms = await run_in_threadpool(_coh.load_manuscript, data, filename)
            report = await _coh.run_coherence_check(ms, use_model=False)
        except Exception as e:
            logger.error("coherence rules check failed: %s", type(e).__name__)
            return JSONResponse({"error": "unreadable"}, status_code=422)
        return JSONResponse({"report": report, "markdown": _coh.render_markdown(report)},
                            headers={"Cache-Control": "no-store"})

    # ------------------------------------------------------------------
    # /paper-review/journals — list journal compliance specs for a domain
    # ------------------------------------------------------------------
    @api.get("/paper-review/journals")
    async def paper_review_journals(request: Request, domain: str = "general"):
        if not await _enforce_rate_limit_async(request, "paper-review-journals"):
            return JSONResponse({"error": "rate_limited"}, status_code=429)
        from latextools import journals as _jnl
        return JSONResponse({
            "journals": _jnl.list_journals_for_domain(domain),
        })

    # ------------------------------------------------------------------
    # Adjacent paid-tool submit endpoints. Each validates the token,
    # confirms the product matches, and spawns the dispatcher.
    # ------------------------------------------------------------------
    async def _start_adjacent(token: str, session_id: str, entry: dict, *,
                        product: str, spawn_kwargs: dict) -> str:
        """Atomically claim `token` and spawn the adjacent-tool pipeline.

        Returns one of:
          - "claimed":      spawn succeeded, token is now consumed.
          - "already_used": token was already claimed by a concurrent
                             request — caller must respond with 409.
          - "spawn_failed":  the claim was won but `.spawn()` raised; the
                             claim/job-dict entry were rolled back and the
                             token was NOT consumed, so the caller must
                             respond with a retryable error (not 409).

        Uses the async Modal client (.put.aio / .spawn.aio) rather than the
        blocking calls — calling blocking Modal interfaces from inside an
        async request handler silently drops the write/spawn under load
        (confirmed via live testing: the synchronous .spawn() here never
        actually enqueued the pipeline, leaving paying customers stuck on
        "unknown_token" with no job ever created).

        Only marks the token consumed once the pipeline has actually been
        handed off. If `.spawn()` itself throws (Modal control-plane error,
        container pool exhausted, serialization failure, etc.), release the
        claim so the token is still redeemable instead of silently burning
        the customer's paid credit on a job that never started. Mirrors the
        spawn-before-consume ordering in `paper_review_submit` above.
        """
        if not _claim_token(token):
            return "already_used"
        await paper_jobs_dict.put.aio(token, {
            "status": "queued", "stage": "queued",
            "progress_pct": 0, "started_at": _time_module.time(),
            "product": product, "result_md": None,
            # For the daily sweep, if the job is killed before it can report its own failure.
            **({"notify_email": spawn_kwargs["deliver_email"]} if spawn_kwargs.get("deliver_email") else {}),
            **({"free_check": True} if spawn_kwargs.get("free_check") else {}),
        })
        try:
            await adjacent_tool_pipeline.spawn.aio(token, product, **spawn_kwargs)
        except Exception:
            logger.exception("adjacent_tool_pipeline.spawn failed for token=%s product=%s", token[:12], product)
            try:
                await paper_jobs_dict.pop.aio(token)
            except Exception:
                pass
            try:
                await paper_token_claims_dict.pop.aio(token)
            except Exception:
                pass
            return "spawn_failed"
        _consume_token(token, session_id, entry)
        return "claimed"

    @api.post("/cover-letter/submit")
    async def cover_letter_submit(
        request: Request,
        token: str = Form(...),
        title: str = Form(""),
        abstract: str = Form(...),
        journal_name: str = Form(...),
        custom_note: str = Form(""),
        email: str = Form(""),
    ):
        if not await _enforce_rate_limit_async(request, "cover-letter"):
            return JSONResponse({"error": "rate_limited"}, status_code=429)
        session_id, entry = _lookup_token(token)
        if entry is None:
            return JSONResponse({"error": "unknown_token"}, status_code=404)
        if token in (entry.get("consumed_tokens") or []):
            return JSONResponse({"error": "already_used"}, status_code=409)
        _term_refusal = annual.term_refusal(_annual_store(), entry, _time_module.time())
        if _term_refusal:
            return JSONResponse({"error": _term_refusal}, status_code=410)
        if entry.get("expires_at", 0) and entry["expires_at"] < _time_module.time():
            _expire_token_entry(session_id, entry)
            return JSONResponse({"error": "expired"}, status_code=410)
        if (entry.get("product_cfg") or {}).get("category") != "cover-letter":
            return JSONResponse({"error": "wrong_product"}, status_code=400)
        abstract = (abstract or "").strip()
        if not abstract or len(abstract) > 5000:
            return JSONResponse(
                {"error": "invalid", "detail": "Abstract is required and must be ≤ 5000 chars."},
                status_code=400,
            )
        if not _looks_like_abstract(abstract):
            return JSONResponse(
                {
                    "error": "invalid",
                    "detail": "That doesn't look like a paper abstract. Please paste your actual abstract text.",
                },
                status_code=400,
            )
        if not journal_name or len(journal_name) > 300:
            return JSONResponse({"error": "invalid", "detail": "Journal name required."}, status_code=400)
        claimed = await _start_adjacent(token, session_id, entry, product="cover-letter", spawn_kwargs={
            "title_only": (title or "")[:300],
            "abstract_only": abstract,
            "journal_name": journal_name,
            "custom_note": (custom_note or "")[:1000],
            "deliver_email": email if email and "@" in email else "",
        })
        if claimed == "already_used":
            return JSONResponse({"error": "already_used"}, status_code=409)
        if claimed == "spawn_failed":
            return JSONResponse(
                {"error": "spawn_failed", "detail": "Could not start the review. Your token has not been used — please try again."},
                status_code=500,
            )
        return JSONResponse({"token": token, "status_url": f"/paper-review/status?token={token}"})

    @api.post("/anonymity-check/submit")
    async def anonymity_check_submit(
        request: Request,
        token: str = Form(...),
        file: UploadFile = File(...),
        email: str = Form(""),
    ):
        if not await _enforce_rate_limit_async(request, "anonymity-check"):
            return JSONResponse({"error": "rate_limited"}, status_code=429)
        if _too_large(request, core.MAX_PAPER_UPLOAD_BYTES):
            return JSONResponse({"error": "invalid", "detail": "File too large."}, status_code=400)
        session_id, entry = _lookup_token(token)
        if entry is None:
            return JSONResponse({"error": "unknown_token"}, status_code=404)
        if token in (entry.get("consumed_tokens") or []):
            return JSONResponse({"error": "already_used"}, status_code=409)
        _term_refusal = annual.term_refusal(_annual_store(), entry, _time_module.time())
        if _term_refusal:
            return JSONResponse({"error": _term_refusal}, status_code=410)
        if entry.get("expires_at", 0) and entry["expires_at"] < _time_module.time():
            _expire_token_entry(session_id, entry)
            return JSONResponse({"error": "expired"}, status_code=410)
        if (entry.get("product_cfg") or {}).get("category") != "anonymity-check":
            return JSONResponse({"error": "wrong_product"}, status_code=400)
        try:
            data = await _read_capped(file, core.MAX_PAPER_UPLOAD_BYTES)
        except _UploadTooLarge:
            return JSONResponse({"error": "invalid", "detail": "File too large."}, status_code=400)
        try:
            core.validate_paper_upload(file.filename or "", len(data))
        except core.ValidationError as e:
            return _invalid(e)
        if not data.startswith(b"%PDF-"):
            return JSONResponse({"error": "invalid", "detail": "File is not a valid PDF."}, status_code=400)
        claimed = await _start_adjacent(token, session_id, entry, product="anonymity-check", spawn_kwargs={
            "pdf_bytes": data,
            "deliver_email": email if email and "@" in email else "",
        })
        if claimed == "already_used":
            return JSONResponse({"error": "already_used"}, status_code=409)
        if claimed == "spawn_failed":
            return JSONResponse(
                {"error": "spawn_failed", "detail": "Could not start the review. Your token has not been used — please try again."},
                status_code=500,
            )
        return JSONResponse({"token": token, "status_url": f"/paper-review/status?token={token}"})

    @api.post("/journal-check/submit")
    async def journal_check_submit(
        request: Request,
        token: str = Form(...),
        file: UploadFile = File(...),
        journal_key: str = Form(""),
        email: str = Form(""),
    ):
        """The $2 journal check: the Journal tier's rule-based checklist for one journal, on its own."""
        from latextools import journals as _journals
        if not await _enforce_rate_limit_async(request, "journal-check"):
            return JSONResponse({"error": "rate_limited"}, status_code=429)
        if _too_large(request, core.MAX_PAPER_UPLOAD_BYTES):
            return JSONResponse({"error": "invalid", "detail": "File too large."}, status_code=400)
        journal_key = (journal_key or "").strip().lower()
        if journal_key not in _journals.JOURNAL_SPECS:
            return JSONResponse({"error": "invalid", "detail": "Choose a journal from the list."}, status_code=400)
        session_id, entry = _lookup_token(token)
        if entry is None:
            return JSONResponse({"error": "unknown_token"}, status_code=404)
        if token in (entry.get("consumed_tokens") or []):
            return JSONResponse({"error": "already_used"}, status_code=409)
        _term_refusal = annual.term_refusal(_annual_store(), entry, _time_module.time())
        if _term_refusal:
            return JSONResponse({"error": _term_refusal}, status_code=410)
        if entry.get("expires_at", 0) and entry["expires_at"] < _time_module.time():
            _expire_token_entry(session_id, entry)
            return JSONResponse({"error": "expired"}, status_code=410)
        if (entry.get("product_cfg") or {}).get("category") != "journal-check":
            return JSONResponse({"error": "wrong_product"}, status_code=400)
        try:
            data = await _read_capped(file, core.MAX_PAPER_UPLOAD_BYTES)
        except _UploadTooLarge:
            return JSONResponse({"error": "invalid", "detail": "File too large."}, status_code=400)
        try:
            core.validate_paper_upload(file.filename or "", len(data))
        except core.ValidationError as e:
            return _invalid(e)
        if not data.startswith(b"%PDF-"):
            return JSONResponse({"error": "invalid", "detail": "File is not a valid PDF."}, status_code=400)
        claimed = await _start_adjacent(token, session_id, entry, product="journal-check", spawn_kwargs={
            "pdf_bytes": data,
            "journal_key": journal_key,
            "deliver_email": email if email and "@" in email else "",
        })
        if claimed == "already_used":
            return JSONResponse({"error": "already_used"}, status_code=409)
        if claimed == "spawn_failed":
            return JSONResponse(
                {"error": "spawn_failed", "detail": "Could not start the check. Your token has not been used. Please try again."},
                status_code=500,
            )
        return JSONResponse({"token": token, "status_url": f"/paper-review/status?token={token}"})

    @api.post("/citation-gap/submit")
    async def citation_gap_submit(
        request: Request,
        token: str = Form(...),
        file: UploadFile = File(...),
        email: str = Form(""),
    ):
        if not await _enforce_rate_limit_async(request, "citation-gap"):
            return JSONResponse({"error": "rate_limited"}, status_code=429)
        if _too_large(request, core.MAX_PAPER_UPLOAD_BYTES):
            return JSONResponse({"error": "invalid", "detail": "File too large."}, status_code=400)
        session_id, entry = _lookup_token(token)
        if entry is None:
            return JSONResponse({"error": "unknown_token"}, status_code=404)
        if token in (entry.get("consumed_tokens") or []):
            return JSONResponse({"error": "already_used"}, status_code=409)
        _term_refusal = annual.term_refusal(_annual_store(), entry, _time_module.time())
        if _term_refusal:
            return JSONResponse({"error": _term_refusal}, status_code=410)
        if entry.get("expires_at", 0) and entry["expires_at"] < _time_module.time():
            _expire_token_entry(session_id, entry)
            return JSONResponse({"error": "expired"}, status_code=410)
        if (entry.get("product_cfg") or {}).get("category") != "citation-gap":
            return JSONResponse({"error": "wrong_product"}, status_code=400)
        try:
            data = await _read_capped(file, core.MAX_PAPER_UPLOAD_BYTES)
        except _UploadTooLarge:
            return JSONResponse({"error": "invalid", "detail": "File too large."}, status_code=400)
        try:
            core.validate_paper_upload(file.filename or "", len(data))
        except core.ValidationError as e:
            return _invalid(e)
        if not data.startswith(b"%PDF-"):
            return JSONResponse({"error": "invalid", "detail": "File is not a valid PDF."}, status_code=400)
        claimed = await _start_adjacent(token, session_id, entry, product="citation-gap", spawn_kwargs={
            "pdf_bytes": data,
            "deliver_email": email if email and "@" in email else "",
            "free_check": entry.get("source") == "buddy-free",
        })
        if claimed == "already_used":
            return JSONResponse({"error": "already_used"}, status_code=409)
        if claimed == "spawn_failed":
            return JSONResponse(
                {"error": "spawn_failed", "detail": "Could not start the review. Your token has not been used — please try again."},
                status_code=500,
            )
        return JSONResponse({"token": token, "status_url": f"/paper-review/status?token={token}"})

    # ---- Buddy, the site chat (docs/designs/buddy-chat.md) -------------------------------------------------
    # Every route answers 200 with a fixed line when the chat is off or a cap is hit, so the panel can show it.
    # Spend and caps fail closed: if the Dict cannot be read, the chat says it is off.

    import json

    from latextools import buddy as _buddy

    BUDDY_ORIGINS = {"https://purplelink.llc", "https://www.purplelink.llc"}

    def _buddy_secret() -> str:
        return os.environ.get("BUDDY_FREE_SECRET", "")

    def _buddy_on() -> bool:
        try:
            return _buddy_flags().get("flag:enabled", True) is not False
        except Exception:
            return False

    def _coupon_live() -> bool:
        """The 20% code (docs/designs/buddy-coupon.md) is live only once Ben's flag says so (scripts/buddy_flag.py
        coupon on, after the Stripe coupon exists), the chat is on and the Stripe key is set. Fails closed."""
        try:
            return (_buddy_flags().get("flag:coupon", False) is True and _buddy_on()
                    and bool(_stripe_account.checkout_secret_key()))
        except Exception:
            return False

    async def _mint_buddy_code(client, expires_at: int, source: str, key: str) -> str | None:
        """One single-use promotion code on the buddy-20 coupon. One retry with a new code (a duplicate code is a
        400), then None."""
        stripe_key = _stripe_account.checkout_secret_key()  # the account checkout runs on
        for _ in range(2):
            code = _buddy.new_coupon_code()
            try:
                resp = await client.post(
                    "https://api.stripe.com/v1/promotion_codes", auth=(stripe_key, ""), timeout=15.0,
                    data={"promotion[type]": "coupon", "promotion[coupon]": _buddy.COUPON_ID, "code": code,
                          "max_redemptions": "1", "expires_at": str(expires_at),
                          "metadata[source]": source, "metadata[key]": key})
                if resp.status_code == 200:
                    return resp.json().get("code", code)
                logger.warning("buddy code mint: Stripe %s", resp.status_code)
            except Exception:
                logger.exception("buddy code mint failed")
        return None

    def _buddy_origin_ok(request: Request) -> bool:
        origin = request.headers.get("origin", "")
        return origin in BUDDY_ORIGINS or (os.environ.get("ALLOW_LOCAL_CORS") == "1" and origin.startswith("http://localhost"))

    def _buddy_ip_ok(request: Request, bucket: str, per_minute: int, per_day: int) -> bool:
        now = datetime.datetime.utcnow()
        digest = core.rate_limit_key(_client_ip(request), "", bucket=bucket).rsplit(":", 1)[-1]
        limits = [(f"rl:{bucket}:m:{now:%Y-%m-%dT%H:%M}:{digest}", per_minute),
                  (f"rl:{bucket}:d:{now:%Y-%m-%d}:{digest}", per_day)]
        return core.check_limits_and_increment(rate_dict, limits) is None

    async def _buddy_ip_ok_async(request: Request, bucket: str, per_minute: int, per_day: int) -> bool:
        return await _rate_check(_buddy_ip_ok, request, bucket, per_minute, per_day)

    def _buddy_ip_digest(request: Request) -> str:
        return core.rate_limit_key(_client_ip(request), "", bucket="buddy").rsplit(":", 1)[-1]

    def _buddy_blocked(request: Request) -> bool:
        """An address with STRIKES_PER_IP_DAY strikes today is shut out of the chat and the free check."""
        day = datetime.datetime.utcnow().strftime("%Y-%m-%d")
        try:
            return int(buddy_dict.get(f"strikes:{day}:{_buddy_ip_digest(request)}", 0)) >= _buddy.STRIKES_PER_IP_DAY
        except Exception:
            return True

    def _buddy_strike(request: Request, why: str) -> None:
        day = datetime.datetime.utcnow().strftime("%Y-%m-%d")
        key = f"strikes:{day}:{_buddy_ip_digest(request)}"
        try:
            buddy_dict[key] = int(buddy_dict.get(key, 0)) + 1
            buddy_dict.put(f"strikelog:{day}:{why}:{_secrets_module.token_hex(4)}", 1)
        except Exception:
            logger.exception("buddy strike write failed")

    def _buddy_session(body: dict) -> str | None:
        return _buddy.session_id(str(body.get("session") or ""), _buddy_secret())

    async def _buddy_body(request: Request) -> dict | None:
        if _too_large(request, _buddy.MAX_BODY_BYTES):
            return None
        raw = await request.body()
        if len(raw) > _buddy.MAX_BODY_BYTES:
            return None
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            return None
        return body if isinstance(body, dict) else None

    def _buddy_alert(day_total: float) -> None:
        """One email to Ben the first time a day's chat spend passes half the daily cap."""
        day_key, _ = _buddy.spend_keys()
        if day_total < _buddy.CHAT_DAILY_USD / 2 or not buddy_dict.put(f"alert:{day_key}", 1, skip_if_exists=True):
            return
        try:
            import asyncio as _aio
            import httpx as _hx
            from latextools import delivery as _delivery

            async def _send():
                async with _hx.AsyncClient() as c:
                    await _delivery.send_email(
                        c, to="ben@purplelink.llc", subject="Buddy chat passed half its daily cap",
                        html=f"<p>Chat spend today: ${day_total:.2f} of ${_buddy.CHAT_DAILY_USD:.2f}.</p>"
                             "<p>Turn it off with <code>python3 scripts/buddy_flag.py off</code>.</p>",
                        from_name="Purplelink Buddy")
            _aio.get_running_loop().create_task(_send())
        except Exception:
            logger.exception("buddy alert email failed")

    @api.post("/buddy/status")
    async def buddy_status(request: Request):
        if not _buddy_origin_ok(request):
            return JSONResponse({"error": "forbidden_origin"}, status_code=403)
        secret = _buddy_secret()
        on = _buddy_on() and bool(secret) and not _buddy_blocked(request)
        return JSONResponse({"enabled": on, "coupon": on and _coupon_live(),
                             "form_ts": _buddy.form_stamp(secret) if on else "",
                             "challenge": _buddy.new_challenge(secret) if on else "",
                             "bits": _buddy.POW_BITS})

    @api.post("/buddy/session")
    async def buddy_session(request: Request):
        """Trade a solved proof-of-work challenge for a signed one-hour session. Each challenge works once,
        and an address gets SESSIONS_PER_IP_DAY sessions a day, so scripts pay for every conversation."""
        if not _buddy_origin_ok(request):
            return JSONResponse({"error": "forbidden_origin"}, status_code=403)
        secret = _buddy_secret()
        if not _buddy_on() or not secret or _buddy_blocked(request):
            return JSONResponse({"error": "off"}, status_code=200)
        body = await _buddy_body(request) or {}
        challenge, nonce = str(body.get("challenge") or ""), str(body.get("nonce") or "")
        payload = _buddy.verify(challenge, secret, "buddy-pow")
        if not payload or not _buddy.pow_solved(challenge, nonce, int(payload.get("b") or _buddy.POW_BITS)):
            return JSONResponse({"error": "invalid"}, status_code=400)
        try:
            if not buddy_dict.put(f"pow:{payload['c']}", 1, skip_if_exists=True):
                return JSONResponse({"error": "invalid"}, status_code=400)
        except Exception:
            return JSONResponse({"error": "off"}, status_code=200)
        if not await _buddy_ip_ok_async(request, "buddy-session", _buddy.SESSIONS_PER_IP_DAY, _buddy.SESSIONS_PER_IP_DAY):
            return JSONResponse({"error": "limited"}, status_code=200)
        _sid, token = _buddy.new_session(secret)
        return JSONResponse({"session": token})

    @api.post("/buddy/chat")
    async def buddy_chat(request: Request):
        import httpx as _hx

        if not _buddy_origin_ok(request):
            return JSONResponse({"error": "forbidden_origin"}, status_code=403)
        api_key = os.environ.get("BUDDY_ANTHROPIC_API_KEY", "")
        if not _buddy_on() or not api_key or not _buddy_secret():
            return JSONResponse({"reply": _buddy.OFF_LINE, "off": True})
        if _buddy_blocked(request):
            return JSONResponse({"reply": "The chat is closed for you today. You can write to Ben instead.",
                                 "limited": True})
        body = await _buddy_body(request)
        if body is None:
            return JSONResponse({"error": "invalid"}, status_code=400)
        convo = _buddy_session(body)
        turns = _buddy.clean_turns(body.get("turns"))
        if not convo:
            return JSONResponse({"error": "no_session"}, status_code=401)
        if turns is None:
            return JSONResponse({"error": "invalid"}, status_code=400)
        if not await _buddy_ip_ok_async(request, "buddy-chat", _buddy.CHAT_PER_IP_MINUTE, _buddy.CHAT_PER_IP_DAY):
            return JSONResponse({"reply": "That is a lot of questions for one day. You can write to Ben instead.",
                                 "limited": True})
        day = datetime.datetime.utcnow().strftime("%Y-%m-%d")
        if await _rate_check(core.check_limits_and_increment, rate_dict,
                                   [(f"buddy:msgs:{day}", _buddy.GLOBAL_MESSAGES_DAY)]) is not None:
            return JSONResponse({"reply": _buddy.OFF_LINE, "off": True})
        if _buddy.looks_like_injection(turns[-1]):
            _buddy_strike(request, "injection")
        if _buddy.has_card(turns[-1]):
            return JSONResponse({"reply": _buddy.CARD_LINE})
        # An ask for a discount is answered here, before the model: the offer is a button the server checks, and
        # the model never makes or writes a code. It does not count toward the conversation's length limit.
        # While the code is off, the question goes to the model, which knows the student and bundle prices.
        coupon_live = _coupon_live()
        if coupon_live and _buddy.is_coupon_ask(turns[-1]):
            return JSONResponse({"reply": _buddy.COUPON_OFFER_LINE, "offer": "coupon"})

        convo_key = f"convo:{convo}"
        try:
            state = buddy_dict.get(convo_key) or {}
        except Exception:
            return JSONResponse({"reply": _buddy.OFF_LINE, "off": True})
        if not isinstance(state, dict) or state.get("expires", 0) < _time_module.time():
            state = {"n": 0, "replies": []}
        if state["n"] >= _buddy.MAX_VISITOR_TURNS:
            return JSONResponse({"reply": "This chat has reached its length limit. You can write to Ben instead.",
                                 "limited": True})

        messages = _buddy.build_messages(turns, state.get("replies") or [])
        reserve = _buddy.estimate_cost(len(json.dumps(messages)) + len(_buddy.facts()) + len(_buddy.NOTES)
                                       + len(_buddy.VOICE) + 3000)
        try:
            if not _buddy.reserve_spend(buddy_dict, reserve):
                return JSONResponse({"reply": _buddy.nap_line(buddy_dict, reserve), "off": True})
        except Exception:
            return JSONResponse({"reply": _buddy.OFF_LINE, "off": True})

        actual = 0.0
        try:
            async with _hx.AsyncClient() as c:
                reply, usage = await _buddy.ask_model(c, api_key, messages, _buddy.page_name(body.get("page")),
                                                      coupon_live)
            actual = _buddy.usage_cost(usage)
            # Prompt caching on the facts block: logged per call, so its savings at real traffic can be read.
            logger.info("buddy chat usage: in=%s cache_read=%s cache_write=%s out=%s cost=$%.5f",
                        usage.get("input_tokens"), usage.get("cache_read_input_tokens"),
                        usage.get("cache_creation_input_tokens"), usage.get("output_tokens"), actual)
        except Exception:
            logger.exception("buddy chat call failed")
            reply = None
        finally:
            day_total = _buddy.settle_spend(buddy_dict, reserve, actual)
        _buddy_alert(day_total)
        if reply is None:
            return JSONResponse({"reply": _buddy.ERROR_LINE})

        # Only a leaked instruction is the visitor's doing. The filter's other catches are Buddy's own mistakes, and an
        # off-topic question is just a question, so neither may shut out an address that a whole campus can share.
        reply, why = _buddy.screen(reply)
        if why:
            logger.warning("buddy reply replaced: %s", why)
        if why == "leak":
            _buddy_strike(request, "screened")
        if why == "deal" and coupon_live:
            reply = _buddy.NO_DEALS_LIVE_LINE
        state["n"] += 1
        state["replies"] = (state.get("replies") or [])[-(_buddy.HISTORY_TURNS - 1):] + [[_buddy.turn_key(turns[-1]), reply]]
        state["expires"] = _time_module.time() + _buddy.CONVO_TTL_SECONDS
        buddy_dict[convo_key] = state
        return JSONResponse({"reply": reply})

    @api.post("/buddy/free-check")
    async def buddy_free_check(request: Request):
        import httpx as _hx
        from latextools import delivery as _delivery

        if not _buddy_origin_ok(request):
            return JSONResponse({"error": "forbidden_origin"}, status_code=403)
        secret = _buddy_secret()
        if not _buddy_on() or not secret:
            return JSONResponse({"ok": False, "message": _buddy.OFF_LINE})
        body = await _buddy_body(request)
        if body is None:
            return JSONResponse({"error": "invalid"}, status_code=400)
        sent = {"ok": True, "message": "If that address can get a free check, the upload link is on its way. "
                                       "It works for 3 days."}
        if _buddy_blocked(request):
            return JSONResponse(sent)
        if not _buddy_session(body):
            return JSONResponse({"error": "no_session"}, status_code=401)
        # A filled honeypot or a too-fast form looks like success and does nothing.
        if body.get("website") or not _buddy.form_stamp_ok(str(body.get("form_ts") or ""), secret):
            return JSONResponse(sent)
        addr = _buddy.canonical_email(str(body.get("email") or ""))
        if not addr:
            return JSONResponse({"ok": False, "message": "That email address does not look right."})
        if _buddy.is_disposable(addr):
            return JSONResponse({"ok": False, "message": "Please use an email address you keep, not a "
                                                         "throwaway one."})
        day = datetime.datetime.utcnow().strftime("%Y-%m-%d")
        try:
            if not await _buddy_ip_ok_async(request, "buddy-free", _buddy.FREE_PER_IP_DAY, _buddy.FREE_PER_IP_DAY):
                return JSONResponse(sent)
            akey = _buddy.address_key(addr, secret)
            if _buddy_claims().get(f"claim:{akey}"):
                return JSONResponse(sent)
            if not _buddy.take_slot(buddy_dict, f"free:{day}", _buddy.FREE_GLOBAL_DAY):
                return JSONResponse({"ok": False, "message": "Today's free checks are taken. Please try again "
                                                             "tomorrow."})
            if not _buddy_claims().put(f"claim:{akey}", {"at": _time_module.time(), "state": "sent"}, skip_if_exists=True):
                return JSONResponse(sent)
        except Exception:
            logger.exception("buddy free-check caps failed")
            return JSONResponse({"ok": False, "message": _buddy.OFF_LINE})

        nonce = _buddy.new_nonce()
        link_token = _buddy.sign({"a": akey, "n": nonce, "exp": int(_time_module.time()) + _buddy.FREE_LINK_SECONDS},
                                 secret, "buddy-free")
        async with _hx.AsyncClient() as c:
            result = await _delivery.send_email(
                c, to=str(body.get("email")).strip(), subject="Your free Citation Gap check",
                html=_buddy.free_check_email_html(_buddy.free_link(link_token)),
                tags=[{"name": "kind", "value": "buddy-free-check"}], from_name="Purplelink")
        if result.get("status") != "ok":
            _buddy_claims().pop(f"claim:{akey}", None)   # let them try again; the day slot stays used
            return JSONResponse({"ok": False, "message": "The email did not go out. Please try again later."})
        return JSONResponse(sent)

    @api.post("/buddy/coupon")
    async def buddy_coupon(request: Request):
        """A one-time 20% code that must be entered at checkout within 10 minutes. One per chat session (a repeat
        returns the same code), COUPON_PER_IP_DAY per address a day."""
        import httpx as _hx

        if not _buddy_origin_ok(request):
            return JSONResponse({"error": "forbidden_origin"}, status_code=403)
        if not _coupon_live() or not _buddy_secret():
            return JSONResponse({"ok": False, "message": _buddy.NO_DEALS_LINE})
        body = await _buddy_body(request)
        if body is None:
            return JSONResponse({"error": "invalid"}, status_code=400)
        sid = _buddy_session(body)
        if not sid:
            return JSONResponse({"error": "no_session"}, status_code=401)
        if _buddy_blocked(request):
            return JSONResponse({"ok": False, "message": "The chat is closed for you today. You can write to Ben "
                                                         "instead."})
        skey = f"coupon:s:{sid}"
        try:
            held = buddy_dict.get(skey)
            if isinstance(held, dict) and held.get("expires_at", 0) > _time_module.time():
                return JSONResponse({"ok": True, "code": held["code"], "expires_at": held["expires_at"]})
            if held:
                return JSONResponse({"ok": False, "message": "That code has run out. Each chat gets one."})
            if not await _buddy_ip_ok_async(request, "buddy-coupon", _buddy.COUPON_PER_IP_DAY, _buddy.COUPON_PER_IP_DAY):
                return JSONResponse({"ok": False, "message": "That is all the codes for today from here."})
            if not buddy_dict.put(skey, {"pending": True}, skip_if_exists=True):
                return JSONResponse({"ok": False, "message": "Your code is on its way. Try again in a moment."})
        except Exception:
            logger.exception("buddy coupon caps failed")
            return JSONResponse({"ok": False, "message": _buddy.OFF_LINE})
        expires_at = int(_time_module.time()) + _buddy.COUPON_ASK_SECONDS
        async with _hx.AsyncClient() as c:
            code = await _mint_buddy_code(c, expires_at, "buddy-ask", _buddy.session_hash(sid, _buddy_secret()))
        if not code:
            buddy_dict.pop(skey, None)
            return JSONResponse({"ok": False, "message": "I could not make a code just now. Try again in a minute."})
        buddy_dict[skey] = {"code": code, "expires_at": expires_at}
        return JSONResponse({"ok": True, "code": code, "expires_at": expires_at})

    @api.post("/buddy/coupon-email")
    async def buddy_coupon_email(request: Request):
        """A one-time 20% code by email, good for 24 hours. One per inbox ever (a durable claim), and the same
        reply whatever happens, so addresses cannot be probed."""
        import httpx as _hx
        from latextools import delivery as _delivery

        if not _buddy_origin_ok(request):
            return JSONResponse({"error": "forbidden_origin"}, status_code=403)
        secret = _buddy_secret()
        if not _coupon_live() or not secret:
            return JSONResponse({"ok": False, "message": _buddy.NO_DEALS_LINE})
        body = await _buddy_body(request)
        if body is None:
            return JSONResponse({"error": "invalid"}, status_code=400)
        sent = {"ok": True, "message": "If that address can get a code, it is on its way. It works for 24 hours."}
        if _buddy_blocked(request):
            return JSONResponse(sent)
        if not _buddy_session(body):
            return JSONResponse({"error": "no_session"}, status_code=401)
        if body.get("website") or not _buddy.form_stamp_ok(str(body.get("form_ts") or ""), secret):
            return JSONResponse(sent)
        addr = _buddy.canonical_email(str(body.get("email") or ""))
        if not addr:
            return JSONResponse({"ok": False, "message": "That email address does not look right."})
        if _buddy.is_disposable(addr):
            return JSONResponse({"ok": False, "message": "Please use an email address you keep, not a "
                                                         "throwaway one."})
        akey = _buddy.coupon_address_key(addr, secret)
        claim = f"claim:coupon:{akey}"   # a claim: key, so _buddy_claims keeps a durable copy past the Dict's 7 days
        try:
            if not await _buddy_ip_ok_async(request, "buddy-coupon-email", _buddy.COUPON_EMAIL_PER_IP_DAY,
                                _buddy.COUPON_EMAIL_PER_IP_DAY):
                return JSONResponse(sent)
            if not _buddy_claims().put(claim, {"at": _time_module.time(), "state": "sent"}, skip_if_exists=True):
                return JSONResponse(sent)
        except Exception:
            logger.exception("buddy coupon-email caps failed")
            return JSONResponse({"ok": False, "message": _buddy.OFF_LINE})
        expires_at = int(_time_module.time()) + _buddy.COUPON_EMAIL_SECONDS
        async with _hx.AsyncClient() as c:
            code = await _mint_buddy_code(c, expires_at, "buddy-email", akey)
            if not code:
                _buddy_claims().pop(claim, None)
                return JSONResponse({"ok": False, "message": "I could not make a code just now. Try again in a "
                                                             "minute."})
            when = datetime.datetime.fromtimestamp(expires_at, datetime.timezone.utc).strftime("%B %-d at %H:%M")
            result = await _delivery.send_email(
                c, to=str(body.get("email")).strip(), subject="Your 20% code from Purplelink",
                html=_buddy.coupon_email_html(code, when),
                tags=[{"name": "kind", "value": "buddy-coupon"}], from_name="Purplelink")
        if result.get("status") != "ok":
            _buddy_claims().pop(claim, None)   # the unsent code expires on its own in 24 hours
            return JSONResponse({"ok": False, "message": "The email did not go out. Please try again later."})
        return JSONResponse(sent)

    @api.post("/buddy/free-check/redeem")
    async def buddy_free_check_redeem(request: Request):
        if not _buddy_origin_ok(request):
            return JSONResponse({"error": "forbidden_origin"}, status_code=403)
        if not await _enforce_rate_limit_async(request, "buddy-redeem"):
            return JSONResponse({"error": "rate_limited"}, status_code=429)
        secret = _buddy_secret()
        body = await _buddy_body(request)
        payload = _buddy.verify(str((body or {}).get("free") or ""), secret, "buddy-free") if secret else None
        if not payload or not isinstance(payload.get("n"), str) or not isinstance(payload.get("a"), str):
            return JSONResponse({"error": "invalid_link"}, status_code=400)
        nonce, akey = payload["n"], payload["a"]
        token = _gen_token()
        # The nonce is claimed once; a reload of the same link gets the same token back.
        if not buddy_dict.put(f"nonce:{nonce}", token, skip_if_exists=True):
            token = buddy_dict.get(f"nonce:{nonce}")
            return JSONResponse({"token": token, "product": "citation-gap", "category": "citation-gap"})
        session_id = f"buddy-free:{nonce}"
        now = _time_module.time()
        paper_tokens_dict[session_id] = {
            "tokens": [token],
            "product_key": "citation-gap",
            "product_cfg": PAID_PRODUCTS["citation-gap"],
            "email": "",
            "amount_paid": 0,
            "source": "buddy-free",
            "redeemed": True,
            "consumed_tokens": [],
            "created_at": now,
            "expires_at": now + PAPER_TOKEN_TTL_SECONDS,
        }
        paper_token_index_dict[token] = session_id
        claims = _buddy_claims()
        claim = claims.get(f"claim:{akey}") or {}
        claims[f"claim:{akey}"] = {**claim, "state": "redeemed", "redeemed_at": now}
        return JSONResponse({"token": token, "product": "citation-gap", "category": "citation-gap"})

    # Generic answer for every free-claim request, so the endpoint never says whether an address bought anything.
    _FREE_REVISION_SENT = {
        "ok": True,
        "message": "If that address bought a Deep Paper Review in the last 30 days, the link is on its way. "
                   "Check your inbox.",
    }

    @api.post("/revision-review/free-claim")
    async def revision_review_free_claim(request: Request):
        """One free Revision Review per Deep Paper Review bought in the last 30 days (2026-11-13).

        The buyer types their email; the link goes only to that address, and only when it paid for a Deep
        review. The token is never returned here, so knowing someone's address gets you nothing."""
        if not await _enforce_rate_limit_async(request, "revision-free-claim"):
            return JSONResponse({"error": "rate_limited"}, status_code=429)
        try:
            body = await _read_json_capped(request)
        except Exception:
            return JSONResponse({"error": "invalid_json"}, status_code=400)
        raw = str((body or {}).get("email") or "").strip() if isinstance(body, dict) else ""
        if not raw or len(raw) > 200 or "@" not in raw:
            return JSONResponse({"ok": False, "message": "That email address does not look right."}, status_code=400)
        from latextools import upgrades as _upgrades
        canon = _buddy_canonical_email(raw)
        if not canon:
            return JSONResponse({"ok": False, "message": "That email address does not look right."}, status_code=400)
        now = _time_module.time()
        purchases = (review_spend_dict.get(canon) or {}).get("purchases") or []
        try:
            deep_session = _upgrades.claim_free_revision(review_spend_dict, purchases, now, {"at": now})
        except Exception:
            logger.exception("free revision claim failed")
            return JSONResponse({"ok": False, "message": "Something went wrong. Please try again later."}, status_code=500)
        if not deep_session:
            return JSONResponse(_FREE_REVISION_SENT)
        # Send to the address that paid for the Deep review, not to whatever spelling was typed.
        deep_entry = paper_tokens_dict.get(deep_session) or {}
        _deep_at = max((float(r.get("at") or 0) for r in purchases
                        if isinstance(r, dict) and r.get("session") == deep_session), default=now)
        to_addr = deep_entry.get("email") if isinstance(deep_entry, dict) else ""
        if not to_addr or _buddy_canonical_email(to_addr) != canon:
            to_addr = raw
        token = _gen_token()
        session_id = f"deep-free-revision:{_gen_token()}"
        paper_tokens_dict[session_id] = {
            "tokens": [token],
            "product_key": "revision-review",
            "product_cfg": PAID_PRODUCTS["revision-review"],
            "email": to_addr[:200],
            "amount_paid": 0,
            "source": "deep-free-revision",
            "deep_session": deep_session,
            "redeemed": False,
            "consumed_tokens": [],
            "created_at": now,
            # The claim is one per Deep review and permanent, so the link lasts until the 30-day window closes
            # (never less than the usual 7 days): an author can claim early and upload the revision later.
            "expires_at": max(now + PAPER_TOKEN_TTL_SECONDS, _deep_at + _upgrades.FREE_REVISION_WINDOW_SECONDS),
        }
        paper_token_index_dict[token] = session_id
        claim_key = f"{_upgrades.FREE_REVISION_CLAIM_PREFIX}{deep_session}"
        review_spend_dict[claim_key] = {"at": now, "session_id": session_id}
        import httpx as _hx
        from latextools import delivery as _delivery
        try:
            async with _hx.AsyncClient(timeout=10.0) as c:
                result = await _delivery.send_email(
                    c, to=to_addr, subject="Your free Revision Review",
                    html=_delivery.html_free_revision_link(
                        link=_purchase_start_link(session_id, paper_tokens_dict[session_id]),
                        expires_at=paper_tokens_dict[session_id]["expires_at"]),
                    tags=[{"name": "kind", "value": "deep-free-revision"}])
        except Exception:
            logger.exception("free revision email failed")
            result = {"status": "error"}
        if result.get("status") != "ok":
            # Undo so the buyer can ask again; the unsent token is withdrawn.
            paper_token_index_dict.pop(token, None)
            paper_tokens_dict.pop(session_id, None)
            review_spend_dict.pop(claim_key, None)
            return JSONResponse({"ok": False, "message": "The email did not go out. Please try again later."},
                                status_code=502)
        return JSONResponse(_FREE_REVISION_SENT)

    @api.post("/revision-review/submit")
    async def revision_review_submit(
        request: Request,
        token: str = Form(...),
        file: UploadFile = File(...),
        original_review_md: str = Form(...),
        email: str = Form(""),
    ):
        if not await _enforce_rate_limit_async(request, "revision-review"):
            return JSONResponse({"error": "rate_limited"}, status_code=429)
        if _too_large(request, core.MAX_PAPER_UPLOAD_BYTES):
            return JSONResponse({"error": "invalid", "detail": "File too large."}, status_code=400)
        session_id, entry = _lookup_token(token)
        if entry is None:
            return JSONResponse({"error": "unknown_token"}, status_code=404)
        if token in (entry.get("consumed_tokens") or []):
            return JSONResponse({"error": "already_used"}, status_code=409)
        _term_refusal = annual.term_refusal(_annual_store(), entry, _time_module.time())
        if _term_refusal:
            return JSONResponse({"error": _term_refusal}, status_code=410)
        if entry.get("expires_at", 0) and entry["expires_at"] < _time_module.time():
            _expire_token_entry(session_id, entry)
            return JSONResponse({"error": "expired"}, status_code=410)
        if (entry.get("product_cfg") or {}).get("category") != "revision-review":
            return JSONResponse({"error": "wrong_product"}, status_code=400)
        if not original_review_md or len(original_review_md) > 120_000:
            return JSONResponse({"error": "invalid", "detail": "Original review required (≤ 120k chars)."}, status_code=400)
        try:
            data = await _read_capped(file, core.MAX_PAPER_UPLOAD_BYTES)
        except _UploadTooLarge:
            return JSONResponse({"error": "invalid", "detail": "File too large."}, status_code=400)
        try:
            core.validate_paper_upload(file.filename or "", len(data))
        except core.ValidationError as e:
            return _invalid(e)
        if not data.startswith(b"%PDF-"):
            return JSONResponse({"error": "invalid", "detail": "File is not a valid PDF."}, status_code=400)
        claimed = await _start_adjacent(token, session_id, entry, product="revision-review", spawn_kwargs={
            "pdf_bytes": data,
            "original_review_md": original_review_md,
            "deliver_email": email if email and "@" in email else "",
        })
        if claimed == "already_used":
            return JSONResponse({"error": "already_used"}, status_code=409)
        if claimed == "spawn_failed":
            return JSONResponse(
                {"error": "spawn_failed", "detail": "Could not start the review. Your token has not been used — please try again."},
                status_code=500,
            )
        return JSONResponse({"token": token, "status_url": f"/paper-review/status?token={token}"})

    @api.post("/response-review/submit")
    async def response_review_submit(
        request: Request,
        token: str = Form(...),
        file: UploadFile = File(...),
        reviewer_comments: str = Form(...),
        author_response: str = Form(...),
        email: str = Form(""),
    ):
        if not await _enforce_rate_limit_async(request, "response-review"):
            return JSONResponse({"error": "rate_limited"}, status_code=429)
        if _too_large(request, core.MAX_PAPER_UPLOAD_BYTES):
            return JSONResponse({"error": "invalid", "detail": "File too large."}, status_code=400)
        session_id, entry = _lookup_token(token)
        if entry is None:
            return JSONResponse({"error": "unknown_token"}, status_code=404)
        if token in (entry.get("consumed_tokens") or []):
            return JSONResponse({"error": "already_used"}, status_code=409)
        _term_refusal = annual.term_refusal(_annual_store(), entry, _time_module.time())
        if _term_refusal:
            return JSONResponse({"error": _term_refusal}, status_code=410)
        if entry.get("expires_at", 0) and entry["expires_at"] < _time_module.time():
            _expire_token_entry(session_id, entry)
            return JSONResponse({"error": "expired"}, status_code=410)
        if (entry.get("product_cfg") or {}).get("category") != "response-review":
            return JSONResponse({"error": "wrong_product"}, status_code=400)
        if not reviewer_comments or len(reviewer_comments) > 60_000:
            return JSONResponse({"error": "invalid", "detail": "Reviewer comments required (≤ 60k)."}, status_code=400)
        if not author_response or len(author_response) > 60_000:
            return JSONResponse({"error": "invalid", "detail": "Author response required (≤ 60k)."}, status_code=400)
        try:
            data = await _read_capped(file, core.MAX_PAPER_UPLOAD_BYTES)
        except _UploadTooLarge:
            return JSONResponse({"error": "invalid", "detail": "File too large."}, status_code=400)
        try:
            core.validate_paper_upload(file.filename or "", len(data))
        except core.ValidationError as e:
            return _invalid(e)
        if not data.startswith(b"%PDF-"):
            return JSONResponse({"error": "invalid", "detail": "File is not a valid PDF."}, status_code=400)
        claimed = await _start_adjacent(token, session_id, entry, product="response-review", spawn_kwargs={
            "pdf_bytes": data,
            "reviewer_comments": reviewer_comments,
            "author_response": author_response,
            "deliver_email": email if email and "@" in email else "",
        })
        if claimed == "already_used":
            return JSONResponse({"error": "already_used"}, status_code=409)
        if claimed == "spawn_failed":
            return JSONResponse(
                {"error": "spawn_failed", "detail": "Could not start the review. Your token has not been used — please try again."},
                status_code=500,
            )
        return JSONResponse({"token": token, "status_url": f"/paper-review/status?token={token}"})

    @api.post("/response-review/draft/submit")
    async def response_draft_submit(
        request: Request,
        token: str = Form(...),
        file: UploadFile = File(...),
        reviewer_comments: str = Form(...),
        revised_file: UploadFile | None = File(None),
        author_notes: str = Form(""),
        email: str = Form(""),
    ):
        """Response letter drafting (2026-11-13, latextools/response_draft.py). The original manuscript and
        the reviewer comments are required; the revised manuscript is optional but is the only thing that
        lets a "we changed X" line be verified, so without it every change is a placeholder."""
        if not await _enforce_rate_limit_async(request, "response-draft"):
            return JSONResponse({"error": "rate_limited"}, status_code=429)
        # Two PDFs plus text fields can come in one request.
        if _too_large(request, 2 * core.MAX_PAPER_UPLOAD_BYTES + 256 * 1024):
            return JSONResponse({"error": "invalid", "detail": "Files too large."}, status_code=400)
        session_id, entry = _lookup_token(token)
        if entry is None:
            return JSONResponse({"error": "unknown_token"}, status_code=404)
        if token in (entry.get("consumed_tokens") or []):
            return JSONResponse({"error": "already_used"}, status_code=409)
        _term_refusal = annual.term_refusal(_annual_store(), entry, _time_module.time())
        if _term_refusal:
            return JSONResponse({"error": _term_refusal}, status_code=410)
        if entry.get("expires_at", 0) and entry["expires_at"] < _time_module.time():
            _expire_token_entry(session_id, entry)
            return JSONResponse({"error": "expired"}, status_code=410)
        if (entry.get("product_cfg") or {}).get("category") != "response-draft":
            return JSONResponse({"error": "wrong_product"}, status_code=400)
        if not reviewer_comments or len(reviewer_comments) > 60_000:
            return JSONResponse({"error": "invalid", "detail": "Reviewer comments required (≤ 60k)."}, status_code=400)
        if len(author_notes or "") > 60_000:
            return JSONResponse({"error": "invalid", "detail": "Notes too long (≤ 60k)."}, status_code=400)

        async def _read_pdf(upload: UploadFile, label: str):
            try:
                data = await _read_capped(upload, core.MAX_PAPER_UPLOAD_BYTES)
            except _UploadTooLarge:
                return None, JSONResponse({"error": "invalid", "detail": f"{label} too large."}, status_code=400)
            try:
                core.validate_paper_upload(upload.filename or "", len(data))
            except core.ValidationError as e:
                return None, _invalid(e)
            if not data.startswith(b"%PDF-"):
                return None, JSONResponse({"error": "invalid", "detail": f"{label} is not a valid PDF."}, status_code=400)
            return data, None

        data, err = await _read_pdf(file, "Original manuscript")
        if err is not None:
            return err
        revised = b""
        if revised_file is not None and (revised_file.filename or ""):
            revised, err = await _read_pdf(revised_file, "Revised manuscript")
            if err is not None:
                return err
        claimed = await _start_adjacent(token, session_id, entry, product="response-draft", spawn_kwargs={
            "pdf_bytes": data,
            "revised_pdf_bytes": revised,
            "reviewer_comments": reviewer_comments,
            "author_notes": author_notes or "",
            "deliver_email": email if email and "@" in email else "",
        })
        if claimed == "already_used":
            return JSONResponse({"error": "already_used"}, status_code=409)
        if claimed == "spawn_failed":
            return JSONResponse(
                {"error": "spawn_failed", "detail": "Could not start the draft. Your token has not been used — please try again."},
                status_code=500,
            )
        return JSONResponse({"token": token, "status_url": f"/paper-review/status?token={token}"})

    @api.post("/resume-review/submit")
    async def resume_review_submit(
        request: Request,
        token: str = Form(...),
        file: UploadFile = File(...),
        email: str = Form(""),
    ):
        """First non-academic paid product — see latextools/resume_review.py.
        Same token/claim/spawn shape as the other adjacent tools above;
        the only real difference is accepting PDF or DOCX (core.RESUME_
        ALLOWED_EXTENSIONS) instead of PDF-only."""
        if not await _enforce_rate_limit_async(request, "resume-review"):
            return JSONResponse({"error": "rate_limited"}, status_code=429)
        if _too_large(request, core.MAX_PAPER_UPLOAD_BYTES):
            return JSONResponse({"error": "invalid", "detail": "File too large."}, status_code=400)
        session_id, entry = _lookup_token(token)
        if entry is None:
            return JSONResponse({"error": "unknown_token"}, status_code=404)
        if token in (entry.get("consumed_tokens") or []):
            return JSONResponse({"error": "already_used"}, status_code=409)
        _term_refusal = annual.term_refusal(_annual_store(), entry, _time_module.time())
        if _term_refusal:
            return JSONResponse({"error": _term_refusal}, status_code=410)
        if entry.get("expires_at", 0) and entry["expires_at"] < _time_module.time():
            _expire_token_entry(session_id, entry)
            return JSONResponse({"error": "expired"}, status_code=410)
        if (entry.get("product_cfg") or {}).get("category") != "resume-review":
            return JSONResponse({"error": "wrong_product"}, status_code=400)
        try:
            data = await _read_capped(file, core.MAX_PAPER_UPLOAD_BYTES)
        except _UploadTooLarge:
            return JSONResponse({"error": "invalid", "detail": "File too large."}, status_code=400)
        filename = file.filename or "resume.pdf"
        try:
            core.validate_resume_upload(filename, len(data))
        except core.ValidationError as e:
            return _invalid(e)
        if not core.doc2md_signature_ok(filename, data):
            return JSONResponse({"error": "invalid", "detail": "File doesn't match its extension."}, status_code=400)
        claimed = await _start_adjacent(token, session_id, entry, product="resume-review", spawn_kwargs={
            "pdf_bytes": data,
            "resume_filename": filename,
            "deliver_email": email if email and "@" in email else "",
        })
        if claimed == "already_used":
            return JSONResponse({"error": "already_used"}, status_code=409)
        if claimed == "spawn_failed":
            return JSONResponse(
                {"error": "spawn_failed", "detail": "Could not start the review. Your token has not been used — please try again."},
                status_code=500,
            )
        return JSONResponse({"token": token, "status_url": f"/paper-review/status?token={token}"})

    # ------------------------------------------------------------------
    # /prose-review/submit — Wording Review ($12 up to 12,000 words, $24 up to 40,000)
    # ------------------------------------------------------------------
    @api.post("/prose-review/submit")
    async def prose_review_submit(
        request: Request,
        token: str = Form(...),
        file: UploadFile = File(...),
        mode: str = Form("track"),
        email: str = Form(""),
    ):
        """Sentence edits that remove AI-sounding wording (latextools/prose_review.py). Length, file type and pending
        tracked changes are checked here, before the token is used, so a buyer who sent the wrong file keeps it."""
        if not await _enforce_rate_limit_async(request, "prose-review"):
            return JSONResponse({"error": "rate_limited"}, status_code=429)
        if _too_large(request, core.MAX_PAPER_UPLOAD_BYTES):
            return JSONResponse({"error": "invalid", "detail": "File too large."}, status_code=400)
        session_id, entry = _lookup_token(token)
        if entry is None:
            return JSONResponse({"error": "unknown_token"}, status_code=404)
        if token in (entry.get("consumed_tokens") or []):
            return JSONResponse({"error": "already_used"}, status_code=409)
        if entry.get("expires_at", 0) and entry["expires_at"] < _time_module.time():
            _expire_token_entry(session_id, entry)
            return JSONResponse({"error": "expired"}, status_code=410)
        cfg = entry.get("product_cfg") or {}
        if cfg.get("category") != "prose-review":
            return JSONResponse({"error": "wrong_product"}, status_code=400)
        if mode not in ("track", "comment", "list"):
            mode = "track"
        try:
            data = await _read_capped(file, core.MAX_PAPER_UPLOAD_BYTES)
        except _UploadTooLarge:
            return JSONResponse({"error": "invalid", "detail": "File too large."}, status_code=400)
        filename = file.filename or "manuscript.docx"
        try:
            words = core.validate_prose_upload(filename, data)
        except core.ValidationError as e:
            return _invalid(e)
        max_words = int(cfg.get("max_words") or 12000)
        if words > max_words:
            return JSONResponse({"error": "invalid", "detail": (
                f"This file has about {words:,} words of prose; your order covers up to {max_words:,}. "
                + ("Buy the 40,000-word review, or send one chapter at a time." if max_words < 40000
                   else "Send it one part at a time."))}, status_code=400)
        if words < 150:
            return JSONResponse({"error": "invalid", "detail":
                "That file has under 150 words of prose. Send the draft itself."}, status_code=400)
        product = "prose-review-long" if max_words > 12000 else "prose-review"
        claimed = await _start_adjacent(token, session_id, entry, product=product, spawn_kwargs={
            "pdf_bytes": data,
            "resume_filename": filename,
            "prose_mode": mode,
            "prose_max_words": max_words,
            "deliver_email": email if email and "@" in email else "",
        })
        if claimed == "already_used":
            return JSONResponse({"error": "already_used"}, status_code=409)
        if claimed == "spawn_failed":
            return JSONResponse(
                {"error": "spawn_failed", "detail": "Could not start the review. Your order has not been used; please try again."},
                status_code=500,
            )
        return JSONResponse({"token": token, "status_url": f"/paper-review/status?token={token}"})

    # ------------------------------------------------------------------
    # /paper-review/invoice — generate Stripe invoice for a session
    # ------------------------------------------------------------------
    @api.post("/paper-review/invoice")
    async def paper_review_invoice(request: Request):
        """Use the Stripe Invoices API to issue one PDF invoice, marked as
        paid, for a past Checkout session, then email it once via Resend.
        Asking again returns the same invoice. The caller provides the Stripe session_id and (optionally)
        an institutional tax-ID line to append. For a multi-review order the invoice is only emailed to the
        buyer; the response carries no link to it."""
        if not await _enforce_rate_limit_async(request, "paper-review-invoice"):
            return JSONResponse({"error": "rate_limited"}, status_code=429)
        try:
            payload = await _read_json_capped(request)
        except Exception:
            return JSONResponse({"error": "invalid_json"}, status_code=400)
        session_id = (payload or {}).get("session_id", "")
        tax_id_line = str(payload.get("tax_id_line") or "")[:200]
        token = (payload or {}).get("token", "")
        if not session_id or not isinstance(session_id, str):
            return JSONResponse({"error": "missing_session_id"}, status_code=400)
        if not token or not isinstance(token, str):
            return JSONResponse({"error": "missing_token"}, status_code=400)

        # We require the session_id be one we have on record
        token_entry = paper_tokens_dict.get(session_id)
        if not token_entry:
            return JSONResponse({"error": "unknown_session"}, status_code=404)

        # session_id alone is not sufficient authorization: it is embedded
        # in the post-checkout success URL and can leak via browser
        # history/Referer/screenshots (see the comment on /paper-review/status
        # above). Require proof of possession of the associated job token,
        # matching the bar every submit/redeem endpoint already enforces.
        if token not in (token_entry.get("tokens") or []):
            return JSONResponse({"error": "invalid_token"}, status_code=403)

        if not _stripe_account.lookup_keys():
            return JSONResponse(
                {"error": "misconfigured", "detail": "STRIPE_SECRET_KEY not set on web function."},
                status_code=500,
            )

        import httpx as _httpx
        import urllib.parse as _ulp

        # Look up the Checkout Session to find customer + amount
        async with _httpx.AsyncClient(timeout=15.0) as client:
            try:
                # The session lives in one account; try each key and keep using the one that found it, so the
                # customer and invoice below are created in that same account.
                resp, stripe_key = await _stripe_account.fetch_any(
                    client, "GET",
                    f"https://api.stripe.com/v1/checkout/sessions/{_ulp.quote(session_id, safe='')}",
                )
                if resp.status_code != 200:
                    logger.error("stripe checkout session lookup failed: %s", resp.text[:300])
                    return JSONResponse({"error": "stripe_lookup_failed"}, status_code=502)
                session = resp.json()
            except Exception:
                logger.exception("stripe checkout session lookup unreachable")
                return JSONResponse({"error": "stripe_unreachable"}, status_code=502)

            if session.get("payment_status") not in ("paid", "no_payment_required"):
                return JSONResponse(
                    {"error": "not_paid", "detail": "This order has not been paid yet, so there is no invoice for it."},
                    status_code=409,
                )
            customer_email = (
                (session.get("customer_details") or {}).get("email")
                or session.get("customer_email")
                or token_entry.get("email", "")
            )
            amount_total = session.get("amount_total") or 0

            def _remember(**fields):
                # Re-read first: a redeem or a reissue may have written this record while Stripe was answering.
                latest = paper_tokens_dict.get(session_id)
                if isinstance(latest, dict):
                    paper_tokens_dict[session_id] = {**latest, **fields}

            from latextools import paid_invoice as _paid_invoice
            try:
                invoice, already_issued = await _paid_invoice.ensure_paid_invoice(
                    client, stripe_key, session_id=session_id, session=session, email=customer_email,
                    tax_id_line=tax_id_line, invoice_id=token_entry.get("invoice_id") or "",
                    save_id=lambda iid: _remember(invoice_id=iid, invoice_emailed=False),
                )
            except _paid_invoice.InvoiceError as err:
                return JSONResponse({"error": str(err)}, status_code=502)
            except Exception:
                logger.exception("stripe invoice step failed")
                return JSONResponse({"error": "stripe_unreachable"}, status_code=502)

            invoice_id = invoice.get("id")
            invoice_pdf = invoice.get("invoice_pdf")
            hosted_invoice_url = invoice.get("hosted_invoice_url")
            emailed = already_issued and bool(token_entry.get("invoice_emailed"))
            _email_result = None

            # Email it, once
            if customer_email and invoice_pdf and not emailed:
                from latextools import delivery as _delivery
                try:
                    _email_result = await _delivery.send_email(
                        client,
                        to=customer_email,
                        subject="Your Purplelink invoice",
                        html=_delivery.html_invoice_ready(
                            invoice_url=invoice_pdf,
                            amount_cents=amount_total,
                        ),
                        tags=[{"name": "type", "value": "invoice"}],
                    )
                    if _email_result.get("status") != "ok":
                        logger.warning(
                            "invoice email not sent for invoice_id=%s: %s",
                            invoice_id, _email_result,
                        )
                    else:
                        _remember(invoice_emailed=True)
                except Exception:
                    logger.exception("invoice email failed")

        links = {"invoice_pdf": invoice_pdf, "hosted_invoice_url": hosted_invoice_url}
        if _is_multi_review(token_entry):
            if not (emailed or (_email_result or {}).get("status") == "ok"):
                return JSONResponse({"error": "email_failed"}, status_code=502)
            links = {"emailed": True}

        return JSONResponse({
            "status": "ok",
            **links,
            "amount": amount_total,
            "already_issued": already_issued,
            # a finalized invoice cannot be edited; the page tells the buyer how to get the line added
            "tax_line_not_added": bool(already_issued and tax_id_line and tax_id_line not in (invoice.get("footer") or "")),
        })

    return api


# ---------------------------------------------------------------------------
# Scheduled cleanup — proactive TTL sweep for paper_tokens_dict.
#
# The `expires_at` check inside /redeem-session and /submit (see
# _expire_token_entry above) only purges an entry when someone actually
# hits one of those endpoints for it. A token the buyer never redeems or
# submits is never touched again, so its entry (email, product_cfg,
# tokens, amount_paid, created_at) would otherwise sit in Modal Dict
# storage forever — a much weaker guarantee than "tokens expire after 7
# days" implies if read as a retention/deletion promise. This cron
# actively deletes any entry whose `expires_at` has passed, regardless of
# whether it was ever revisited.
# ---------------------------------------------------------------------------

# Plain function (not a Modal scheduled function): invoked by the merged
# `lifecycle_email_sweep` cron so all three paper-review cleanup jobs share one
# scheduled slot (Modal's 5-scheduled-function cap). Tests call it directly.
# Unused volume-pack tokens never expire, but modal.Dict evicts an entry that
# goes unread and unwritten for 7 days. A pack's durable copy on the Volume
# (paper_tokens_dict is a DurableDict) is what keeps it; writing the entry back
# once a day from the sweep also refreshes its token index entries.
# A pack whose tokens are all used is deleted once it is PACK_SPENT_RETENTION_DAYS
# old, so the buyer's email isn't kept forever.
PACK_SPENT_RETENTION_DAYS = 30


def _keep_pack_alive(session_id: str, entry: dict, now: float) -> None:
    tokens = entry.get("tokens") or []
    consumed = set(entry.get("consumed_tokens") or [])
    created_at = entry.get("created_at", now) or now
    term_end = entry.get("term_ends_at") or 0
    plan_over = bool(term_end) and now - term_end > PACK_SPENT_RETENTION_DAYS * 86400   # a plan year that ended
    # A Publication Pack root is not deleted while one of its sibling entries (revision, draft) still exists: the
    # root holds the list of siblings that the success page and the order revoke use.
    _pack_waits = bool(entry.get("pack_siblings")) and not plan_over and lab.pack_has_live_sibling(_annual_store(), entry)
    if not _pack_waits and tokens and (plan_over or (consumed.issuperset(tokens) and now - created_at > PACK_SPENT_RETENTION_DAYS * 86400)):
        for tok in tokens:
            try:
                del paper_token_index_dict[tok]
            except Exception:
                pass
        try:
            del paper_tokens_dict[session_id]
        except Exception:
            pass
        return
    try:
        paper_tokens_dict[session_id] = entry
        for tok in tokens:
            if tok not in consumed:
                paper_token_index_dict[tok] = session_id
    except Exception:
        logger.exception("keep-alive write failed for pack %s", session_id[:12])


# ---------------------------------------------------------------------------
# Annual plan helpers (module level so the daily cron can use them; tests patch these names).
# ---------------------------------------------------------------------------
from types import SimpleNamespace as _NS


def _buddy_canonical_email(raw: str):
    from latextools.buddy import canonical_email
    return canonical_email(raw)


def _annual_store():
    return _NS(plans=annual_plans_dict, tokens=paper_tokens_dict, index=paper_token_index_dict,
               claims=paper_token_claims_dict, referred=referral_rewards_dict)


def _annual_gen_token() -> str:
    import secrets as _s
    return _s.token_urlsafe(32)


def _annual_secret() -> str:
    return os.environ.get("SUBSCRIBE_SECRET", "")


async def _annual_fetch_subscription(subscription_id: str):
    """The live subscription from Stripe as annual.snapshot_from_stripe() output, or None when it cannot be read."""
    if not _stripe_account.lookup_keys():
        # Every plan is then skipped by the daily sweep (no reminders, no missed renewals picked up).
        logger.error("annual: no Stripe key configured; subscription %s not read", str(subscription_id)[:20])
        return None
    if not isinstance(subscription_id, str) or not subscription_id.startswith("sub_"):
        logger.warning("annual: plan has no usable subscription id (%r); not read", str(subscription_id)[:20])
        return None
    import httpx
    try:
        async with httpx.AsyncClient(timeout=15.0) as c:
            r, _key = await _stripe_account.fetch_any(
                c, "GET", f"https://api.stripe.com/v1/subscriptions/{subscription_id}",
                params={"expand[]": "latest_invoice"})
        if r.status_code != 200:
            logger.warning("annual: Stripe answered %d for subscription %s; plan skipped this pass",
                           r.status_code, subscription_id[:20])
            return None
        return annual.snapshot_from_stripe(r.json())
    except Exception:
        logger.exception("annual: Stripe subscription read failed")
        return None


async def _annual_set_cancel(subscription_id: str, cancel: bool) -> bool:
    """Set cancel_at_period_end on the subscription. True when Stripe accepted it."""
    if not _stripe_account.lookup_keys() or not isinstance(subscription_id, str) or not subscription_id.startswith("sub_"):
        return False
    import httpx
    try:
        async with httpx.AsyncClient(timeout=15.0) as c:
            r, _key = await _stripe_account.fetch_any(
                c, "POST", f"https://api.stripe.com/v1/subscriptions/{subscription_id}",
                data={"cancel_at_period_end": "true" if cancel else "false"})
        return r.status_code == 200
    except Exception:
        logger.exception("annual: Stripe cancel update failed")
        return False


async def _annual_send(to: str, subject: str, html: str, tag: str) -> dict:
    from latextools import delivery as _delivery
    import httpx
    try:
        async with httpx.AsyncClient(timeout=10.0) as c:
            return await _delivery.send_email(c, to=to, subject=subject, html=html,
                                              tags=[{"name": "product", "value": annual.ANNUAL_PRODUCT},
                                                    {"name": "type", "value": tag}])
    except Exception:
        logger.exception("annual: email send failed")
        return {"status": "error"}


async def _annual_send_welcome(plan: dict, tokens: list, renewed: bool) -> None:
    """The plan email: the 12 tokens, the date, a fresh plan link. Mints a new link, so the nonce stays current."""
    link = annual.plan_link(_annual_secret(), plan)
    end = annual.date_label(plan["period_end"])
    res = await _annual_send(
        plan["email"], "Your plan has renewed: 12 new reviews" if renewed else "Your year of reviews",
        annual.html_plan_welcome(tokens=tokens, end_label=end, link=link, renewed=renewed),
        "annual_renewed" if renewed else "annual_welcome")
    if res.get("status") != "ok":
        logger.error("annual welcome email not sent for plan %s: %s", plan.get("plan_id"), res)


async def _annual_on_renewed(res: dict) -> None:
    await _annual_send_welcome(res["plan"], res.get("tokens") or [], renewed=True)


async def _annual_renew_from_stripe(subscription_id: str) -> dict:
    """Re-read Stripe, and mint the new year if it was paid. Shared by the invoice.paid webhook, the lazy path
    (plan or upload page) and the daily loop. Idempotent (annual.renew takes an atomic claim)."""
    snap = await _annual_fetch_subscription(subscription_id)
    if not snap:
        return {"ok": False, "reason": "stripe_unreadable", "minted": False}
    res = annual.renew(_annual_store(), snap, cfg=PAID_PRODUCTS[annual.ANNUAL_PRODUCT],
                       gen_token=_annual_gen_token, now=time.time())
    if res.get("minted"):
        await _annual_on_renewed(res)
    return res


async def _annual_current_entry(session_id: str, entry: dict):
    """For a plan entry looked up by its first session id: the entry for the current paid year. When the stored
    term has passed, ask Stripe first (the lazy renewal path, in case the invoice.paid webhook was missed)."""
    plan = annual_plans_dict.get(entry.get("plan_id"))
    if not isinstance(plan, dict):
        return session_id, entry
    if plan.get("period_end", 0) < time.time() and not plan.get("revoked") and not plan.get("ended"):
        await _annual_renew_from_stripe(plan["subscription_id"])
        plan = annual_plans_dict.get(plan["plan_id"]) or plan
    key = plan.get("period_key")
    if key and key != session_id:
        current = paper_tokens_dict.get(key)
        if isinstance(current, dict):
            return key, current
    return session_id, entry


async def _annual_sweep_async() -> dict:
    return await annual.run_sweep(
        _annual_store(), now=time.time(), secret=_annual_secret(), cfg=PAID_PRODUCTS[annual.ANNUAL_PRODUCT],
        gen_token=_annual_gen_token, canonical_email=_buddy_canonical_email,
        fetch_subscription=_annual_fetch_subscription,
        send_email=lambda **kw: _annual_send(kw["to"], kw["subject"], kw["html"], kw["tag"]),
        on_renewed=_annual_on_renewed)


# Plain function (not a scheduled one): invoked by lifecycle_email_sweep, which owns the 14:00 UTC slot (Modal's
# 5-scheduled-function cap). Separate from the lifecycle loop on purpose: that loop drops opted-out buyers, and
# a renewal reminder must still go to them.
def annual_plan_sweep() -> dict:
    import asyncio
    return asyncio.run(_annual_sweep_async())


# ---------------------------------------------------------------------------
# Lab plans (latextools/lab.py): same shape as the annual helpers above, kept separate so tests patch them apart.
# ---------------------------------------------------------------------------

async def _lab_fetch_subscription(subscription_id: str):
    """The live subscription from Stripe as lab.snapshot_from_stripe() output, or None when it cannot be read."""
    if not _stripe_account.lookup_keys():
        # Every plan is then skipped by the daily sweep (no reminders, no missed renewals picked up).
        logger.error("lab: no Stripe key configured; subscription %s not read", str(subscription_id)[:20])
        return None
    if not isinstance(subscription_id, str) or not subscription_id.startswith("sub_"):
        logger.warning("lab: plan has no usable subscription id (%r); not read", str(subscription_id)[:20])
        return None
    import httpx
    try:
        async with httpx.AsyncClient(timeout=15.0) as c:
            r, _key = await _stripe_account.fetch_any(
                c, "GET", f"https://api.stripe.com/v1/subscriptions/{subscription_id}",
                params={"expand[]": "latest_invoice"})
        if r.status_code != 200:
            logger.warning("lab: Stripe answered %d for subscription %s; plan skipped this pass",
                           r.status_code, subscription_id[:20])
            return None
        return lab.snapshot_from_stripe(r.json())
    except Exception:
        logger.exception("lab: Stripe subscription read failed")
        return None


async def _lab_set_cancel(subscription_id: str, cancel: bool) -> bool:
    """Set cancel_at_period_end on a lab subscription. True when Stripe accepted it."""
    return await _annual_set_cancel(subscription_id, cancel)


async def _lab_send(to: str, subject: str, html: str, tag: str) -> dict:
    from latextools import delivery as _delivery
    import httpx
    try:
        async with httpx.AsyncClient(timeout=10.0) as c:
            return await _delivery.send_email(c, to=to, subject=subject, html=html,
                                              tags=[{"name": "product", "value": "lab-plan"},
                                                    {"name": "type", "value": tag}])
    except Exception:
        logger.exception("lab: email send failed")
        return {"status": "error"}


async def _lab_sweep_async() -> dict:
    return await lab.run_sweep(
        _annual_store(), now=time.time(), secret=_annual_secret(), gen_token=_annual_gen_token,
        fetch_subscription=_lab_fetch_subscription,
        send_email=lambda **kw: _lab_send(kw["to"], kw["subject"], kw["html"], kw["tag"]))


# Plain function (not a scheduled one): invoked by lifecycle_email_sweep, after the annual and referral sweeps, in
# its own try so a lab problem never stops them (Modal's 5-scheduled-function cap).
def lab_plan_sweep() -> dict:
    import asyncio
    return asyncio.run(_lab_sweep_async())


# ---------------------------------------------------------------------------
# Referral rewards (latextools/referrals.py): module level so the daily cron and tests can use them.
# ---------------------------------------------------------------------------

def _referral_store():
    return _NS(rewards=referral_rewards_dict, ledger=buyer_ledger_dict, tokens=paper_tokens_dict,
               index=paper_token_index_dict)


async def _referral_fetch_charge(session_id: str):
    """{refunded, disputed, fingerprint} for a paid Checkout Session, or None when Stripe cannot be read."""
    from latextools import referrals as _referrals
    if not _stripe_account.lookup_keys() or not isinstance(session_id, str) or not session_id.startswith("cs_"):
        return None
    import httpx
    try:
        async with httpx.AsyncClient(timeout=15.0) as c:
            r, _key = await _stripe_account.fetch_any(
                c, "GET", f"https://api.stripe.com/v1/checkout/sessions/{session_id}",
                params={"expand[]": "payment_intent.latest_charge"})
        if r.status_code != 200:
            return None
        return _referrals.charge_state(r.json())
    except Exception:
        logger.exception("referral: Stripe session read failed")
        return None


async def _referral_send(to: str, subject: str, html: str, tag: str) -> dict:
    from latextools import delivery as _delivery
    import httpx
    try:
        async with httpx.AsyncClient(timeout=10.0) as c:
            return await _delivery.send_email(c, to=to, subject=subject, html=html,
                                              tags=[{"name": "type", "value": tag}])
    except Exception:
        logger.exception("referral: email send failed")
        return {"status": "error"}


async def _referral_sweep_async() -> dict:
    from latextools import referrals as _referrals
    # Same opt-out the lifecycle emails honour: one unsubscribe stops every purchase follow-up. The token is
    # still minted (it is the referrer's), only the email is skipped.
    return await _referrals.run_sweep(
        _referral_store(), now=time.time(), canonical_email=_buddy_canonical_email, gen_token=_annual_gen_token,
        fetch_charge=_referral_fetch_charge, referral_code_for=_paper_referral_code,
        send_email=lambda **kw: _referral_send(kw["to"], kw["subject"], kw["html"], kw["tag"]),
        opted_out=lambda e: bool(lifecycle_optout_dict.get(_email_key(e))))


def referral_reward_sweep() -> dict:
    import asyncio
    return asyncio.run(_referral_sweep_async())


def sweep_expired_paper_tokens() -> int:
    """Delete paper_tokens_dict (+ paper_token_index_dict) entries whose
    expires_at has passed. Returns the number of entries purged."""
    import time as _time

    now = _time.time()
    purged = 0
    for session_id, entry in list(paper_tokens_dict.items()):
        if not isinstance(entry, dict):
            continue
        expires_at = entry.get("expires_at", 0)
        if not expires_at:
            _keep_pack_alive(session_id, entry, now)
            continue
        if expires_at >= now:
            continue
        for tok in (entry.get("tokens") or []):
            try:
                del paper_token_index_dict[tok]
            except Exception:
                pass
        try:
            del paper_tokens_dict[session_id]
        except Exception:
            pass
        else:
            purged += 1
    if purged:
        logger.info("sweep_expired_paper_tokens purged %d expired entr%s", purged, "y" if purged == 1 else "ies")
    return purged


# ---------------------------------------------------------------------------
# Scheduled cleanup — proactive TTL sweep for paper_jobs_dict.
#
# /paper-review/status keeps a completed job around for
# PAPER_RESULT_GRACE_SECONDS after first delivery (see `delivered_at`) so a
# refresh, a second tab, or a dropped response doesn't permanently lose a
# paid result, and reaps it itself once that window elapses *if the token
# is polled again*. Jobs that ended in status == "error" (pipeline
# exception, empty result_md), or a delivered job that is never polled
# again after its grace window, are never touched by that inline path and
# would otherwise sit in paper_jobs_dict indefinitely — PAPER_JOB_TTL_SECONDS
# was previously just documentation, not an enforced limit. This cron
# actively deletes any job entry whose grace window (if delivered) or
# overall TTL (if not) has elapsed, regardless of whether it was ever
# polled again. Error entries carry no manuscript text (only status
# metadata + a truncated exception string), so this is a lower-severity
# cleanup than the token sweep above, but it should still happen.
# ---------------------------------------------------------------------------

# Plain function (not a Modal scheduled function): invoked by lifecycle_email_sweep.
def sweep_stale_paper_jobs() -> int:
    """Delete results past their retention window and settle jobs that never finished. Returns how many were deleted.

    - Delivered: deleted PAPER_RESULT_GRACE_SECONDS after the first view.
    - Finished but never opened: deleted PAPER_JOB_TTL_SECONDS after it started. This runs daily, so the last copy is
      gone within 48 hours, which is what the privacy page promises.
    - Failed: deleted PAPER_JOB_TTL_SECONDS after it failed. An unsent failure email is tried again first.
    - Never finished: a job that is still "running" long after the pipelines' own time limit, or "queued" for a day,
      was killed before any handler ran. It becomes a failed job: replacement token and one email. A younger job is
      never touched.
    """
    import asyncio as _asyncio
    import time as _time

    now = _time.time()
    purged = 0
    for token, entry in list(paper_jobs_dict.items()):
        if not isinstance(entry, dict):
            continue
        status = entry.get("status")
        started_at, finished_at = entry.get("started_at"), entry.get("finished_at")
        if entry.get("delivered_at") is not None:
            if (now - entry["delivered_at"]) < PAPER_RESULT_GRACE_SECONDS:
                continue
        elif status == "done":
            since = started_at or finished_at
            if since and (now - since) < PAPER_JOB_TTL_SECONDS:
                continue
        elif status == "error":
            if entry.get("failure_email") == "unsent":
                _asyncio.run(_send_failure_email(token, entry))
            since = finished_at or started_at
            if since and (now - since) < PAPER_JOB_TTL_SECONDS:
                continue
        else:
            if not started_at:
                paper_jobs_dict[token] = {**entry, "started_at": now}
                continue
            if (now - started_at) < (PAPER_JOB_TTL_SECONDS if status == "queued" else PAPER_JOB_DEAD_SECONDS):
                continue
            if paper_jobs_dict.get(token) != entry:
                continue   # it moved since the list was read, so it is alive
            failed = _fail_job(token, {**entry, "error": "pipeline_failed"})
            logger.error(
                "paid job never finished: token=%s status=%s started %.0f h ago; replacement token %s",
                str(token)[:12], status, (now - started_at) / 3600,
                "issued" if failed.get("replacement_token") else "NOT issued",
            )
            _asyncio.run(_send_failure_email(token, failed))
            continue
        try:
            del paper_jobs_dict[token]
        except Exception:
            pass
        else:
            purged += 1
    if purged:
        logger.info("sweep_stale_paper_jobs purged %d stale job entr%s", purged, "y" if purged == 1 else "ies")
    return purged


# ---------------------------------------------------------------------------
# Scheduled lifecycle-email sequence — post-purchase tips, then a review
# request, then an eventual win-back nudge. One stage per run per customer;
# advances customer_lifecycle_dict[session_id]["last_stage_sent"] so a
# customer is never sent the same stage twice, and stops entirely once
# lifecycle_optout_dict[email] is set (checked fresh on every send, not just
# at signup, so an opt-out always takes effect on the next scheduled run).
# See /privacy/ for the disclosure this sequence is scoped to.
# ---------------------------------------------------------------------------

LIFECYCLE_STAGES = [
    # (stage_name, days_after_purchase, template_fn_name)
    ("tips", 3, "html_lifecycle_tips"),
    ("review_request", 14, "html_lifecycle_review_request"),
    ("winback", 90, "html_lifecycle_winback"),
]
LIFECYCLE_STAGE_ORDER = [s[0] for s in LIFECYCLE_STAGES]

# ModernTex buyers get two emails and no win-back: feature tips once they have
# used the app for a few days, and one note on pre-submission checks at three
# weeks. Registered by the Stripe webhook via /lifecycle/register.
MTX_LIFECYCLE_STAGES = [
    ("mtx_tips", 3, "html_lifecycle_mtx_tips"),
    ("mtx_before_submit", 21, "html_lifecycle_mtx_before_submit"),
]
# Entries written before this map existed carry no "product" and are Paper
# Review purchases.
# Someone who asked for trial emails next to the ModernTex download (not a
# purchase). The setup email goes out at sign-up; buying closes the sequence.
TRIAL_LIFECYCLE_STAGES = [
    ("trial_setup", 0, "html_lifecycle_trial_setup"),
    ("trial_features", 4, "html_lifecycle_trial_features"),
    ("trial_ending", 6, "html_lifecycle_trial_ending"),
]
# Someone who entered a submission deadline on the free checklist: one email
# a week before it. The entry's purchased_at is set to that send time.
DEADLINE_LIFECYCLE_STAGES = [
    ("deadline_week", 0, "html_lifecycle_deadline_week"),
]
LIFECYCLE_STAGES_BY_PRODUCT = {
    "paper-review": LIFECYCLE_STAGES,
    "moderntex": MTX_LIFECYCLE_STAGES,
    "moderntex-trial": TRIAL_LIFECYCLE_STAGES,
    "deadline-reminder": DEADLINE_LIFECYCLE_STAGES,
}
# Lifecycle entries that record interest, not a purchase.
MODERNTEX_OWNER_PRODUCT = "moderntex-owner"
NON_PURCHASE_LIFECYCLE_PRODUCTS = {"moderntex-trial", "deadline-reminder", MODERNTEX_OWNER_PRODUCT}


def _trial_lifecycle_key(email: str) -> str:
    return "trial:" + email.strip().lower()


def _deadline_lifecycle_key(email: str) -> str:
    return "deadline:" + _email_key(email)


# "Owns ModernTex" markers, so /lifecycle/trial can ask by key instead of reading every lifecycle entry. One marker per
# address, kept exactly as long as that address has an active ModernTex purchase entry: /lifecycle/register adds it, the
# daily sweep adds any that are missing and removes the ones whose entry finished or opted out. It holds nothing the
# entry did not already hold. "owner-index:ready" says the sweep has built the markers once; until then the trial route
# still asks the long way, so the first day after this ships behaves as before.
_OWNER_PREFIX = "owner:moderntex:"
_OWNER_READY_KEY = "owner-index:ready"


def _owner_marker_key(email: str) -> str:
    return _OWNER_PREFIX + _email_key(email)


def _owner_marker(email: str, now: float) -> dict:
    return {"email": _email_key(email), "product": MODERNTEX_OWNER_PRODUCT, "purchased_at": now,
            "last_stage_sent": None, "last_sent_at": None}


def _reconcile_owner_markers(store, entries, optouts, now: float) -> dict:
    """Make the owner markers in `store` match `entries` (a snapshot of store.items()). Idempotent."""
    active = set()
    for _key, entry in entries:
        if isinstance(entry, dict) and entry.get("product") == "moderntex" and entry.get("email"):
            em = _email_key(entry["email"])
            if not optouts.get(em) and not _lifecycle_entry_finished(entry, now):
                active.add(em)
    added = removed = 0
    for em in active:
        if not store.get(_OWNER_PREFIX + em):
            store[_OWNER_PREFIX + em] = _owner_marker(em, now)
            added += 1
    for key, _entry in entries:
        if isinstance(key, str) and key.startswith(_OWNER_PREFIX) and key[len(_OWNER_PREFIX):] not in active:
            try:
                del store[key]
                removed += 1
            except KeyError:
                pass
    if not store.get(_OWNER_READY_KEY):
        store[_OWNER_READY_KEY] = {"email": "", "product": MODERNTEX_OWNER_PRODUCT, "purchased_at": now}
    return {"added": added, "removed": removed}


DEADLINE_MIN_DAYS_AHEAD = 2
DEADLINE_MAX_DAYS_AHEAD = 366
DEADLINE_LEAD_DAYS = 7


DEADLINE_KINDS = ("submission", "resubmission")


def _deadline_entry(email: str, deadline_iso: str, venue: str, now: float, kind: str = "submission"):
    """Build a deadline-reminder lifecycle entry, or return an error code.

    The reminder goes out DEADLINE_LEAD_DAYS before the deadline, or on the
    next sweep when the deadline is closer than that.
    """
    import datetime as _dt
    try:
        day = _dt.date.fromisoformat(str(deadline_iso or "")[:10])
    except ValueError:
        return None, "invalid_date"
    today = _dt.datetime.fromtimestamp(now, _dt.timezone.utc).date()
    ahead = (day - today).days
    if ahead < DEADLINE_MIN_DAYS_AHEAD or ahead > DEADLINE_MAX_DAYS_AHEAD:
        return None, "date_out_of_range"
    deadline_ts = _dt.datetime(day.year, day.month, day.day, tzinfo=_dt.timezone.utc).timestamp()
    send_at = max(now, deadline_ts - DEADLINE_LEAD_DAYS * 86400)
    clean_venue = " ".join(str(venue or "").split())[:80]
    return {
        "email": email,
        "product": "deadline-reminder",
        "manuscript_title": "",
        "venue": clean_venue,
        "deadline": day.isoformat(),
        "deadline_label": "%s %d %s" % (day.strftime("%A"), day.day, day.strftime("%B")),
        "kind": kind if kind in DEADLINE_KINDS else "submission",
        "purchased_at": send_at,
        "last_stage_sent": None,
        "last_sent_at": None,
    }, None
def _deadline_days_left(entry: dict, now: float):
    """Whole days from the sweep's UTC date to the deadline, or None if the entry has no date."""
    import datetime as _dt
    try:
        day = _dt.date.fromisoformat(str(entry.get("deadline") or "")[:10])
    except ValueError:
        return None
    return (day - _dt.datetime.fromtimestamp(now, _dt.timezone.utc).date()).days


def _deadline_subject(subject: str, days_left) -> str:
    """"A week before ..." only when a week is left; a closer deadline names its days."""
    if days_left is None or days_left >= 7:
        return subject
    if days_left <= 0:
        return subject.replace("A week before", "Today:", 1)
    when = "One day" if days_left == 1 else "%d days" % days_left
    return subject.replace("A week", when, 1)


LIFECYCLE_SUBJECTS = {
    "tips": "Getting the most out of your review",
    "review_request": "How did the review hold up?",
    "winback": "Still writing?",
    "mtx_tips": "A few things in ModernTex worth knowing",
    "mtx_before_submit": "Before you submit",
    "trial_setup": "Setting up the ModernTex trial",
    "trial_features": "Four things to try in ModernTex",
    "trial_ending": "Your ModernTex trial ends soon",
    "decision_reminder": "When the reviews come back",
    "deadline_week": "A week before your submission deadline",
    "deadline_week_resubmission": "A week before your resubmission deadline",
}


MAX_DECISION_REMINDERS = 20  # a 20-pack can ask for one per manuscript


def _schedule_decision_reminder(session_id: str, weeks: int, now: float | None = None) -> bool:
    """Add a decision-date reminder to a purchase's lifecycle entry.

    Only purchases with a lifecycle entry get one (no entry means the buyer
    opted out before buying, or the purchase predates the sequence).
    """
    import time as _time
    entry = customer_lifecycle_dict.get(session_id)
    if not isinstance(entry, dict):
        return False
    at = (now if now is not None else _time.time()) + weeks * 7 * 86400
    reminders = [t for t in (entry.get("decision_reminders") or []) if isinstance(t, (int, float))]
    entry["decision_reminders"] = (reminders + [at])[-MAX_DECISION_REMINDERS:]
    customer_lifecycle_dict[session_id] = entry
    return True


def lifecycle_summary(entries, optouts: int = 0) -> dict:
    """Counts over customer_lifecycle_dict items for the owner dashboard."""
    by_product: dict = {}
    stage_reached: dict = {}
    trial = {"signups": 0, "bought": 0}
    reminders_waiting = 0
    for _key, entry in entries:
        if not isinstance(entry, dict):
            continue
        product = entry.get("product") or "paper-review"
        if product == MODERNTEX_OWNER_PRODUCT:
            continue
        by_product[product] = by_product.get(product, 0) + 1
        stage = entry.get("last_stage_sent")
        if stage:
            stage_reached[stage] = stage_reached.get(stage, 0) + 1
        if product == "moderntex-trial":
            trial["signups"] += 1
            if entry.get("converted_at"):
                trial["bought"] += 1
        reminders_waiting += len([t for t in (entry.get("decision_reminders") or []) if isinstance(t, (int, float))])
    return {
        "entries_by_product": by_product,
        "last_stage_sent": stage_reached,
        "moderntex_trial": trial,
        "decision_reminders_waiting": reminders_waiting,
        "unsubscribed": optouts,
    }


LIFECYCLE_KEEP_AFTER_LAST_EMAIL_DAYS = 30


def _lifecycle_entry_finished(entry: dict, now: float) -> bool:
    """True when an entry has nothing left to send and can be deleted: its
    product's last stage went out more than 30 days ago and no decision
    reminder is waiting. The privacy page promises this."""
    stages = LIFECYCLE_STAGES_BY_PRODUCT.get(entry.get("product") or "paper-review")
    if not stages or entry.get("last_stage_sent") != stages[-1][0]:
        return False
    if any(isinstance(t, (int, float)) for t in (entry.get("decision_reminders") or [])):
        return False
    last = entry.get("last_sent_at") or entry.get("converted_at") or 0
    return now - last > LIFECYCLE_KEEP_AFTER_LAST_EMAIL_DAYS * 86400


def _lifecycle_next_stage(entry: dict, now: float):
    """The stage due for a lifecycle entry, or None.

    Returns (stage_name, template_fn_name) when the next stage in the entry's
    product sequence is due, None when nothing is due yet, the sequence is
    finished, or the entry names an unknown product or stage.
    """
    stages = LIFECYCLE_STAGES_BY_PRODUCT.get(entry.get("product") or "paper-review")
    if not stages:
        return None
    order = [st[0] for st in stages]
    last_stage = entry.get("last_stage_sent")
    if last_stage is None:
        next_index = 0
    elif last_stage in order:
        next_index = order.index(last_stage) + 1
    else:
        return None
    if next_index >= len(stages):
        return None
    stage_name, days_after, template_fn_name = stages[next_index]
    if now < (entry.get("purchased_at", 0) or 0) + days_after * 86400:
        return None
    return stage_name, template_fn_name


def _sessions_with_later_purchase(entries) -> set:
    """Session ids whose buyer has bought again since.

    The privacy policy promises the win-back email goes out "only if you
    haven't purchased again", so a purchase that has a later purchase from
    the same email must not get it. `entries` is an iterable of
    (session_id, lifecycle_entry) pairs.
    """
    latest: dict = {}
    rows = []
    for session_id, entry in entries:
        if not isinstance(entry, dict):
            continue
        if entry.get("product") in NON_PURCHASE_LIFECYCLE_PRODUCTS:
            continue
        email = (entry.get("email") or "").strip().lower()
        if not email:
            continue
        at = entry.get("purchased_at", 0) or 0
        rows.append((session_id, email, at))
        if at > latest.get(email, 0):
            latest[email] = at
    return {sid for sid, email, at in rows if at < latest.get(email, 0)}


@app.function(
    image=modal.Image.debian_slim(python_version="3.11").pip_install("httpx").run_commands(SYSTEM_PATCH).add_local_python_source("latextools").add_local_python_source("stripe_account"),
    timeout=900,
    secrets=[stripe_secret, stripe_secret_new, subscribe_secret],
)
def backfill_buyer_ledger(max_pages: int = 200) -> dict:
    """One-off: add every paid Checkout Session before referrals shipped to buyer_ledger_dict, so a past buyer
    cannot earn their referrer a reward as a "first" purchase. Run with `modal run app.py::backfill_buyer_ledger`.
    The Stripe key stays inside the Modal secret. Idempotent (record_purchase keeps the oldest order first)."""
    import httpx
    from latextools import referrals as _referrals
    keys = _stripe_account.lookup_keys()
    if not keys:
        return {"error": "no_stripe_key"}
    added, pages = 0, 0
    # A list under the wrong account is a 200 with no rows, so walk every account's sessions and merge.
    with httpx.Client(timeout=30.0) as c:
        for key in keys:
            after, key_pages = "", 0
            while key_pages < max_pages:
                params = {"limit": "100", "status": "complete"}
                if after:
                    params["starting_after"] = after
                r = c.get("https://api.stripe.com/v1/checkout/sessions", params=params,
                          headers={"Authorization": f"Bearer {key}"})
                r.raise_for_status()
                body = r.json()
                pages += 1
                key_pages += 1
                for sess in body.get("data", []):
                    if sess.get("payment_status") != "paid" or not int(sess.get("amount_total") or 0):
                        continue
                    email = ((sess.get("customer_details") or {}).get("email") or "").strip()
                    if not email:
                        continue
                    canon = _buddy_canonical_email(email) or email.lower()
                    _referrals.record_purchase(buyer_ledger_dict, canon, sess["id"], float(sess.get("created") or 0))
                    added += 1
                data = body.get("data") or []
                if not body.get("has_more") or not data:
                    break
                after = data[-1]["id"]
    return {"sessions": added, "pages": pages, "buyers": len(list(buyer_ledger_dict.keys()))}


@app.function(
    image=modal.Image.debian_slim(python_version="3.11").pip_install("httpx").run_commands(SYSTEM_PATCH).add_local_python_source("latextools").add_local_python_source("stripe_account"),
    schedule=modal.Cron("0 14 * * *"),  # daily, 14:00 UTC — mid-morning US
    timeout=600,
    secrets=[resend_secret, subscribe_secret, stripe_secret, stripe_secret_new],
)
def lifecycle_email_sweep() -> dict:
    """Advance every customer_lifecycle_dict entry to its next due stage.

    A Paper Review entry starts at 'tips' 3 days after purchase, then
    'review_request' at 14 days, then 'winback' at 90 days (final stage —
    entry is left in place afterward so a customer is never re-sent
    'winback' on a later run). A ModernTex entry (product "moderntex") gets
    'mtx_tips' at 3 days and 'mtx_before_submit' at 21; see
    LIFECYCLE_STAGES_BY_PRODUCT. Runs synchronously over the dict since volumes here are small
    (paid manuscript reviews, not a mailing list); revisit with batching
    if that stops being true.
    """
    import asyncio
    import time as _time

    import httpx

    from latextools import delivery as _delivery

    # Merged housekeeping: run the two paper-review TTL sweeps in this same daily
    # slot so all three cleanup jobs share one Modal scheduled function (the
    # account cap is 5). Cleanup timing is not sensitive, so 14:00 UTC is fine.
    # Annual plans: renewal pick-up, 30 and 7 day reminders, referral rewards. Its own try so a Stripe
    # outage here never stops the housekeeping or the lifecycle emails below.
    try:
        annual_summary = annual_plan_sweep()
        logger.info("annual_plan_sweep: %s", annual_summary)
    except Exception:
        logger.exception("annual_plan_sweep failed")
    try:
        referral_summary = referral_reward_sweep()
        logger.info("referral_reward_sweep: %s", referral_summary)
    except Exception:
        logger.exception("referral_reward_sweep failed")
    try:
        lab_summary = lab_plan_sweep()
        logger.info("lab_plan_sweep: %s", lab_summary)
    except Exception:
        logger.exception("lab_plan_sweep failed")
    try:
        purged_tokens = sweep_expired_paper_tokens()
        purged_jobs = sweep_stale_paper_jobs()
        logger.info("paper-review housekeeping: purged %s tokens, %s jobs",
                    purged_tokens, purged_jobs)
    except Exception as exc:
        logger.warning("paper-review housekeeping sweeps failed: %s", exc)
    try:
        copied = sum(store.backfill() for store in (
            lifecycle_optout_dict, referral_dict, paper_tokens_dict, buyer_ledger_dict, referral_rewards_dict,
            customer_lifecycle_dict, usage_ledger_dict, preview_counts_dict, feedback_dict, _buddy_claims(),
        ))
        if copied:
            logger.info("durable backfill: copied %s records to the volume", copied)
    except Exception:
        logger.exception("durable backfill failed")

    now = _time.time()
    sent = {"tips": 0, "review_request": 0, "winback": 0}
    skipped_optout = 0

    async def _run():
        nonlocal skipped_optout
        all_entries = list(customer_lifecycle_dict.items())
        try:
            _reconcile_owner_markers(customer_lifecycle_dict, all_entries, lifecycle_optout_dict, now)
        except Exception:
            logger.exception("owner marker reconcile failed")
        bought_again = _sessions_with_later_purchase(all_entries)
        async with httpx.AsyncClient(timeout=10.0) as client:
            for session_id, entry in all_entries:
                if not isinstance(entry, dict):
                    continue
                email = entry.get("email", "")
                if not email:
                    continue
                if lifecycle_optout_dict.get(_email_key(email)):
                    # The privacy page: kept "until you unsubscribe". The
                    # opt-out itself stays, so we never write again.
                    skipped_optout += 1
                    try:
                        del customer_lifecycle_dict[session_id]
                    except KeyError:
                        pass
                    continue
                if _lifecycle_entry_finished(entry, now):
                    try:
                        del customer_lifecycle_dict[session_id]
                    except KeyError:
                        pass
                    continue

                reminders = [t for t in (entry.get("decision_reminders") or []) if isinstance(t, (int, float))]
                if any(t <= now for t in reminders):
                    unsubscribe_url = _lifecycle_unsubscribe_url_standalone(email)
                    result = await _delivery.send_email(
                        client,
                        to=email,
                        subject=LIFECYCLE_SUBJECTS["decision_reminder"],
                        html=_delivery.html_lifecycle_decision_reminder(
                            manuscript_title=entry.get("manuscript_title", ""),
                            unsubscribe_url=unsubscribe_url,
                        ),
                        tags=[{"name": "lifecycle_stage", "value": "decision_reminder"}],
                    )
                    if result.get("status") == "ok":
                        entry["decision_reminders"] = [t for t in reminders if t > now]
                        customer_lifecycle_dict[session_id] = entry
                        sent["decision_reminder"] = sent.get("decision_reminder", 0) + 1
                        continue  # one email per buyer per run
                    logger.warning("decision reminder session_id=%s not sent: %s", session_id, result)

                due = _lifecycle_next_stage(entry, now)
                if due is None:
                    continue  # nothing due yet, or the sequence is finished
                stage_name, template_fn_name = due

                if stage_name == "winback" and session_id in bought_again:
                    # Bought again since: close the sequence without sending.
                    entry["last_stage_sent"] = stage_name
                    entry["last_sent_at"] = now
                    customer_lifecycle_dict[session_id] = entry
                    continue

                unsubscribe_url = _lifecycle_unsubscribe_url_standalone(email)
                template_fn = getattr(_delivery, template_fn_name)
                if stage_name == "review_request":
                    from urllib.parse import quote as _fq
                    html = template_fn(
                        manuscript_title=entry.get("manuscript_title", ""),
                        unsubscribe_url=unsubscribe_url,
                        feedback_url=(
                            "https://purplelink.llc/feedback/?p=paper-review"
                            f"&s={_fq(str(session_id))}&k={_feedback_signature(str(session_id))}"
                        ),
                    )
                elif stage_name == "tips":
                    html = template_fn(
                        manuscript_title=entry.get("manuscript_title", ""),
                        unsubscribe_url=unsubscribe_url,
                    )
                elif stage_name == "deadline_week":
                    _left = _deadline_days_left(entry, now)
                    if _left is not None and _left < 0:
                        # A late sweep (outage, retry) must not send a "to go" email after the deadline.
                        entry["last_stage_sent"] = stage_name
                        entry["last_sent_at"] = now
                        customer_lifecycle_dict[session_id] = entry
                        logger.info("deadline reminder skipped, deadline passed: session_id=%s", session_id)
                        continue
                    html = template_fn(
                        venue=entry.get("venue", ""),
                        deadline=entry.get("deadline_label", ""),
                        kind=entry.get("kind", "submission"),
                        unsubscribe_url=unsubscribe_url,
                        days_left=_deadline_days_left(entry, now),
                    )
                else:
                    html = template_fn(unsubscribe_url=unsubscribe_url)

                subject = LIFECYCLE_SUBJECTS[stage_name]
                if stage_name == "deadline_week" and entry.get("kind") == "resubmission":
                    subject = LIFECYCLE_SUBJECTS["deadline_week_resubmission"]
                if stage_name == "deadline_week":
                    subject = _deadline_subject(subject, _deadline_days_left(entry, now))

                result = await _delivery.send_email(
                    client,
                    to=email,
                    subject=subject,
                    html=html,
                    tags=[{"name": "lifecycle_stage", "value": stage_name}],
                    from_name="Purplelink" if stage_name.startswith(("mtx_", "trial_", "deadline_")) else None,
                )
                if result.get("status") == "ok":
                    entry["last_stage_sent"] = stage_name
                    entry["last_sent_at"] = now
                    customer_lifecycle_dict[session_id] = entry
                    sent[stage_name] = sent.get(stage_name, 0) + 1
                else:
                    logger.warning(
                        "lifecycle email stage=%s session_id=%s not sent: %s",
                        stage_name, session_id, result,
                    )

            # Paid, never used, and the 7-day window is running: one nudge.
            import datetime as _dt
            for session_id, entry in _purchases_waiting(list(paper_tokens_dict.items()), now):
                email = entry.get("email", "")
                if lifecycle_optout_dict.get(_email_key(email)):
                    continue
                category = (entry.get("product_cfg") or {}).get("category", "")
                product_name = _delivery._READY_NAMES.get(category, "purchase")
                ends = _dt.datetime.fromtimestamp(entry["expires_at"], _dt.timezone.utc)
                result = await _delivery.send_email(
                    client,
                    to=email,
                    subject=f"Your {product_name} is still waiting",
                    html=_delivery.html_purchase_waiting(
                        product_name=product_name,
                        link=_purchase_start_link(session_id, entry),
                        ends="%s %d %s" % (ends.strftime("%A"), ends.day, ends.strftime("%B")),
                    ),
                    tags=[{"name": "lifecycle_stage", "value": "purchase_waiting"}],
                )
                if result.get("status") == "ok":
                    latest = paper_tokens_dict.get(session_id)
                    if isinstance(latest, dict):
                        latest["waiting_reminded_at"] = now
                        paper_tokens_dict[session_id] = latest
                    sent["purchase_waiting"] = sent.get("purchase_waiting", 0) + 1
                else:
                    logger.warning("purchase waiting email session_id=%s not sent: %s", session_id, result)

    def _lifecycle_unsubscribe_url_standalone(email: str) -> str:
        import hashlib as _hashlib
        import hmac as _hmac_local
        from urllib.parse import quote as _quote
        secret = os.environ.get("SUBSCRIBE_SECRET", "")
        token = _hmac_local.new(
            secret.encode(), f"lifecycle:{_email_key(email)}".encode(), _hashlib.sha256
        ).hexdigest()
        return (
            "https://purplelink.llc/paper-review/lifecycle/unsubscribe"
            f"?email={_quote(_email_key(email))}&token={token}"
        )

    asyncio.run(_run())
    total_sent = sum(sent.values())
    if total_sent or skipped_optout:
        logger.info(
            "lifecycle_email_sweep sent=%s skipped_optout=%d", sent, skipped_optout,
        )
    return {**sent, "skipped_optout": skipped_optout}
