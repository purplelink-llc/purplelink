"""The free-check (preview) counter counts people, not bots.

Same rule as the wallpaper download counter (#938): crawlers, link checkers, headless browsers, HTTP libraries, an
empty user agent and our own probe (scripts/probe_free_tools.py) still get the preview, but are left out of the
paper-review-preview-counts Dict. A normal Safari or Chrome request still counts.
"""
import pytest

pytest.importorskip("fastapi")

# The route tests reuse the preview suite's hermetic client, which builds its PDF with reportlab. Without reportlab
# (CI's backend job) only those skip; the user-agent tests below still run.
try:
    from tests.test_paper_review_preview import _FakeDict, _manuscript_pdf, client, crossref  # noqa: F401  (fixtures)
    HAVE_ROUTE_FIXTURES = True
except pytest.skip.Exception:
    HAVE_ROUTE_FIXTURES = False

SAFARI = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) "
          "Version/18.1 Safari/605.1.15")
CHROME = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
          "Chrome/131.0.0.0 Safari/537.36")
FIREFOX = "Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0"
IPHONE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
          "Version/18.1 Mobile/15E148 Safari/604.1")

NOT_COUNTED = [
    "",
    "   ",
    "purplelink-probe bot/1.0 (+https://purplelink.llc)",
    "purplelink-probe/2.0",
    "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
    "HeadlessChrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 Headless",
    "curl/8.7.1",
    "Wget/1.24.5",
    "python-requests/2.32.3",
    "Python-urllib/3.12",
    "python-httpx/0.28.1",
    "Python/3.12 aiohttp/3.10.5",
    "Apache-HttpClient/4.5.14 (Java/17)",
    "node-fetch/1.0",
    "undici",
    "node",
    "axios/1.7.7",
    "Go-http-client/2.0",
    "okhttp/4.12.0",
    "Java/17.0.2",
    "libwww-perl/6.77",
    "Scrapy/2.11 (+https://scrapy.org)",
    "LinkChecker/10.5.0",
    "facebookexternalhit/1.1",
]
COUNTED = [SAFARI, CHROME, FIREFOX, IPHONE]


@pytest.mark.parametrize("ua", NOT_COUNTED)
def test_bot_and_tool_user_agents_are_not_counted(ua):
    import app as backend_app
    assert backend_app._preview_counts_visitor(ua) is False


@pytest.mark.parametrize("ua", COUNTED)
def test_browser_user_agents_are_counted(ua):
    import app as backend_app
    assert backend_app._preview_counts_visitor(ua) is True


def test_missing_user_agent_is_not_counted():
    import app as backend_app
    assert backend_app._preview_counts_visitor(None) is False


def _ok_counts(store):
    return sum(v for k, v in store._data.items() if k.startswith("preview:") and ":ok:" in k)


@pytest.mark.skipif(not HAVE_ROUTE_FIXTURES, reason="reportlab not installed")
@pytest.mark.parametrize("ua,expected", [
    (SAFARI, 1),
    (CHROME, 1),
    ("purplelink-probe bot/1.0 (+https://purplelink.llc)", 0),
    ("HeadlessChrome/131.0.0.0", 0),
    ("python-requests/2.32.3", 0),
    ("", 0),
])
def test_route_runs_preview_for_everyone_and_counts_only_people(client, crossref, monkeypatch, ua, expected):  # noqa: F811
    http, backend_app = client
    store = _FakeDict()
    monkeypatch.setattr(backend_app, "preview_counts_dict", store)
    r = http.post(
        "/paper-review/preview",
        files={"file": ("paper.pdf", _manuscript_pdf(), "application/pdf")},
        headers={"user-agent": ua},
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "ok"           # the preview itself ran
    assert _ok_counts(store) == expected
