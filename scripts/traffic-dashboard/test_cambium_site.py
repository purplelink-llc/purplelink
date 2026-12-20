"""Cambium (cambiumgoods.com) shares Purplelink's analytics collector like RubbleFront, and its waitlist reports counts
only. A wrong token reads as an error, never as zero sign-ups."""
import io
import json
import os
import sys
import tempfile
import urllib.error
from pathlib import Path

os.environ.setdefault("PURPLELINK_TRAFFIC_DIR", tempfile.mkdtemp(prefix="traffic-test-"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import traffic_dashboard as td  # noqa: E402


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_cambium_is_its_own_site_on_the_shared_endpoint():
    cb = next(s for s in td.SITES if s["key"] == "cambium")
    pl = next(s for s in td.SITES if s["key"] == "purplelink")
    assert cb["stats_host"] == "cambiumgoods.com" and cb["url"] == pl["url"]
    assert cb["token_env"] == "PURPLELINK_STATS_TOKEN"
    assert cb["gsc_property"] == "https://cambiumgoods.com/"
    assert len({s["key"] for s in td.SITES}) == len(td.SITES)


def test_waitlist_counts_are_parsed_and_sent_with_the_token(monkeypatch):
    seen = []

    def fake(req, timeout=None, context=None):
        seen.append(req)
        return Resp(json.dumps({"confirmed": 3, "confirmedByDay": {"2026-12-18": 2, "2026-12-19": 1},
                                "askedByDay": {"2026-12-19": 4}}).encode())
    monkeypatch.setattr(td.urllib.request, "urlopen", fake)
    out = td.fetch_cambium_waitlist("tok")
    assert out == {"confirmed": 3, "confirmedByDay": {"2026-12-18": 2, "2026-12-19": 1}, "askedByDay": {"2026-12-19": 4}}
    assert seen[0].get_header("Authorization") == "Bearer tok"
    assert seen[0].full_url == td.CAMBIUM_WAITLIST_URL


def test_a_refused_token_is_an_error_not_zero(monkeypatch):
    def fake(req, timeout=None, context=None):
        raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, None)
    monkeypatch.setattr(td.urllib.request, "urlopen", fake)
    out = td.fetch_cambium_waitlist("wrong")
    assert "error" in out and "404" in out["error"] and "confirmed" not in out
