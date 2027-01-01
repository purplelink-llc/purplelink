"""scripts/reddit_phone.py: who may open the page, what it accepts, and that nothing is pushed or logged twice."""
import http.client
import importlib.util
import json
import tempfile
import threading
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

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


# RFC 8291, appendix A: the standard's own keys and the exact bytes they must give.
PHONE = {"endpoint": "https://web.push.apple.com/abc", "auth": "BTBZMqHH6r4Tts7J_aSIgg",
         "p256dh": "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"}
SEALED = ("DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_"
          "yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")


class Ok:
    status = 200
    __enter__ = lambda self: self
    __exit__ = lambda self, *a: None


class RedditPhone(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("reddit_phone", SCRIPT)
        self.m = m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.tmp = tmp = Path(d.name)
        m.HOME, m.TOPIC_FILE = tmp / "home", tmp / "topic"
        m.HOME.mkdir()
        (tmp / "topic").write_text("t")
        (m.HOME / "config.json").write_text(f'{{"host": "{HOST}", "login": "{LOGIN}"}}')
        (tmp / "r.md").write_text(REPLIES)
        (tmp / "p.md").write_text(POSTS)
        (tmp / "v.mp4").write_bytes(bytes(range(100)))
        self.sent, self.logged = [], []
        for target, fake in ((m.urllib.request, ("urlopen", lambda req, timeout: self.sent.append(req) or Ok())),
                             (m.subprocess, ("run", lambda cmd, **k: self.logged.append(cmd))),
                             (m, ("print", lambda *a, **k: None))):
            p = mock.patch.object(target, *fake, create=True)
            p.start()
            self.addCleanup(p.stop)

    def serve(self):
        srv = self.m.ThreadingHTTPServer(("127.0.0.1", 0), self.m.Handler)
        srv.config, srv.current = self.m.config(), None
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.port = srv.server_port

    def call(self, method, path, form=None, **headers):
        h = {"Host": HOST, "Tailscale-User-Login": LOGIN, "Origin": f"https://{HOST}"}
        h.update({k.replace("_", "-"): v for k, v in headers.items()})
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        self.addCleanup(c.close)
        c.request(method, path, urllib.parse.urlencode(form) if form else None, {k: v for k, v in h.items() if v})
        r = c.getresponse()
        return r.status, r.read(), r.headers

    def add_posts(self):
        self.m.main(["posts", str(self.tmp / "p.md"), "--subs", "ClaudeGameDev,ClaudeAI", "--video",
                     str(self.tmp / "v.mp4"), "--product", "rubblefront"])

    def test_replies_are_unwrapped_and_pushed_once(self):
        for _ in range(2):
            self.m.main(["replies", str(self.tmp / "r.md")])
        self.assertEqual(len(self.sent), 1)
        it = self.m.items()[0]
        self.assertEqual(it["body"], "First line wrapped here.\n\nDisclosure: I made it.")
        self.assertEqual((it["sub"], it["product"], it["title"]), ("mac", "Legroom", "Disk <full>"))
        self.assertIn(f"https://{HOST}/i/{it['id']}".encode(), self.sent[0].data)
        self.assertIn(b"shortcuts://run-shortcut?name=Reddit%20Reply", self.sent[0].data)
        self.assertLess(len(self.sent[0].data), 4096)

    def test_posts_go_out_one_a_day_and_an_unposted_one_comes_back(self):
        self.add_posts()
        self.assertFalse(self.sent)
        self.m.main(["next"])
        self.m.main(["next"])
        self.assertEqual([b"claudegamedev" in r.data for r in self.sent], [True, True])
        it = self.m.load("post-claudegamedev-2026-12-25")
        self.assertEqual((it["flair"], it["title"]), ("Release", "A title & more"))
        self.m.close(it, "posted")
        self.m.main(["next"])
        self.assertEqual(len(self.sent), 2)  # posted today: nothing more
        it["closed"] = "2026-12-01T10:00:00"
        self.m.save(it)
        self.m.main(["next"])
        self.assertIn(b"claudeai", self.sent[2].data)

    def test_dry_run_saves_and_sends_nothing(self):
        self.m.main(["replies", str(self.tmp / "r.md"), "--dry-run"])
        self.assertFalse(self.sent or self.m.items())

    def test_strangers_are_refused_everywhere(self):
        self.add_posts()
        self.serve()
        for bad in ({"Tailscale_User_Login": ""}, {"Tailscale_User_Login": "x"}, {"Host": "127.0.0.1"}):
            for path in ("/", "/i/post-claudeai-2026-12-29", "/v/post-claudeai-2026-12-29", "/clip", "/shortcut", "/data", "/app.js", "/sw.js", "/icon.png"):
                with self.subTest(bad=bad, path=path):
                    self.assertEqual(self.call("GET", path, **bad)[0], 403)
            self.assertEqual(self.call("POST", "/i/post-claudeai-2026-12-29", {"state": "posted"}, **bad)[0], 403)
            self.assertEqual(self.call("POST", "/push", PHONE, **bad)[0], 403)
        self.assertEqual(self.m.load("post-claudeai-2026-12-29")["state"], "waiting")

    def test_data_carries_the_text_as_it_is_and_paths_lead_nowhere(self):
        self.m.main(["replies", str(self.tmp / "r.md")])
        self.serve()
        status, body, h = self.call("GET", "/data")
        self.assertEqual((status, h["Content-Type"], h["X-Content-Type-Options"]), (200, "application/json", "nosniff"))
        self.assertEqual(json.loads(body)["items"][0]["title"], "Disk <full>")  # the app writes it with textContent
        self.assertNotIn("unsafe", h["Content-Security-Policy"])
        for path in ("/", "/i/" + self.m.items()[0]["id"], "/app.js", "/app.css", "/sw.js", "/icon.png", "/app.webmanifest"):
            self.assertEqual(self.call("GET", path)[0], 200)
        for path in ("/v/nothing", "/config.json", "/push.json", "/../config.json", "/shortcut"):
            self.assertEqual(self.call("GET", path)[0], 404)

    def test_app_never_builds_html_from_text(self):
        js = (SCRIPT.parent / "reddit_phone_app/app.js").read_text()
        for bad in ("innerHTML", "insertAdjacentHTML", "outerHTML", "document.write"):
            self.assertNotIn(bad, js)

    def test_an_edit_is_kept_with_its_original_and_an_answer_can_be_taken_back(self):
        self.m.main(["replies", str(self.tmp / "r.md")])
        self.serve()
        item = self.m.items()[0]["id"]
        first = self.m.items()[0]["body"]
        for text in ("One\r\n\r\nTwo", "Three"):
            self.assertEqual(self.call("POST", "/i/" + item, {"body": text})[0], 204)
        it = self.m.load(item)
        self.assertEqual((it["body"], it["original"], it["state"]), ("Three", first, "waiting"))
        self.call("POST", "/i/" + item, {"state": "posted"})
        self.assertEqual(self.m.app_data()["items"][0]["state"], "posted")  # still there to correct
        self.call("POST", "/i/" + item, {"state": "waiting"})
        self.assertEqual(self.m.load(item)["state"], "waiting")

    def test_list_puts_todays_pick_first_and_forgets_yesterdays(self):
        md = "# Drafts\n\n" + "\n".join(
            REPLIES.split("\n\n", 1)[1].replace("1abcde", f"1abcd{n}").replace("r/mac:", f"r/{sub}:").replace("A day old", note)
            for n, (sub, note) in enumerate((("pick", "BEST ONE TODAY. A day old"), ("second", "A day old"), ("third", "A day old"))))
        (self.tmp / "r.md").write_text(md)
        self.m.main(["replies", str(self.tmp / "r.md"), "--no-push"])
        for it in self.m.items():  # the pick is the oldest, so newest first alone would put it last
            self.m.save({**it, "order": ["pick", "second", "third"].index(it["sub"])})
        self.assertEqual([i["sub"] for i in self.m.app_data()["items"] if i["best"]], ["pick"])
        self.assertEqual(next(i for i in self.m.app_data()["items"] if i["best"])["note"], "A day old, 9 comments.")
        yesterday = (self.m.now() - self.m.dt.timedelta(days=1)).isoformat()
        pick = next(i for i in self.m.items() if i["sub"] == "pick")
        self.m.save({**pick, "added": yesterday})
        self.assertEqual([(i["sub"], i["best"]) for i in self.m.app_data()["items"]], [("third", False), ("second", False), ("pick", False)])

    def test_clip_is_the_body_of_the_next_waiting_post(self):
        self.serve()
        self.assertEqual(self.call("GET", "/clip")[0], 404)  # never a guess
        self.add_posts()
        self.assertEqual(self.call("GET", "/clip")[1].splitlines()[0], b"Hello **there**")

    def test_video_answers_ranges(self):
        self.add_posts()
        self.serve()
        url = "/v/post-claudeai-2026-12-29"
        self.assertEqual(self.call("GET", url)[1], bytes(range(100)))
        status, body, h = self.call("GET", url, Range="bytes=0-1")
        self.assertEqual((status, body, h["Content-Range"]), (206, b"\x00\x01", "bytes 0-1/100"))
        self.assertEqual(self.call("GET", url, Range="bytes=90-")[1], bytes(range(90, 100)))
        self.assertEqual(self.call("GET", url, Range="bytes=500-")[0], 416)

    def test_posted_needs_a_reddit_link_and_is_logged_once(self):
        self.add_posts()
        self.serve()
        path = "/i/post-claudegamedev-2026-12-25"
        bad = {"state": "posted", "link": "https://evil.example/r/x/comments/1"}
        self.assertEqual(self.call("POST", path, bad)[0], 204)
        self.assertNotIn("posted_url", self.m.load(path[3:]))  # the answer counts, the wrong link does not
        self.assertEqual(self.call("POST", path, {"state": "posted"}, Origin="https://evil.example")[0], 403)
        link = "https://www.reddit.com/r/ClaudeGameDev/s/AbC123"
        for _ in range(2):
            self.assertEqual(self.call("POST", path, {"state": "posted", "link": link})[0], 204)
        self.assertFalse(self.logged)  # a web request never runs a command
        self.m.main(["log"])
        self.m.main(["log"])
        self.assertEqual(len(self.logged), 1)
        self.assertIn(link, self.logged[0])
        self.assertIn("visits with utm_content=rf-one-1", self.logged[0])

    def test_skips_and_replies_are_not_logged(self):
        self.add_posts()
        self.m.main(["replies", str(self.tmp / "r.md")])
        self.serve()
        reply = next(i for i in self.m.items() if i["kind"] == "reply")
        self.call("POST", "/i/" + reply["id"], {"state": "posted"})
        self.call("POST", "/i/post-claudeai-2026-12-29", {"state": "skipped"})
        self.m.main(["log"])
        self.assertFalse(self.logged)
        self.assertEqual(self.m.load("post-claudeai-2026-12-29")["state"], "skipped")

    def test_push_encryption_matches_the_standard(self):
        sealed = self.m.encrypt(b"When I grow up, I want to be a watermelon", PHONE, "yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw",
                                self.m.unb64("DGv6ra1nlYgDCS1FRnbzlw"))
        self.assertEqual(self.m.b64(sealed), SEALED)

    def test_the_app_gets_pushes_and_ntfy_is_the_fallback(self):
        self.serve()
        self.assertEqual(self.call("POST", "/push", PHONE, Origin="https://evil.example")[0], 403)
        for bad in ("https://evil.example/x", "http://web.push.apple.com/x", "https://web.push.apple.com.evil.example/x",
                    "https://web.push.apple.com@evil.example/x", "https://web.push.apple.com:22/x", ""):
            self.assertEqual(self.call("POST", "/push", {**PHONE, "endpoint": bad})[0], 400, bad)
        self.assertFalse(self.sent)
        for _ in range(2):  # opening the app again must not notify again
            self.assertEqual(self.call("POST", "/push", PHONE)[0], 204)
        self.assertEqual([r.full_url for r in self.sent], [PHONE["endpoint"]])
        self.assertEqual((self.m.HOME / "push.json").stat().st_mode & 0o777, 0o600)
        self.m.main(["replies", str(self.tmp / "r.md")])
        self.assertEqual([r.full_url for r in self.sent], [PHONE["endpoint"]] * 2)
        self.assertNotIn(b"Legroom", self.sent[1].data)  # only the phone can read it
        self.assertLess(len(self.sent[1].data), 4096)

        def gone(req, timeout):
            if "apple" in req.full_url:
                raise self.m.urllib.error.HTTPError(req.full_url, 410, "Gone", {}, None)
            self.sent.append(req)
            return Ok()
        self.add_posts()
        with mock.patch.object(self.m.urllib.request, "urlopen", gone):
            self.m.main(["next"])
        self.assertEqual(self.sent[2].full_url, self.m.NTFY)
        self.assertEqual(self.m.push_state()["phones"], [])


if __name__ == "__main__":
    unittest.main()
