"""Twitch user token for Ben's own account, through the Device Code Grant flow (the app's only redirect is
http://localhost with no port, so the browser redirect flow cannot be used). Tokens live in
<state>/twitch_user_token.json (mode 600) and are never printed or logged. The account that is allowed to send is named
in <state>/twitch_login (or RF_TWITCH_LOGIN); the token is refused unless /helix/users says it belongs to that login."""
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from . import config

OAUTH = "https://id.twitch.tv/oauth2/"
HELIX = "https://api.twitch.tv/helix/"
SCOPE = "user:manage:whispers"
VERIFY_URL = "https://www.twitch.tv/activate"
TOKEN_FILE = "twitch_user_token.json"


class AuthError(RuntimeError):
    pass


def http(method, url, headers=None, form=None, body=None):
    """-> (status, parsed json or {}, response headers). Never raises on an HTTP error status."""
    data, hdr = None, dict(headers or {})
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
        hdr["Content-Type"] = "application/x-www-form-urlencoded"
    elif body is not None:
        data = json.dumps(body).encode()
        hdr["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=hdr, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310 (fixed https hosts)
            raw, status, rh = r.read(), r.status, dict(r.headers.items())
    except urllib.error.HTTPError as e:
        raw, status, rh = e.read(), e.code, dict(e.headers.items())
    try:
        return status, (json.loads(raw.decode()) if raw else {}), rh
    except ValueError:
        return status, {}, rh


class TwitchUser:
    def __init__(self, transport=http, clock=time.time, sleep=time.sleep):
        self.t, self.clock, self.sleep = transport, clock, sleep

    # ---- files
    @staticmethod
    def token_path():
        return config.state_dir() / TOKEN_FILE

    def expected_login(self) -> str:
        v = os.environ.get("RF_TWITCH_LOGIN", "").strip().lower()
        f = config.state_dir() / "twitch_login"
        if not v and f.exists():
            v = f.read_text().strip().lower()
        if not v:
            raise AuthError(f"no sender login set: put the Twitch login that may send in {config.state_dir() / 'twitch_login'}")
        return v

    def _ids(self):
        cid = config.secret("RF_TWITCH_CLIENT_ID", "twitch_client_id")
        if not cid:
            raise AuthError("no twitch_client_id in the state folder")
        return cid, config.secret("RF_TWITCH_CLIENT_SECRET", "twitch_client_secret")

    def load(self) -> dict:
        p = self.token_path()
        if not p.exists():
            raise AuthError("no Twitch user token: run cli.py twitch-login")
        return json.loads(p.read_text())

    def save(self, tok: dict) -> None:
        p = self.token_path()
        config.ensure_state()
        fd = os.open(str(p), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(tok, f)
        os.chmod(p, 0o600)

    # ---- device flow
    def login(self, say=print) -> dict:
        expected = self.expected_login()
        cid = config.secret("RF_TWITCH_CLIENT_ID", "twitch_client_id")
        code, uri, dev, interval, deadline = self._start_device()
        say("Open " + uri + " and enter the code " + code + ". Sign in as " + expected + ".")
        while True:
            if self.clock() > deadline:
                raise AuthError("the code expired before it was approved; run twitch-login again")
            self.sleep(interval)
            st, r, _ = self.t("POST", OAUTH + "token", form={
                "client_id": cid, "scopes": SCOPE, "device_code": dev,
                "grant_type": "urn:ietf:params:oauth:grant-type:device_code"})
            if st == 200 and "access_token" in r:
                break
            msg = str(r.get("message", "")).lower()
            if "pending" in msg:
                continue
            if "slow" in msg:
                interval += 5
                continue
            raise AuthError(f"Twitch ended the login (HTTP {st})")
        tok = self._token_from(r)
        who = self._whoami(tok["access_token"], cid)
        if who["login"].lower() != expected:
            raise AuthError("that token belongs to a different Twitch account than the one configured; nothing was stored")
        tok.update(user_id=who["id"], login=who["login"].lower())
        self.save(tok)
        return {"login": tok["login"], "user_id": tok["user_id"]}

    def _start_device(self):
        """Device request with the client id only (no secret is read here). -> (user code, uri, device code, interval, deadline).
        The user code and URI are regex-checked copies: they are what Ben types and opens, not a credential."""
        cid = config.secret("RF_TWITCH_CLIENT_ID", "twitch_client_id")
        if not cid:
            raise AuthError("no twitch_client_id in the state folder")
        st, d, _ = self.t("POST", OAUTH + "device", form={"client_id": cid, "scopes": SCOPE})
        if st != 200 or "device_code" not in d:
            raise AuthError(f"Twitch refused the device request (HTTP {st})")
        m = re.fullmatch(r"[A-Z0-9-]{6,12}", str(d.get("user_code", "")))
        if not m or not str(d.get("verification_uri", "")).startswith(VERIFY_URL):
            raise AuthError("Twitch returned an unexpected device response")
        return (str(m.group(0)), VERIFY_URL, d["device_code"], max(int(d.get("interval", 5)), 1),
                self.clock() + int(d.get("expires_in", 1800)))

    def _token_from(self, r: dict) -> dict:
        return {"access_token": r["access_token"], "refresh_token": r.get("refresh_token", ""),
                "expires_at": self.clock() + int(r.get("expires_in", 3600)), "scope": r.get("scope", [])}

    def _whoami(self, access: str, cid: str) -> dict:
        st, r, _ = self.t("GET", HELIX + "users", headers={"Authorization": "Bearer " + access, "Client-Id": cid})
        if st != 200 or not r.get("data"):
            raise AuthError(f"could not read the token's account (HTTP {st})")
        return r["data"][0]

    # ---- refresh and requests
    def refresh(self) -> dict:
        cid, secret = self._ids()
        tok = self.load()
        form = {"client_id": cid, "grant_type": "refresh_token", "refresh_token": tok.get("refresh_token", "")}
        if secret:
            form["client_secret"] = secret
        st, r, _ = self.t("POST", OAUTH + "token", form=form)
        if st != 200 or "access_token" not in r:
            raise AuthError("could not refresh the Twitch token; run cli.py twitch-login again")
        new = self._token_from(r)
        new["refresh_token"] = new["refresh_token"] or tok.get("refresh_token", "")
        new.update(user_id=tok.get("user_id"), login=tok.get("login"))
        self.save(new)
        return new

    def request(self, method, path, params=None, json_body=None):
        """Helix call with the user token. Refreshes before expiry and once on a 401. -> (status, body, headers)."""
        cid, _ = self._ids()
        tok = self.load()
        if tok["expires_at"] - 60 <= self.clock():
            tok = self.refresh()
        url = HELIX + path + ("?" + urllib.parse.urlencode(params) if params else "")
        for attempt in (0, 1):
            st, body, h = self.t(method, url, headers={"Authorization": "Bearer " + tok["access_token"], "Client-Id": cid}, body=json_body)
            if st == 401 and attempt == 0:
                tok = self.refresh()
                continue
            return st, body, h

    def verify(self) -> dict:
        """The stored token must still belong to the configured login. -> {'login','user_id'}."""
        expected = self.expected_login()
        st, r, _ = self.request("GET", "users")
        if st != 200 or not r.get("data"):
            raise AuthError(f"could not verify the Twitch token (HTTP {st})")
        u = r["data"][0]
        if u["login"].lower() != expected:
            raise AuthError("the stored Twitch token belongs to a different account than the configured one; refusing")
        return {"login": u["login"].lower(), "user_id": u["id"]}
