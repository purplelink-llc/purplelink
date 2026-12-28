"""scripts/reddit_phone.py: who may open the page, what it accepts, and that nothing is pushed or logged twice."""
import http.client
import importlib.util
import threading
import urllib.parse
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/reddit_phone.py"
HOST, LOGIN = "mini.example.ts.net:8444", "owner@example"
REPLIES = '''# Drafts

## 1. [Legroom] r/mac: "Disk <full>"

https://www.reddit.com/r/mac/comments/1abcde/disk_full/

A day old, 9 comments.

Paste:

> First line
> wrapped here.
>
> Disclosure: I made it.
'''
POSTS = '''# Posts

## 1. r/ClaudeGameDev, 2026-12-25

Video post. Flair: Release. Attach the video.

**Title**

```text
A title & more
```

**Body** (paste)

```text
Hello **there**

- [Steam](https://x.example/?utm_content=rf-one-1)
```

## 4. r/ClaudeAI, 2026-12-29

**Title**

```text
Second
```

**Body**

```text
Body two
```

## Leave out

- nothing
'''


@pytest.fixture()
def rp(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("reddit_phone", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setattr(m, "HOME", tmp_path / "home")
    monkeypatch.setattr(m, "TOPIC_FILE", tmp_path / "topic")
    (tmp_path / "topic").write_text("t")
    (tmp_path / "home").mkdir()
    (tmp_path / "home/config.json").write_text(f'{{"host": "{HOST}", "login": "{LOGIN}"}}')
    (tmp_path / "r.md").write_text(REPLIES)
    (tmp_path / "p.md").write_text(POSTS)
    (tmp_path / "v.mp4").write_bytes(bytes(range(100)))
    m.sent, m.logged = [], []

    class Ok:
        status = 200
        __enter__ = lambda s: s
        __exit__ = lambda s, *a: None

    monkeypatch.setattr(m.urllib.request, "urlopen", lambda req, timeout: m.sent.append(req) or Ok())
    monkeypatch.setattr(m.subprocess, "run", lambda cmd, **k: m.logged.append(cmd))
    m.tmp = tmp_path
    return m


@pytest.fixture()
def call(rp):
    srv = rp.ThreadingHTTPServer(("127.0.0.1", 0), rp.Handler)
    srv.config = rp.config()
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def go(method, path, form=None, **headers):
        h = {"Host": HOST, "Tailscale-User-Login": LOGIN, "Origin": f"https://{HOST}"}
        h.update({k.replace("_", "-"): v for k, v in headers.items()})
        c = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=5)
        c.request(method, path, urllib.parse.urlencode(form) if form else None, {k: v for k, v in h.items() if v})
        r = c.getresponse()
        return r.status, r.read(), r.headers

    yield go
    srv.shutdown()


def add_posts(rp):
    rp.main(["posts", str(rp.tmp / "p.md"), "--subs", "ClaudeGameDev,ClaudeAI", "--video", str(rp.tmp / "v.mp4"),
             "--product", "rubblefront"])


def test_replies_are_unwrapped_and_pushed_once(rp):
    for _ in range(2):
        rp.main(["replies", str(rp.tmp / "r.md")])
    assert len(rp.sent) == 1
    it = rp.items()[0]
    assert it["body"] == "First line wrapped here.\n\nDisclosure: I made it."
    assert it["sub"] == "mac" and it["product"] == "Legroom"
    assert f"https://{HOST}/i/{it['id']}".encode() in rp.sent[0].data
    assert len(rp.sent[0].data) < 4096


def test_posts_go_out_one_a_day_and_an_unposted_one_comes_back(rp):
    add_posts(rp)
    assert not rp.sent
    rp.main(["next"])
    rp.main(["next"])
    assert [b"claudegamedev" in r.data for r in rp.sent] == [True, True]
    it = rp.load("post-claudegamedev-2026-12-25")
    assert it["flair"] == "Release" and it["title"] == "A title & more"
    rp.close(it, "posted")
    rp.main(["next"])
    assert len(rp.sent) == 2  # posted today: nothing more
    it["closed"] = "2026-12-01T10:00:00"
    rp.save(it)
    rp.main(["next"])
    assert b"claudeai" in rp.sent[2].data


def test_dry_run_saves_and_sends_nothing(rp):
    rp.main(["replies", str(rp.tmp / "r.md"), "--dry-run"])
    assert not rp.sent and not rp.items()


@pytest.mark.parametrize("bad", [{"Tailscale_User_Login": ""}, {"Tailscale_User_Login": "x"}, {"Host": "127.0.0.1"}])
def test_strangers_are_refused_everywhere(rp, call, bad):
    add_posts(rp)
    for path in ("/", "/i/post-claudeai-2026-12-29", "/v/post-claudeai-2026-12-29"):
        assert call("GET", path, **bad)[0] == 403
    assert call("POST", "/i/post-claudeai-2026-12-29", {"state": "posted"}, **bad)[0] == 403
    assert rp.load("post-claudeai-2026-12-29")["state"] == "waiting"


def test_page_escapes_text_and_leaves_paths_alone(rp, call):
    rp.main(["replies", str(rp.tmp / "r.md")])
    status, body, _ = call("GET", "/i/" + rp.items()[0]["id"])
    assert status == 200 and b"&lt;full&gt;" in body and b"<full>" not in body
    for path in ("/i/../config", "/i/%2e%2e%2fconfig", "/v/nothing", "/config.json"):
        assert call("GET", path)[0] == 404


def test_video_answers_ranges(rp, call):
    add_posts(rp)
    url = "/v/post-claudeai-2026-12-29"
    assert call("GET", url)[1] == bytes(range(100))
    status, body, h = call("GET", url, Range="bytes=0-1")
    assert (status, body, h["Content-Range"]) == (206, b"\x00\x01", "bytes 0-1/100")
    assert call("GET", url, Range="bytes=90-")[1] == bytes(range(90, 100))
    assert call("GET", url, Range="bytes=500-")[0] == 416


def test_posted_is_logged_once_and_needs_a_reddit_link(rp, call):
    add_posts(rp)
    path = "/i/post-claudegamedev-2026-12-25"
    assert call("POST", path, {"state": "posted", "url": "https://evil.example/r/x/comments/1"})[0] == 400
    assert call("POST", path, {"state": "posted"}, Origin="https://evil.example")[0] == 403
    assert not rp.logged
    link = "https://www.reddit.com/r/ClaudeGameDev/s/AbC123"
    for _ in range(2):
        assert call("POST", path, {"state": "posted", "url": link})[0] == 303
    assert len(rp.logged) == 1 and link in rp.logged[0] and "visits with utm_content=rf-one-1" in rp.logged[0]
    assert b"A title" not in call("GET", "/")[1]


def test_skipping_or_replying_is_not_logged(rp, call):
    add_posts(rp)
    rp.main(["replies", str(rp.tmp / "r.md")])
    reply = next(i for i in rp.items() if i["kind"] == "reply")
    call("POST", "/i/" + reply["id"], {"state": "posted"})
    call("POST", "/i/post-claudeai-2026-12-29", {"state": "skipped"})
    assert not rp.logged and rp.load("post-claudeai-2026-12-29")["state"] == "skipped"
