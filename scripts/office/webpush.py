"""Notifications for the Office on Ben's iPhone (2026-12-31). The page saved to the home screen is an app; iOS lets such
an app get Web Push, straight from this Mac to Apple, encrypted so that only the phone can read it.

One private file (0600, in the Office home, never in the repo) holds this server's signing key and the phones that asked
for alerts. Only Apple push addresses are accepted, so the file can never make the Office call any other host.

Needs the cryptography package. Without it `ready()` is False, the page offers nothing and alerts go to ntfy as before.
Encryption and signing (RFC 8291, RFC 8292) are shared with scripts/reddit_phone.py."""
import base64
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

HOSTS = ".push.apple.com"
SUBJECT = "mailto:push@example.com"      # the standard asks for a contact; ours stays private
MAX_PHONES = 5
SEEN_S = 3 * 86400       # a phone that has not opened the app for this long may have lost its alerts: ntfy rings too
TTL_S = 12 * 3600


def b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def unb64(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def ready():
    try:
        import cryptography  # noqa: F401
        return True
    except ImportError:
        return False


def new_key():
    from cryptography.hazmat.primitives.asymmetric import ec
    return b64(ec.generate_private_key(ec.SECP256R1()).private_numbers().private_value.to_bytes(32, "big"))


def key_pair(raw):
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    key = ec.derive_private_key(int.from_bytes(unb64(raw), "big"), ec.SECP256R1())
    return key, key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)


def encrypt(text, phone, sender=None, salt=None):
    """RFC 8291 (Web Push message encryption), one record. sender and salt are fixed only by the test vector."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    def hkdf(salt, secret, info, size):
        return HKDF(algorithm=hashes.SHA256(), length=size, salt=salt, info=info).derive(secret)

    salt = salt or os.urandom(16)
    key, public = key_pair(sender or new_key())
    theirs = unb64(phone["p256dh"])
    shared = key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), theirs))
    secret = hkdf(unb64(phone["auth"]), shared, b"WebPush: info\0" + theirs + public, 32)
    sealed = AESGCM(hkdf(salt, secret, b"Content-Encoding: aes128gcm\0", 16)).encrypt(
        hkdf(salt, secret, b"Content-Encoding: nonce\0", 12), text + b"\2", None)
    return salt + (4096).to_bytes(4, "big") + bytes([len(public)]) + public + sealed


def signed(endpoint, raw):
    """The VAPID header (RFC 8292): says which server sends, so Apple accepts the push."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    key, public = key_pair(raw)
    claims = {"aud": "https://" + urllib.parse.urlsplit(endpoint).netloc, "exp": int(time.time()) + TTL_S, "sub": SUBJECT}
    head = ".".join(b64(json.dumps(part).encode()) for part in ({"typ": "JWT", "alg": "ES256"}, claims))
    r, s = decode_dss_signature(key.sign(head.encode(), ec.ECDSA(hashes.SHA256())))
    return f"vapid t={head}.{b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}, k={b64(public)}"


def message(title, body, url, badge):
    """Safari's declarative form: the phone shows it and opens `navigate` on a tap, with no worker involved. Older
    iPhones hand the same JSON to the worker (web/sw.js). The badge sits in both places iOS has looked for it."""
    return json.dumps({"web_push": 8030, "app_badge": badge, "notification": {
        "title": title[:120], "body": body[:300], "navigate": url, "app_badge": str(badge)}}, ensure_ascii=False).encode()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):
        return None


def _post(url, data, headers):
    """-> the HTTP status; 0 when Apple could not be reached."""
    req = urllib.request.Request(url, data=data, method="POST", headers=headers)
    try:
        with urllib.request.build_opener(_NoRedirect).open(req, timeout=15) as r:
            return r.status
    except urllib.error.HTTPError as ex:
        return ex.code
    except OSError:
        return 0


class Phones:
    def __init__(self, path, log=lambda **kw: None, post=None, clock=time.time):
        self.path, self.log, self.post, self.clock = path, log, post or _post, clock
        self.lock = threading.RLock()

    def _read(self):
        try:
            st = json.loads(self.path.read_text())
            return st if isinstance(st, dict) and st.get("key") else None
        except FileNotFoundError:
            return None

    def _save(self, st):
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(st, f, indent=1)
        os.chmod(tmp, 0o600)
        tmp.replace(self.path)

    def public_key(self):
        with self.lock:
            st = self._read()
            if not st:
                st = {"key": new_key(), "phones": []}
                self._save(st)
            return b64(key_pair(st["key"])[1])

    def count(self):
        with self.lock:
            return len((self._read() or {}).get("phones") or [])

    def add(self, endpoint, p256dh, auth):
        """Keep this phone's address (or note that it is still there). ValueError when it is not an iPhone's."""
        try:
            u = urllib.parse.urlsplit(str(endpoint))
            ok = (u.scheme == "https" and not u.port and "@" not in u.netloc and (u.hostname or "").endswith(HOSTS)
                  and len(endpoint) < 1000 and len(unb64(p256dh)) == 65 and len(unb64(auth)) == 16)
        except (ValueError, TypeError):
            ok = False
        if not ok:
            raise ValueError("not an iPhone notification address")
        with self.lock:
            self.public_key()
            st = self._read()
            new = all(p["endpoint"] != endpoint for p in st["phones"])
            st["phones"] = ([p for p in st["phones"] if p["endpoint"] != endpoint]
                            + [{"endpoint": endpoint, "p256dh": p256dh, "auth": auth, "seen": round(self.clock())}])[-MAX_PHONES:]
            self._save(st)
        if new:
            self.log(ev="phone-added")
        return new

    def remove(self, endpoints):
        with self.lock:
            st = self._read()
            if st:
                st["phones"] = [p for p in st["phones"] if p["endpoint"] not in endpoints]
                self._save(st)

    def send(self, title, body, url, badge, only=None):
        """-> (how many phones Apple took it for, whether one of those opened the app lately)."""
        with self.lock:
            st = self._read()
        phones = [p for p in (st or {}).get("phones") or [] if only is None or p["endpoint"] == only]
        if not phones or not ready():
            return 0, False
        text, sent, lately, gone, codes = message(title, body, url, badge), 0, False, [], []
        for p in phones:
            try:
                code = self.post(p["endpoint"], encrypt(text, p), {
                    "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream", "TTL": str(TTL_S),
                    "Urgency": "high", "Authorization": signed(p["endpoint"], st["key"])})
            except ValueError:           # a damaged key in the file: this phone cannot be reached
                code = -1
            codes.append(code)
            if 200 <= code < 300:
                sent += 1
                lately = lately or self.clock() - (p.get("seen") or 0) < SEEN_S
            elif code in (404, 410):     # the app was removed, or notifications were turned off
                gone.append(p["endpoint"])
        if gone:
            self.remove(gone)
        self.log(ev="push-app", sent=sent, codes=codes, gone=len(gone))      # never an address
        return sent, lately
