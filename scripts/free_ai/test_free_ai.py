"""Tests for free_ai: the customer-data guard, quotas, fallbacks and the Jina throttle. No network: _http is faked."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import free_ai as fa  # noqa: E402

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    monkeypatch.setenv("PURPLELINK_FREE_AI_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PURPLELINK_SECRETS_DIR", str(tmp_path / "secrets"))
    (tmp_path / "secrets").mkdir()
    for name in list(fa.KEY_ENV.values()) + list(fa.CUSTOMER_ENV):
        monkeypatch.delenv(name, raising=False)

    def no_network(*a, **k):
        raise AssertionError("network call in a test")
    monkeypatch.setattr(fa, "_http", no_network)
    return tmp_path


def put_key(tmp_path, provider, value="test-key"):
    (tmp_path / "secrets" / fa.KEY_FILES[provider]).write_text(value + "\n")


class FakeHTTP:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, method, url, headers, body, timeout):
        self.calls.append({"method": method, "url": url, "headers": headers,
                           "body": json.loads(body) if body else None})
        code, payload = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        return code, payload if isinstance(payload, bytes) else json.dumps(payload).encode()


GEMINI_OK = (200, {"candidates": [{"content": {"parts": [{"text": "hello"}]}, "finishReason": "STOP"}]})


# ---------------------------------------------------------------- guard

def test_public_flag_is_required():
    for bad in (False, None, "yes", 1):
        with pytest.raises(fa.CustomerDataRefused):
            fa.gemini("hi", purpose="t", public=bad)
    with pytest.raises(fa.CustomerDataRefused):
        fa.read("https://example.com", purpose="t", public=False)
    with pytest.raises(fa.CustomerDataRefused):
        fa.search("q", purpose="", public=True)


@pytest.mark.parametrize("env", fa.CUSTOMER_ENV)
def test_refused_inside_modal_or_customer_runtime(monkeypatch, env):
    monkeypatch.setenv(env, "1")
    with pytest.raises(fa.CustomerDataRefused):
        fa.gemini("hi", purpose="t", public=True)


@pytest.mark.parametrize("fake_path", [
    "/repo/backend/latextools/paper_review.py",
    "/repo/backend/latextools/citation_check.py",
    "/repo/backend/modal_app.py",
    "/repo/netlify/functions/paper-review-upload.mjs.py",
    "/somewhere/paper_review_worker.py",
])
def test_refused_when_called_from_a_paper_review_path(fake_path, sandbox):
    put_key(sandbox, "gemini")
    code = compile("def run(fa):\n    return fa.gemini('summarise this', purpose='x', public=True)\n", fake_path, "exec")
    ns = {}
    exec(code, ns)
    with pytest.raises(fa.CustomerDataRefused, match="customer path"):
        ns["run"](fa)
    code = compile("def run(fa):\n    return fa.read('https://doi.org/10.1/x', purpose='x', public=True)\n", fake_path, "exec")
    exec(code, ns)
    with pytest.raises(fa.CustomerDataRefused, match="customer path"):
        ns["run"](fa)


def test_manuscript_text_is_refused():
    with pytest.raises(fa.CustomerDataRefused):
        fa.gemini("\\documentclass{article}\\begin{document}", purpose="t", public=True)
    with pytest.raises(fa.CustomerDataRefused):
        fa.gemini("x" * (fa.MAX_TEXT + 1), purpose="t", public=True)


def _py_and_js_files(root: Path):
    for p in root.rglob("*"):
        if p.suffix in (".py", ".mjs", ".js", ".ts", ".cjs") and "node_modules" not in p.parts and p.is_file():
            yield p


def test_customer_code_never_reaches_a_free_tier():
    """Static proof: nothing in backend/ (Paper Review, citation tools) or netlify/functions/ (orders, uploads,
    support mail) imports free_ai or names a free-tier host. Mirrored in backend/tests so it runs on every push."""
    pat = re.compile(r"free_ai|" + "|".join(re.escape(h) for h in fa.HOSTS.values()) +
                     r"|generativeai|google\.genai|exa_py|tavily|firecrawl", re.I)
    hits = []
    for sub in ("backend", "netlify/functions"):
        for p in _py_and_js_files(REPO / sub):
            if p.name == "test_no_free_tier_ai.py":
                continue
            for n, line in enumerate(p.read_text(errors="replace").splitlines(), 1):
                if pat.search(line):
                    hits.append(f"{p.relative_to(REPO)}:{n}: {line.strip()[:80]}")
    assert not hits, "customer paths must not reach free tiers:\n" + "\n".join(hits)


# ---------------------------------------------------------------- Gemini

def test_gemini_without_key_skips_or_falls_back():
    assert fa.gemini("hi", purpose="t", public=True) is None
    assert fa.gemini("hi", purpose="t", public=True, fallback=lambda p: "claude:" + p) == "claude:hi"
    log = (fa.state_dir() / "calls.jsonl").read_text()
    assert "no key" in log and "hi" not in log.replace('"hi"', "")  # the prompt is never logged


def test_gemini_ok_sends_key_in_header_not_url(sandbox, monkeypatch):
    put_key(sandbox, "gemini", "SECRETKEY")
    fake = FakeHTTP(GEMINI_OK)
    monkeypatch.setattr(fa, "_http", fake)
    assert fa.gemini("hi", purpose="t", public=True, system="be brief") == "hello"
    call = fake.calls[0]
    assert "SECRETKEY" not in call["url"] and call["headers"]["x-goog-api-key"] == "SECRETKEY"
    assert "gemini-flash-lite" in call["url"] and call["body"]["systemInstruction"]["parts"][0]["text"] == "be brief"
    assert "bot" in call["headers"]["User-Agent"].lower()


def test_gemini_daily_cap_falls_back(sandbox, monkeypatch):
    put_key(sandbox, "gemini")
    (fa.state_dir()).mkdir(parents=True)
    (fa.state_dir() / "limits.json").write_text(json.dumps({"gemini": {"rpd": 2, "rpm": 100}}))
    monkeypatch.setattr(fa, "_http", FakeHTTP(GEMINI_OK))
    fb = lambda p: "fallback"  # noqa: E731
    assert [fa.gemini("x", purpose="t", public=True, fallback=fb) for _ in range(3)] == ["hello", "hello", "fallback"]


def test_gemini_429_per_day_backs_off_until_midnight(sandbox, monkeypatch):
    put_key(sandbox, "gemini")
    fake = FakeHTTP((429, {"error": {"message": "Quota exceeded for GenerateRequestsPerDayPerProjectPerModel"}}))
    monkeypatch.setattr(fa, "_http", fake)
    assert fa.gemini("x", purpose="t", public=True, fallback=lambda p: "fb") == "fb"
    assert fa.gemini("x", purpose="t", public=True, fallback=lambda p: "fb") == "fb"
    assert len(fake.calls) == 1   # the second call never went out


def test_gemini_errors_and_empty_replies_fall_back(sandbox, monkeypatch):
    put_key(sandbox, "gemini")
    for resp in [(500, {"error": {"message": "boom"}}), (200, {"candidates": [{"finishReason": "SAFETY"}]}),
                 (200, {"candidates": [{"content": {"parts": [{"text": "  "}]}}]}), (200, b"not json")]:
        monkeypatch.setattr(fa, "_http", FakeHTTP(resp))
        assert fa.gemini("x", purpose="t", public=True, fallback=lambda p: "fb") == "fb"

    def boom(*a, **k):
        raise TimeoutError
    monkeypatch.setattr(fa, "_http", boom)
    assert fa.gemini("x", purpose="t", public=True, fallback=lambda p: "fb") == "fb"


def test_gemini_llm_raises_when_nothing_answers():
    llm = fa.gemini_llm(purpose="t")
    with pytest.raises(RuntimeError):
        llm("x")
    assert fa.gemini_llm(purpose="t", fallback=lambda p: "c")("x") == "c"


def test_rpm_waits_for_a_slot(sandbox):
    (fa.state_dir()).mkdir(parents=True)
    (fa.state_dir() / "limits.json").write_text(json.dumps({"jina": {"rpm": 2, "max_wait_s": 120}}))
    clock = [1_000_000.0]
    slept = []

    def sleep(s):
        slept.append(s)
        clock[0] += s
    for _ in range(3):
        assert fa.reserve("jina", now_fn=lambda: clock[0], sleep_fn=sleep) is None
    assert slept and 59 < slept[0] <= 61       # third call waited for the minute to roll over


def test_rpm_gives_up_past_max_wait(sandbox):
    (fa.state_dir()).mkdir(parents=True)
    (fa.state_dir() / "limits.json").write_text(json.dumps({"gemini": {"rpm": 1, "max_wait_s": 5}}))
    clock = [1_000_000.0]
    assert fa.reserve("gemini", now_fn=lambda: clock[0]) is None
    assert "a minute" in fa.reserve("gemini", now_fn=lambda: clock[0], sleep_fn=lambda s: None)


# ---------------------------------------------------------------- search

EXA_OK = (200, {"results": [{"title": "T", "url": "https://a.edu/lab", "text": "body"}], "costDollars": {"total": 0.005}})
TAV_OK = (200, {"results": [{"title": "T2", "url": "https://b.edu/", "content": "c"}]})


def test_search_without_keys_returns_none():
    assert fa.search("q", purpose="t", public=True) is None


def test_exa_counts_reported_cost_and_stops_before_budget(sandbox, monkeypatch):
    put_key(sandbox, "exa")
    (fa.state_dir()).mkdir(parents=True)
    (fa.state_dir() / "limits.json").write_text(json.dumps({"exa": {"monthly_usd": 0.02, "est_usd_per_search": 0.008}}))
    fake = FakeHTTP(EXA_OK)
    monkeypatch.setattr(fa, "_http", fake)
    got = [fa.exa_search("q", purpose="t", public=True) for _ in range(5)]
    usage = json.loads((fa.state_dir() / "usage.json").read_text())["exa"]
    assert got[0][0]["url"] == "https://a.edu/lab"
    assert len(fake.calls) == 3 and got[3] is None      # 3 x $0.005 = $0.015; a 4th estimate ($0.008) would pass $0.02
    assert abs(usage["month_usd"] - 0.015) < 1e-9


def test_search_falls_back_to_tavily_when_exa_is_spent(sandbox, monkeypatch):
    put_key(sandbox, "exa")
    put_key(sandbox, "tavily", "TAVKEY")
    fake = FakeHTTP((402, {"error": "out of credits"}), TAV_OK)
    monkeypatch.setattr(fa, "_http", fake)
    res = fa.search("q", purpose="t", public=True, domains=["b.edu"])
    assert res["provider"] == "tavily" and res["results"][0]["url"] == "https://b.edu/"
    assert fake.calls[1]["headers"]["Authorization"] == "Bearer TAVKEY"
    assert fake.calls[1]["body"]["include_domains"] == ["b.edu"] and fake.calls[1]["body"]["search_depth"] == "basic"
    # Exa now backs off for a day: the next search goes straight to Tavily
    fake2 = FakeHTTP(TAV_OK)
    monkeypatch.setattr(fa, "_http", fake2)
    assert fa.search("q", purpose="t", public=True)["provider"] == "tavily" and len(fake2.calls) == 1


def test_tavily_monthly_credit_cap(sandbox, monkeypatch):
    put_key(sandbox, "tavily")
    (fa.state_dir()).mkdir(parents=True)
    (fa.state_dir() / "limits.json").write_text(json.dumps({"tavily": {"monthly_credits": 2}}))
    monkeypatch.setattr(fa, "_http", FakeHTTP(TAV_OK))
    assert [fa.tavily_search("q", purpose="t", public=True) is None for _ in range(3)] == [False, False, True]


# ---------------------------------------------------------------- Jina

def test_jina_reads_without_key_with_bot_ua(monkeypatch):
    fake = FakeHTTP((200, b"Title: Example Domain\n\nThis domain is for use in examples."))
    monkeypatch.setattr(fa, "_http", fake)
    assert "Example Domain" in fa.read("https://example.com/", purpose="t", public=True)
    call = fake.calls[0]
    assert call["url"] == "https://r.jina.ai/https://example.com/"
    assert "bot" in call["headers"]["User-Agent"].lower() and "Authorization" not in call["headers"]


@pytest.mark.parametrize("url", ["https://purplelink.llc/apps/", "https://www.purplelink.llc/x", "ftp://a.org/x",
                                 "http://localhost:8000/", "http://192.168.1.4/", "https://rubblefront.com/"])
def test_jina_refuses_own_and_private_hosts(url):
    assert fa.read(url, purpose="t", public=True) is None    # no network call (the fixture would raise)


def test_jina_failure_returns_none(monkeypatch):
    monkeypatch.setattr(fa, "_http", FakeHTTP((451, b"blocked")))
    assert fa.read("https://example.com/", purpose="t", public=True) is None


def test_status_reports_keys_without_values(sandbox):
    put_key(sandbox, "exa", "SHOULD-NOT-PRINT")
    s = fa.status()
    assert s["exa"]["key"] == "present" and s["gemini"]["key"] == "missing" and s["jina"]["key"] == "missing"
    assert "SHOULD-NOT-PRINT" not in json.dumps(s)


def test_jina_401_backs_off_for_a_day(monkeypatch):
    fake = FakeHTTP((401, b"AuthenticationRequiredError: anonymous queries blocked"))
    monkeypatch.setattr(fa, "_http", fake)
    assert fa.read("https://example.com/", purpose="t", public=True) is None
    assert fa.read("https://example.org/", purpose="t", public=True) is None
    assert len(fake.calls) == 1


def test_jina_sends_key_when_present(sandbox, monkeypatch):
    put_key(sandbox, "jina", "JK")
    fake = FakeHTTP((200, b"text"))
    monkeypatch.setattr(fa, "_http", fake)
    assert fa.read("https://example.com/", purpose="t", public=True) == "text"
    assert fake.calls[0]["headers"]["Authorization"] == "Bearer JK"


def test_auth_back_off_ends_when_a_new_key_is_saved(sandbox, monkeypatch):
    monkeypatch.setattr(fa, "_http", FakeHTTP((401, b"AuthenticationRequiredError")))
    assert fa.read("https://example.com/", purpose="t", public=True) is None          # keyless: refused, backs off
    assert "backing off" in fa.reserve("jina")
    put_key(sandbox, "jina", "NEWKEY")
    fake = FakeHTTP((200, b"page text"))
    monkeypatch.setattr(fa, "_http", fake)
    assert fa.read("https://example.com/", purpose="t", public=True) == "page text"   # new key: goes out at once
    usage = json.loads((fa.state_dir() / "usage.json").read_text())
    assert "NEWKEY" not in json.dumps(usage)


def test_back_off_holds_for_the_same_key(sandbox, monkeypatch):
    put_key(sandbox, "gemini", "BADKEY")
    fake = FakeHTTP((403, {"error": {"message": "API key not valid"}}))
    monkeypatch.setattr(fa, "_http", fake)
    assert fa.gemini("x", purpose="t", public=True) is None
    assert fa.gemini("x", purpose="t", public=True) is None
    assert len(fake.calls) == 1
