#!/usr/bin/env python3
"""Free-tier AI services for Purplelink jobs: Gemini (text), Exa and Tavily (search), Jina Reader (page to text).

One stdlib-only file. TikTokPipeline vendors an exact copy (free_ai.py at its root); edit this one and copy it over.

THE RULE: free tiers may train on what they are sent. Customer data (Paper Review manuscripts, letters, anything a
customer typed or uploaded) never goes here. Every call must pass public=True, and the guard refuses any call whose
stack runs through backend/, netlify/functions/ or a Paper Review module, or that runs inside Modal. When unsure
whether text is public, do not send it.

Every call fails safe: a missing key, a spent quota, a refusal or an HTTP error returns None (or runs the caller's
fallback). Nothing here raises to the job except CustomerDataRefused, which is a bug to fix, not a quota to wait out.

Keys (one line each, chmod 600), read from ~/.purplelink/secrets/ or the environment:
  gemini-api.key  (GEMINI_API_KEY)   exa-api.key (EXA_API_KEY)   tavily-api.key (TAVILY_API_KEY)
  jina-api.key    (JINA_API_KEY; Jina refuses keyless reads from some networks, ours included, so it is needed)
State: ~/.purplelink/free-ai/usage.json (counters, file-locked; shared by every repo) and calls.jsonl (one line per
call: provider, purpose, outcome; never the prompt or the reply). Limits: DEFAULT_LIMITS, overridden per key by
~/.purplelink/free-ai/limits.json.

CLI:  free_ai.py status | verify | gemini PROMPT | search QUERY | read URL
"""
from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import inspect
import ipaddress
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows; the jobs run on macOS
    fcntl = None

try:
    from zoneinfo import ZoneInfo
    _PACIFIC = ZoneInfo("America/Los_Angeles")
except Exception:  # noqa: BLE001 - no tz data: fall back to UTC-8
    _PACIFIC = dt.timezone(dt.timedelta(hours=-8))

UA = "PurplelinkBot/1.0 (+https://purplelink.llc; automated reader bot)"

# Free-tier facts read 2026-12-17 (see scripts/free_ai/README.md for sources). Budgets sit under the published caps.
DEFAULT_LIMITS = {
    # Google publishes no fixed free numbers; AI Studio showed Flash-Lite at about 15 RPM / 500 requests a day and
    # Flash at 20 a day (Dec 2026). The daily count resets at midnight Pacific. Check AI Studio's Rate Limit page.
    "gemini": {"model": "gemini-flash-lite-latest", "rpm": 10, "rpd": 400, "max_wait_s": 15},
    # $10 of credit a month; auto search about $0.007, page text $0.001 a page. The response carries costDollars.
    "exa": {"monthly_usd": 8.0, "est_usd_per_search": 0.008, "rpm": 30, "max_wait_s": 5},
    # 20 a minute without a key (refused from some networks, ours included); far more with one. Stay low.
    "jina": {"rpm": 18, "max_wait_s": 70},
    # 1,000 credits a month, no card; a basic search is 1 credit. Requests stop when credits run out.
    "tavily": {"monthly_credits": 900, "rpm": 30, "max_wait_s": 5},
}
KEY_FILES = {"gemini": "gemini-api.key", "exa": "exa-api.key", "tavily": "tavily-api.key", "jina": "jina-api.key"}
KEY_ENV = {"gemini": "GEMINI_API_KEY", "exa": "EXA_API_KEY", "tavily": "TAVILY_API_KEY", "jina": "JINA_API_KEY"}
HOSTS = {"gemini": "generativelanguage.googleapis.com", "exa": "api.exa.ai", "tavily": "api.tavily.com",
         "jina": "r.jina.ai"}


# ---------------------------------------------------------------- guard

class CustomerDataRefused(RuntimeError):
    """A call came from a customer-data path or did not say its payload is public."""


# A caller frame whose file path contains one of these is a customer path. backend/ is the Paper Review service and the
# citation tools that read customer manuscripts; netlify/functions/ handles orders, uploads and support mail.
CUSTOMER_PATH_PARTS = ("/backend/", "/netlify/functions/", "/latextools/", "paper_review", "paper-review",
                       "paperreview", "/manuscripts/", "/customer")
CUSTOMER_ENV = ("MODAL_TASK_ID", "MODAL_ENVIRONMENT", "MODAL_IMAGE_ID", "PURPLELINK_CUSTOMER_CONTEXT")
# Text that looks like a manuscript is refused even from a public caller.
MANUSCRIPT_MARKERS = re.compile(r"\\documentclass|\\begin\{document\}|\\begin\{abstract\}|\bmanuscript id\b", re.I)
MAX_TEXT = 40_000


def guard(public: bool, purpose: str, text: str = "") -> None:
    """Raise CustomerDataRefused unless this call is plainly public. Called by every entry point before any I/O."""
    if public is not True:
        raise CustomerDataRefused("free_ai: pass public=True; only public content may go to a free tier")
    if not purpose or not str(purpose).strip():
        raise CustomerDataRefused("free_ai: name the purpose (logged with each call)")
    for name in CUSTOMER_ENV:
        if os.environ.get(name):
            raise CustomerDataRefused(f"free_ai: refused inside a customer runtime ({name} is set)")
    here = os.path.realpath(__file__)
    for fr in inspect.stack(context=0)[1:]:
        path = os.path.realpath(fr.filename).replace(os.sep, "/").lower()
        if path == here.replace(os.sep, "/").lower():
            continue
        for part in CUSTOMER_PATH_PARTS:
            if part in path:
                raise CustomerDataRefused(f"free_ai: refused, called from a customer path ({part.strip('/')})")
    if text:
        if MANUSCRIPT_MARKERS.search(text):
            raise CustomerDataRefused("free_ai: refused, the text looks like a manuscript")
        if len(text) > MAX_TEXT:
            raise CustomerDataRefused(f"free_ai: refused, {len(text)} characters is more than a public job sends")


# ---------------------------------------------------------------- keys, state, limits

def _home() -> Path:
    return Path(os.environ.get("HOME") or Path.home())


def secrets_dir() -> Path:
    return Path(os.environ.get("PURPLELINK_SECRETS_DIR") or _home() / ".purplelink/secrets")


def state_dir() -> Path:
    return Path(os.environ.get("PURPLELINK_FREE_AI_DIR") or _home() / ".purplelink/free-ai")


def key(provider: str) -> str | None:
    """The provider's key from the environment or its secrets file; None when absent (the caller skips)."""
    val = os.environ.get(KEY_ENV[provider], "").strip()
    if val:
        return val
    try:
        val = (secrets_dir() / KEY_FILES[provider]).read_text().strip()
    except OSError:
        return None
    return val.splitlines()[0].strip() if val else None


def limits(provider: str) -> dict:
    out = dict(DEFAULT_LIMITS[provider])
    try:
        over = json.loads((state_dir() / "limits.json").read_text()).get(provider) or {}
        out.update({k: v for k, v in over.items() if k in out})
    except (OSError, ValueError, AttributeError):
        pass
    return out


def key_tag(provider: str) -> str:
    """A short fingerprint of the current key ("none" when absent), so a back-off earned by one key (or by no key)
    ends as soon as Ben saves a different one. Never the key itself."""
    k = key(provider)
    return hashlib.sha256(k.encode()).hexdigest()[:8] if k else "none"


def _pacific_day(now: float) -> str:
    return dt.datetime.fromtimestamp(now, _PACIFIC).date().isoformat()


def _month(now: float) -> str:
    return dt.datetime.fromtimestamp(now, dt.timezone.utc).strftime("%Y-%m")


@contextlib.contextmanager
def _locked_state():
    d = state_dir()
    d.mkdir(parents=True, exist_ok=True)
    lock = open(d / "usage.lock", "a")
    try:
        if fcntl:
            fcntl.flock(lock, fcntl.LOCK_EX)
        path = d / "usage.json"
        try:
            state = json.loads(path.read_text())
            if not isinstance(state, dict):
                state = {}
        except (OSError, ValueError):
            state = {}
        yield state
        tmp = path.with_suffix(f".tmp{os.getpid()}")
        tmp.write_text(json.dumps(state, indent=1, sort_keys=True))
        os.replace(tmp, path)
    finally:
        if fcntl:
            fcntl.flock(lock, fcntl.LOCK_UN)
        lock.close()


def _log(provider: str, purpose: str, outcome: str, **extra) -> None:
    try:
        d = state_dir()
        d.mkdir(parents=True, exist_ok=True)
        row = {"ts": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "provider": provider,
               "purpose": str(purpose)[:80], "outcome": outcome, **extra}
        with open(d / "calls.jsonl", "a") as f:
            f.write(json.dumps(row) + "\n")
    except OSError:
        pass


def reserve(provider: str, cost: float = 0.0, now_fn=time.time, sleep_fn=time.sleep) -> str | None:
    """Take one request slot. Returns None when the call may go ahead (and counts it), else the reason it may not.
    Waits up to the provider's max_wait_s for a per-minute slot; a daily or monthly cap is never waited out."""
    lim = limits(provider)
    tag = key_tag(provider)
    deadline = now_fn() + float(lim.get("max_wait_s", 0))
    while True:
        with _locked_state() as state:
            now = now_fn()
            s = state.setdefault(provider, {})
            if s.get("blocked_until", 0) > now and s.get("blocked_key", tag) != tag:
                s.pop("blocked_until", None)          # a new key: the old refusal no longer applies
            if s.get("blocked_until", 0) > now:
                return f"backing off until {dt.datetime.fromtimestamp(s['blocked_until']).isoformat(timespec='minutes')}"
            day, month = _pacific_day(now), _month(now)
            if s.get("day") != day:
                s["day"], s["day_count"] = day, 0
            if s.get("month") != month:
                s["month"], s["month_count"], s["month_usd"], s["month_credits"] = month, 0, 0.0, 0
            if "rpd" in lim and s["day_count"] >= lim["rpd"]:
                return f"daily cap {lim['rpd']} reached"
            if "monthly_usd" in lim and s["month_usd"] + cost > lim["monthly_usd"]:
                return f"monthly budget ${lim['monthly_usd']:.2f} reached (${s['month_usd']:.3f} spent)"
            if "monthly_credits" in lim and s["month_credits"] + cost > lim["monthly_credits"]:
                return f"monthly credits {lim['monthly_credits']} reached"
            recent = [t for t in s.get("minute", []) if now - t < 60]
            if len(recent) < lim["rpm"]:
                recent.append(now)
                s["minute"] = recent
                s["day_count"] += 1
                s["month_count"] += 1
                if "monthly_usd" in lim:
                    s["month_usd"] = round(s["month_usd"] + cost, 6)
                if "monthly_credits" in lim:
                    s["month_credits"] += cost
                return None
            wait = 60 - (now - min(recent)) + 0.05
            s["minute"] = recent
        if now + wait > deadline:
            return f"{lim['rpm']} a minute in use"
        sleep_fn(wait)


def settle(provider: str, estimated: float, actual: float) -> None:
    """Replace a reserved cost estimate with what the provider reported."""
    with _locked_state() as state:
        s = state.setdefault(provider, {})
        if "month_usd" in s:
            s["month_usd"] = round(max(0.0, s["month_usd"] - estimated + actual), 6)


def back_off(provider: str, seconds: float, now_fn=time.time) -> None:
    tag = key_tag(provider)
    with _locked_state() as state:
        s = state.setdefault(provider, {})
        s["blocked_until"], s["blocked_key"] = now_fn() + seconds, tag


def _until_pacific_midnight(now: float) -> float:
    t = dt.datetime.fromtimestamp(now, _PACIFIC)
    nxt = (t + dt.timedelta(days=1)).replace(hour=0, minute=5, second=0, microsecond=0)
    return max(60.0, (nxt - t).total_seconds())


# ---------------------------------------------------------------- HTTP (tests replace _http)

def _http(method: str, url: str, headers: dict, body: bytes | None, timeout: float) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read(5_000_000)
    except urllib.error.HTTPError as e:
        return e.code, e.read(20_000) if e.fp else b""


def _json_call(url: str, payload: dict, headers: dict, timeout: float) -> tuple[int, dict]:
    h = {"Content-Type": "application/json", "User-Agent": UA, **headers}
    code, raw = _http("POST", url, h, json.dumps(payload).encode(), timeout)
    try:
        return code, json.loads(raw or b"{}")
    except ValueError:
        return code, {"_raw": raw[:300].decode("utf-8", "replace")}


# ---------------------------------------------------------------- Gemini

def gemini(prompt: str, *, purpose: str, public: bool, system: str | None = None, temperature: float = 0.7,
           max_tokens: int = 2048, timeout: float = 90.0, fallback=None) -> str | None:
    """Gemini's reply text. On no key, a spent quota or any failure: fallback(prompt) when given, else None."""
    guard(public, purpose, (system or "") + prompt)

    def miss(why: str):
        _log("gemini", purpose, "fallback" if fallback else "skipped", why=why[:160])
        if fallback is None:
            return None
        return fallback(prompt)

    k = key("gemini")
    if not k:
        return miss("no key")
    why = reserve("gemini")
    if why:
        return miss(why)
    lim = limits("gemini")
    url = f"https://{HOSTS['gemini']}/v1beta/models/{urllib.parse.quote(lim['model'])}:generateContent"
    payload = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
               "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens}}
    if system:
        payload["systemInstruction"] = {"parts": [{"text": system}]}
    try:
        code, data = _json_call(url, payload, {"x-goog-api-key": k}, timeout)
    except Exception as e:  # noqa: BLE001 - network, TLS, timeout
        return miss(f"{type(e).__name__}")
    if code == 429:
        msg = json.dumps(data)
        back_off("gemini", _until_pacific_midnight(time.time()) if re.search(r"per ?day|PerDay", msg) else 120)
        return miss("429 rate limited")
    if code != 200:
        if code in (401, 403):
            back_off("gemini", 3600)
        return miss(f"http {code}: {str((data.get('error') or {}).get('message', ''))[:100]}")
    try:
        cand = data["candidates"][0]
        text = "".join(p.get("text", "") for p in cand["content"]["parts"]).strip()
    except (KeyError, IndexError, TypeError):
        return miss(f"no text (finish {((data.get('candidates') or [{}])[0] or {}).get('finishReason', '?')})")
    if not text:
        return miss("empty reply")
    _log("gemini", purpose, "ok", model=lim["model"])
    return text


def gemini_llm(*, purpose: str, fallback=None, **kw):
    """llm(prompt) -> str for code that takes a pluggable model: Gemini, else fallback, else RuntimeError."""
    def llm(prompt: str) -> str:
        out = gemini(prompt, purpose=purpose, public=True, fallback=fallback, **kw)
        if out is None:
            raise RuntimeError("Gemini unavailable and no fallback")
        return out
    return llm


# ---------------------------------------------------------------- search: Exa, then Tavily

def exa_search(query: str, *, purpose: str, public: bool, num: int = 8, domains: list[str] | None = None,
               with_text: bool = False, timeout: float = 30.0) -> list[dict] | None:
    """[{title, url, snippet, published}] or None (no key, budget spent, failure)."""
    guard(public, purpose, query)
    k = key("exa")
    if not k:
        _log("exa", purpose, "skipped", why="no key")
        return None
    lim = limits("exa")
    est = lim["est_usd_per_search"] + (0.001 * num if with_text else 0.0)
    why = reserve("exa", est)
    if why:
        _log("exa", purpose, "skipped", why=why)
        return None
    payload = {"query": query, "numResults": max(1, min(int(num), 10)), "type": "auto"}
    if domains:
        payload["includeDomains"] = list(domains)
    if with_text:
        payload["contents"] = {"text": {"maxCharacters": 3000}}
    try:
        code, data = _json_call(f"https://{HOSTS['exa']}/search", payload, {"x-api-key": k}, timeout)
    except Exception as e:  # noqa: BLE001
        settle("exa", est, 0.0)
        _log("exa", purpose, "error", why=type(e).__name__)
        return None
    if code != 200:
        settle("exa", est, 0.0 if code >= 400 else est)
        if code in (402, 403):
            back_off("exa", 86400)     # out of credit or key refused: stop for a day, Ben looks at it
        elif code == 429:
            back_off("exa", 120)
        _log("exa", purpose, "error", why=f"http {code}")
        return None
    cost = (data.get("costDollars") or {}).get("total")
    if isinstance(cost, (int, float)):
        settle("exa", est, float(cost))
    _log("exa", purpose, "ok", usd=cost if isinstance(cost, (int, float)) else est)
    return [{"title": r.get("title") or "", "url": r.get("url") or "", "snippet": (r.get("text") or "")[:3000],
             "published": r.get("publishedDate") or ""} for r in data.get("results") or [] if r.get("url")]


def tavily_search(query: str, *, purpose: str, public: bool, num: int = 8, domains: list[str] | None = None,
                  timeout: float = 30.0) -> list[dict] | None:
    guard(public, purpose, query)
    k = key("tavily")
    if not k:
        _log("tavily", purpose, "skipped", why="no key")
        return None
    why = reserve("tavily", 1)
    if why:
        _log("tavily", purpose, "skipped", why=why)
        return None
    payload = {"query": query, "max_results": max(1, min(int(num), 10)), "search_depth": "basic"}
    if domains:
        payload["include_domains"] = list(domains)
    try:
        code, data = _json_call(f"https://{HOSTS['tavily']}/search", payload, {"Authorization": f"Bearer {k}"}, timeout)
    except Exception as e:  # noqa: BLE001
        _log("tavily", purpose, "error", why=type(e).__name__)
        return None
    if code != 200:
        if code in (401, 402, 403, 432, 433):
            back_off("tavily", 86400)
        elif code == 429:
            back_off("tavily", 120)
        _log("tavily", purpose, "error", why=f"http {code}")
        return None
    _log("tavily", purpose, "ok")
    return [{"title": r.get("title") or "", "url": r.get("url") or "", "snippet": (r.get("content") or "")[:3000],
             "published": r.get("published_date") or ""} for r in data.get("results") or [] if r.get("url")]


def search(query: str, *, purpose: str, public: bool, num: int = 8, domains: list[str] | None = None) -> dict | None:
    """{provider, results} from Exa, or Tavily when Exa is missing, spent or failing; None when neither answers."""
    guard(public, purpose, query)
    res = exa_search(query, purpose=purpose, public=public, num=num, domains=domains)
    if res is not None:
        return {"provider": "exa", "results": res}
    res = tavily_search(query, purpose=purpose, public=public, num=num, domains=domains)
    if res is not None:
        return {"provider": "tavily", "results": res}
    return None


# ---------------------------------------------------------------- Jina Reader

# Our own sites: Jina's fetcher does not say "bot", so a read would count as a real visit or download.
OWN_HOSTS = ("purplelink.llc", "rubblefront.com", "netlify.app")


def _url_ok(url: str) -> str | None:
    try:
        u = urllib.parse.urlsplit(url)
    except ValueError:
        return "bad url"
    if u.scheme not in ("http", "https") or not u.hostname:
        return "not http(s)"
    host = u.hostname.lower().rstrip(".")
    if any(host == h or host.endswith("." + h) for h in OWN_HOSTS):
        return "own site (would count as a visit)"
    if host == "localhost" or host.endswith(".local") or host.endswith(".internal"):
        return "local host"
    with contextlib.suppress(ValueError):
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            return "private address"
    return None


def read(url: str, *, purpose: str, public: bool, timeout: float = 60.0, max_chars: int = 60_000) -> str | None:
    """A public web page as plain text through r.jina.ai, at most limits('jina')['rpm'] a minute. None on failure."""
    guard(public, purpose)
    bad = _url_ok(url)
    if bad:
        _log("jina", purpose, "skipped", why=bad)
        return None
    why = reserve("jina")
    if why:
        _log("jina", purpose, "skipped", why=why)
        return None
    headers = {"User-Agent": UA, "Accept": "text/plain", "X-Return-Format": "text", "X-No-Cache": "false"}
    k = key("jina")
    if k:
        headers["Authorization"] = f"Bearer {k}"
    try:
        code, raw = _http("GET", f"https://{HOSTS['jina']}/{url}", headers, None, timeout)
    except Exception as e:  # noqa: BLE001
        _log("jina", purpose, "error", why=type(e).__name__)
        return None
    if code == 429:
        back_off("jina", 90)
    elif code in (401, 402, 403):
        back_off("jina", 86400)    # no or spent key (keyless reads are refused on some networks): stop for a day
    if code != 200:
        _log("jina", purpose, "error", why=f"http {code}")
        return None
    text = raw.decode("utf-8", "replace")
    text = re.sub(r"[\u0000-\u0008\u000b-\u001f​-‏ -‮⁠-⁯]", " ", text).strip()
    if not text:
        _log("jina", purpose, "error", why="empty")
        return None
    _log("jina", purpose, "ok", chars=len(text))
    return text[:max_chars]


# ---------------------------------------------------------------- status and CLI

def status() -> dict:
    try:
        state = json.loads((state_dir() / "usage.json").read_text())
    except (OSError, ValueError):
        state = {}
    return {p: {"key": "present" if key(p) else "missing",
                "limits": limits(p), "usage": {k: v for k, v in (state.get(p) or {}).items() if k != "minute"}}
            for p in DEFAULT_LIMITS}


def verify() -> dict:
    """One live call per provider that has a key (Jina always). For Ben's post-sign-up check."""
    out = {}
    purpose = "verify"
    out["gemini"] = ("skipped: no key" if not key("gemini") else
                     "ok" if (gemini("Reply with the single word: ready", purpose=purpose, public=True, max_tokens=256)
                              or "").strip() else "FAILED (see ~/.purplelink/free-ai/calls.jsonl)")
    for p, fn in (("exa", exa_search), ("tavily", tavily_search)):
        if not key(p):
            out[p] = "skipped: no key"
            continue
        res = fn("LaTeX editor for Mac", purpose=purpose, public=True, num=1)
        out[p] = f"ok ({len(res)} result)" if res else "FAILED (see ~/.purplelink/free-ai/calls.jsonl)"
    txt = read("https://example.com/", purpose=purpose, public=True, timeout=30)
    out["jina"] = (f"ok ({len(txt)} characters)" if txt and len(txt) >= 50
                   else "FAILED (see ~/.purplelink/free-ai/calls.jsonl)")
    return out


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd, rest = argv[0], " ".join(argv[1:])
    if cmd == "status":
        print(json.dumps(status(), indent=2))
    elif cmd == "verify":
        res = verify()
        for p, r in res.items():
            print(f"{p:7} {r}")
        return 0 if all(not r.startswith("FAILED") for r in res.values()) else 1
    elif cmd == "gemini":
        print(gemini(rest, purpose="cli", public=True) or "(no reply: see status)")
    elif cmd == "search":
        print(json.dumps(search(rest, purpose="cli", public=True), indent=2))
    elif cmd == "read":
        print(read(rest, purpose="cli", public=True) or "(no text: see status)")
    else:
        print(f"unknown command {cmd!r}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
