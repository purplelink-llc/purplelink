"""The contest finder reads script-built pages and PDFs through Jina Reader, and never uses it to get past a block."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import free_ai  # noqa: E402

spec = importlib.util.spec_from_file_location("contests", Path(__file__).resolve().parents[1] / "contests/contests.py")
contests = importlib.util.module_from_spec(spec)
spec.loader.exec_module(contests)


class Resp:
    def __init__(self, body: bytes, ctype="text/html", status=200):
        self.body, self.headers, self.status = body, {"Content-Type": ctype}, status

    def read(self, n):
        return self.body[:n]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Opener:
    def __init__(self, resp):
        self.resp = resp

    def open(self, req, timeout):
        return self.resp


@pytest.fixture(autouse=True)
def no_wait(monkeypatch, tmp_path):
    monkeypatch.setattr(contests, "_last_hit", {})
    monkeypatch.setattr(contests.time, "sleep", lambda s: None)
    monkeypatch.setenv("PURPLELINK_FREE_AI_DIR", str(tmp_path))
    calls = []

    def fake_read(url, *, purpose, public, **kw):
        calls.append((url, purpose, public))
        return "Official rules. Entries close 1 March. " * 30
    monkeypatch.setattr(free_ai, "read", fake_read)
    return calls


def test_script_built_page_is_read_through_jina(no_wait):
    r = contests.fetch("https://contest.example.org/rules", opener=Opener(Resp(b"<html><div id=app></div></html>")))
    assert r["status"] == "ok" and "Official rules" in r["text"] and "Jina" in r["why"]
    assert no_wait == [("https://contest.example.org/rules", "contest rules page", True)]


def test_pdf_is_read_through_jina(no_wait):
    r = contests.fetch("https://contest.example.org/rules.pdf", opener=Opener(Resp(b"%PDF-1.7", "application/pdf")))
    assert r["status"] == "ok" and "Official rules" in r["text"]


def test_full_page_does_not_call_jina(no_wait):
    body = ("<p>" + "Rules text. " * 100 + "</p>").encode()
    r = contests.fetch("https://contest.example.org/rules", opener=Opener(Resp(body)))
    assert r["status"] == "ok" and no_wait == []


def test_bot_check_stays_blocked(no_wait):
    r = contests.fetch("https://contest.example.org/rules", opener=Opener(Resp(b"<p>Just a moment... checking your browser</p>")))
    assert r["status"] == "blocked" and no_wait == []


def test_reader_unavailable_keeps_old_behaviour(no_wait, monkeypatch):
    monkeypatch.setattr(free_ai, "read", lambda *a, **k: None)
    r = contests.fetch("https://contest.example.org/rules.pdf", opener=Opener(Resp(b"%PDF", "application/pdf")))
    assert r["status"] == "error" and "pdf" in r["why"]
