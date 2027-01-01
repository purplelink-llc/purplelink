"""Tests for the phone app's alerts (webpush.py), its routes and its page rules. Nothing leaves the machine: a fake `post`
stands in for Apple."""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_office as to  # noqa: E402  (first: it points OFFICE_HOME and friends at a temp dir)
import office  # noqa: E402
import webpush  # noqa: E402

HERE = Path(__file__).resolve().parent
WEB = HERE / "web"
needs_crypto = unittest.skipUnless(webpush.ready(), "the cryptography package is not installed")
APPLE = "https://web.push.apple.com/"


def phone():
    """A made-up iPhone: (its private key, the address and keys it would hand over)."""
    raw = webpush.new_key()
    return raw, {"p256dh": webpush.b64(webpush.key_pair(raw)[1]), "auth": webpush.b64(b"a" * 16)}


def opened(data, raw, auth):
    """What the phone does with a push: the reverse of encrypt()."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    hk = lambda salt, ikm, info, n: HKDF(algorithm=hashes.SHA256(), length=n, salt=salt, info=info).derive(ikm)
    salt, theirs = data[:16], data[21:21 + data[20]]
    key, mine = webpush.key_pair(raw)
    shared = key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), theirs))
    secret = hk(webpush.unb64(auth), shared, b"WebPush: info\0" + mine + theirs, 32)
    plain = AESGCM(hk(salt, secret, b"Content-Encoding: aes128gcm\0", 16)).decrypt(
        hk(salt, secret, b"Content-Encoding: nonce\0", 12), data[21 + data[20]:], None)
    return plain.rstrip(b"\2")


@needs_crypto
class CryptoTests(unittest.TestCase):
    def test_rfc_8291_example(self):
        got = webpush.encrypt(
            b"When I grow up, I want to be a watermelon",
            {"p256dh": "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
             "auth": "BTBZMqHH6r4Tts7J_aSIgg"},
            sender="yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw", salt=webpush.unb64("DGv6ra1nlYgDCS1FRnbzlw"))
        self.assertEqual(webpush.b64(got),
                         "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6Tlz"
                         "AC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")

    def test_signature_names_apple_and_checks_out(self):
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
        raw = webpush.new_key()
        token = webpush.signed(APPLE + "abc", raw).split("t=")[1].split(",")[0]
        head, claims, sig = token.split(".")
        self.assertEqual(json.loads(webpush.unb64(claims))["aud"], "https://web.push.apple.com")
        s = webpush.unb64(sig)
        webpush.key_pair(raw)[0].public_key().verify(
            encode_dss_signature(int.from_bytes(s[:32], "big"), int.from_bytes(s[32:], "big")),
            f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256()))


@needs_crypto
class PhonesTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = Path(d.name) / "push.json"
        self.logs, self.posts, self.code, self.t = [], [], 201, 1_000_000.0
        self.p = webpush.Phones(self.path, lambda **kw: self.logs.append(kw), self.post, lambda: self.t)

    def post(self, url, data, headers):
        self.posts.append((url, data, headers))
        return self.code

    def test_only_an_iphone_address_is_kept(self):
        _, k = phone()
        for bad in ("http://web.push.apple.com/a", "https://evil.example/a", "https://push.apple.com.evil.example/a",
                    "https://evilpush.apple.com/a", "https://web.push.apple.com:8443/a", "https://x@web.push.apple.com/a",
                    "https://[bad/a", ""):
            with self.assertRaises(ValueError, msg=bad):
                self.p.add(bad, **k)
        for keys in ({**k, "auth": "AAAA"}, {**k, "p256dh": k["auth"]}, {**k, "p256dh": "é"}):
            with self.assertRaises(ValueError):
                self.p.add(APPLE + "a", **keys)
        self.assertFalse(self.path.exists())
        self.assertTrue(self.p.add(APPLE + "a", **k))
        self.assertFalse(self.p.add(APPLE + "a", **k))          # the same phone again
        self.assertEqual(self.p.count(), 1)
        self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), 0o600)

    def test_an_alert_reaches_the_phone_and_no_address_is_logged(self):
        raw, k = phone()
        self.p.add(APPLE + "secret-address", **k)
        self.assertEqual(self.p.send("Juno has a question", "2 decisions are waiting.", "https://box/#card=juno", 2), (1, True))
        url, data, headers = self.posts[0]
        said = json.loads(opened(data, raw, k["auth"]))
        self.assertEqual(said["notification"]["navigate"], "https://box/#card=juno")
        self.assertEqual((said["notification"]["title"], said["app_badge"]), ("Juno has a question", 2))
        self.assertEqual(headers["Content-Encoding"], "aes128gcm")
        self.assertNotIn("secret-address", json.dumps(self.logs))

    def test_a_removed_app_is_forgotten_and_an_unused_one_is_not_trusted(self):
        _, k = phone()
        self.p.add(APPLE + "a", **k)
        self.code = 500
        self.assertEqual(self.p.send("t", "b", "u", 0), (0, False))
        self.assertEqual(self.p.count(), 1)                      # Apple's trouble is not the phone's
        self.code, self.t = 201, self.t + webpush.SEEN_S + 1
        self.assertEqual(self.p.send("t", "b", "u", 0), (1, False))      # sent, but ntfy rings too
        self.code = 410
        self.p.send("t", "b", "u", 0)
        self.assertEqual(self.p.count(), 0)
        self.assertEqual(self.p.send("t", "b", "u", 0), (0, False))

    def test_the_key_stays_when_phones_go(self):
        key = self.p.public_key()
        self.p.remove([APPLE + "a"])
        self.assertEqual(webpush.Phones(self.path).public_key(), key)


class PushHttpTests(to.HttpTests):
    def test_app_files_are_served(self):
        for path, kind in (("/sw.js", "text/javascript"), ("/offline.html", "text/html"), ("/static/app.css", "text/css"),
                           ("/static/app.js", "text/javascript"), ("/static/offline.js", "text/javascript")):
            self.assertIn(path, office.FILES)
            self.assertIn(kind, str(office.FILES[path]))

    @needs_crypto
    def test_alert_routes(self):
        sent = []
        self.o.phones.post = lambda url, data, headers: sent.append(url) or 201
        self.o.cfg["tailnet"] = {"host": "box.example"}
        _, k = phone()
        body = {"endpoint": APPLE + "a", **k}
        page = {"Origin": f"http://127.0.0.1:{self.port}", "X-Office-Token": self.token}
        self.assertEqual(self.req("/api/push", body, {"Origin": "https://evil.example"})[0], 403)
        self.assertEqual(self.req("/api/push", body, {"X-Office-Token": self.token})[0], 403)      # not over MCP either: only the page
        self.assertEqual(self.req("/api/push", body, {**page, "X-Office-Token": "wrong"})[0], 401)
        self.assertEqual(self.req("/api/push", {**body, "endpoint": "https://evil.example/a"}, page)[0], 400)
        self.assertEqual(self.req("/api/push", {}, page)[0], 400)
        self.assertEqual(self.o.phones.count(), 0)
        self.assertEqual(self.req("/api/push", body, page)[0], 200)
        self.assertEqual(self.req("/api/push/test", {"endpoint": APPLE + "other"}, page)[0], 400)
        self.assertEqual(self.req("/api/push/test", {"endpoint": APPLE + "a"}, page)[0], 200)
        self.assertEqual(sent, [APPLE + "a"])
        self.assertNotIn(APPLE, (self.o.home / "log.jsonl").read_text())


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class PageTests(unittest.TestCase):
    def node(self, script, *files):
        r = subprocess.run(["node", "-e", script, *[str(WEB / f) for f in files]], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_when_the_page_offers_alerts(self):
        self.assertEqual(self.node(r"""
        require(process.argv[1]);
        const m = globalThis.OfficeAppRules.mode, x = { ready: true, standalone: true, ios: true, push: true, permission: "default" };
        console.log(JSON.stringify([m(x), m({ ...x, permission: "granted" }), m({ ...x, permission: "denied" }),
          m({ ...x, standalone: false }), m({ ...x, standalone: false, ios: false }), m({ ...x, push: false }), m({ ...x, ready: false })]));
        """, "app.js"), ["ask", "on", "blocked", "install", "none", "none", "none"])

    def test_coming_back_opens_one_new_feed(self):
        self.assertEqual(self.node(r"""
        require(process.argv[1]);
        const streams = [], got = [];
        const live = globalThis.Live.make({ token: "old", later: () => {},
          source: (u) => { const s = { u, readyState: 1, close() { this.readyState = 2; } }; streams.push(s); return s; },
          fetch: async () => ({ ok: true, status: 200, text: async () => '<meta name="office-token" content="new">' }) });
        (async () => {
          const feed = live.stream("/api/stream", { up() {}, down() {}, message: (e) => got.push(e.data) });
          await feed.fresh();
          await new Promise((r) => setTimeout(r, 5));
          streams[0].onmessage && streams[0].onmessage({ data: "old" });
          streams[1].onmessage({ data: "new" });
          console.log(JSON.stringify([streams.length, streams[0].readyState, streams[1].u, got.includes("new")]));
        })();
        """, "live.js"), [2, 2, "/api/stream?token=new", True])

    def test_home_says_what_waits(self):
        self.assertEqual(self.node(r"""
        require(process.argv[1]);
        const O = globalThis.Overview, d = (type) => ({ type });
        console.log(JSON.stringify([O.waiting({ decisions: [d("ask"), d("ask"), d("idea")], decisions_n: 3, perms_n: 1, drafts_n: 2 }),
          O.waiting({ decisions: [d("ask")], decisions_n: 40 }), O.hello(3), O.hello(9), O.hello(13), O.hello(20),
          O.hands([{ n: 1, t: 1 }, { n: 4, t: 9 }, { t: 0 }]).map((r) => r.n || 0)]));
        """, "overview.js"), ["2 questions, 1 permission, 1 idea, 2 drafts", "", "Good night", "Good morning", "Good afternoon",
                             "Good evening", [4, 0, 1]])

    def test_page_keeps_the_rules(self):
        html = (WEB / "index.html").read_text()
        self.assertLess(html.index("app.js"), html.index("office.js"))
        for name in ("app.js", "offline.js", "sw.js", "offline.html"):
            self.assertNotIn("style=", (WEB / name).read_text())
        self.assertNotIn("<script>", (WEB / "offline.html").read_text())


if __name__ == "__main__":
    unittest.main()
