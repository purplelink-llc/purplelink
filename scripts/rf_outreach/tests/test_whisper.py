import datetime as dt
import json
import os
import stat
import subprocess
import sys

import pytest

from rf_outreach import cli, config, store, twitch_auth, whisper

TODAY = dt.date(2026, 12, 15)
QUEUE = config.queue_script()
KEYS = ["AAAAA-BBBBB-CCCCC", "DDDDD-EEEEE-FFFFF", "GGGGG-HHHHH-IIIII", "JJJJJ-KKKKK-LLLLL"]


@pytest.fixture
def db():
    return store.connect()


def add_streamer(db, handle, name=None, kind="none", size=300, title="MENACE campaign day 3", game_signal=True, extra=None):
    row = dict(key=f"twitch:{handle}", platform="twitch", handle=handle, name=name or handle.title(), url=f"https://twitch.tv/{handle}",
               language="english", size=size, size_kind="viewers", last_active="2026-12-10", last_active_src="api", verified_at="2026-12-14",
               list_kind="twitch-discovered", list_fit=3, contact_kind=kind, contact_route="", source="x", games="MENACE", raw_row="")
    row.update(extra or {})
    db.execute(f"INSERT INTO creator({','.join(row)}) VALUES({','.join('?' * len(row))})", list(row.values()))
    cid = db.execute("SELECT id FROM creator WHERE handle=?", (handle,)).fetchone()["id"]
    if game_signal:
        db.execute("INSERT INTO signal(creator_id, kind, title, date, url, source) VALUES(?,?,?,?,?,?)",
                   (cid, "video", title, "2026-12-10", f"https://www.twitch.tv/videos/{abs(hash(handle)) % 10**8}", "twitch-api"))
    db.commit()
    return cid


# ------------------------------------------------------------ fake Twitch
class FakeTwitch:
    """Records every call; scripted replies by (method, path-suffix)."""
    def __init__(self, login="sender", whisper_replies=None):
        self.calls, self.login, self.whisper_replies = [], login, list(whisper_replies or [])
        self.clock = 1000.0
        self.token_hits = 0
        self.user_401_once = False

    def __call__(self, method, url, headers=None, form=None, body=None):
        self.calls.append((method, url, dict(headers or {}), form, body))
        if url.endswith("/oauth2/device"):
            return 200, {"device_code": "dc", "user_code": "ABCD1234", "verification_uri": "https://www.twitch.tv/activate",
                         "interval": 5, "expires_in": 600}, {}
        if url.endswith("/oauth2/token"):
            if form.get("grant_type") == "refresh_token":
                return 200, {"access_token": "new-access", "refresh_token": "new-refresh", "expires_in": 3600}, {}
            self.token_hits += 1
            if self.token_hits < 3:
                return 400, {"message": "authorization_pending"}, {}
            return 200, {"access_token": "acc", "refresh_token": "ref", "expires_in": 3600, "scope": ["user:manage:whispers"]}, {}
        if "/helix/users" in url:
            if self.user_401_once and headers["Authorization"] == "Bearer acc":
                return 401, {"message": "Invalid OAuth token"}, {}
            if "login=" in url:
                return 200, {"data": [{"id": "222", "login": url.split("login=")[1]}]}, {}
            return 200, {"data": [{"id": "111", "login": self.login}]}, {}
        if "/helix/whispers" in url:
            st, b = self.whisper_replies.pop(0) if self.whisper_replies else (204, {})
            return st, b, {}
        raise AssertionError(url)


def make_user(fake):
    return twitch_auth.TwitchUser(transport=fake, clock=lambda: fake.clock, sleep=lambda s: setattr(fake, "clock", fake.clock + s))


@pytest.fixture
def creds(sandbox):
    s = config.ensure_state()
    (s / "twitch_client_id").write_text("cid")
    (s / "twitch_client_secret").write_text("csecret")
    (s / "twitch_login").write_text("sender")


# ------------------------------------------------------------ auth
def test_device_flow_polls_then_stores_600(creds):
    f = FakeTwitch()
    who = make_user(f).login(say=lambda m: None)
    assert who == {"login": "sender", "user_id": "111"}
    dev = [c for c in f.calls if c[1].endswith("/oauth2/device")][0]
    assert dev[3] == {"client_id": "cid", "scopes": "user:manage:whispers"}
    assert f.token_hits == 3                                   # two pending replies, then success
    p = twitch_auth.TwitchUser.token_path()
    assert stat.S_IMODE(p.stat().st_mode) == 0o600
    assert json.loads(p.read_text())["access_token"] == "acc"


def test_login_never_prints_token(creds, capsys):
    make_user(FakeTwitch()).login()
    out = capsys.readouterr().out
    assert "ABCD1234" in out and "acc" not in out.replace("activate", "")


def test_wrong_login_refused_and_nothing_stored(creds):
    f = FakeTwitch(login="someoneelse")
    with pytest.raises(twitch_auth.AuthError, match="different"):
        make_user(f).login(say=lambda m: None)
    assert not twitch_auth.TwitchUser.token_path().exists()


def test_no_expected_login_refuses(sandbox):
    (config.ensure_state() / "twitch_client_id").write_text("cid")
    with pytest.raises(twitch_auth.AuthError, match="login"):
        make_user(FakeTwitch()).login(say=lambda m: None)


def test_refresh_on_expiry_and_on_401(creds):
    f = FakeTwitch()
    u = make_user(f)
    u.login(say=lambda m: None)
    f.clock += 4000                                            # expired
    u.request("GET", "users")
    assert json.loads(u.token_path().read_text())["access_token"] == "new-access"
    # 401 path: store the old token again with a long expiry
    tok = json.loads(u.token_path().read_text()); tok.update(access_token="acc", expires_at=f.clock + 9999); u.save(tok)
    f.user_401_once = True
    st, _, _ = u.request("GET", "users")
    assert st == 200 and json.loads(u.token_path().read_text())["refresh_token"] == "new-refresh"


def test_verify_refuses_token_for_other_account(creds):
    f = FakeTwitch()
    u = make_user(f)
    u.login(say=lambda m: None)
    f.login = "intruder"
    with pytest.raises(twitch_auth.AuthError):
        u.verify()


# ------------------------------------------------------------ candidates and text
def test_candidate_selection(db):
    add_streamer(db, "okstreamer", "Ok Streamer")
    add_streamer(db, "hasemail", kind="email", extra={"contact_route": "a@example-test.org"})
    add_streamer(db, "toosmall", size=10)
    add_streamer(db, "nogame", title="just chatting")
    add_streamer(db, "gsu", extra={"raw_row": "georgia state professor"})
    add_streamer(db, "suppressed1")
    store.add_suppression(db, "handle", "suppressed1", "no-ai")
    add_streamer(db, "emailed")
    db.execute("INSERT INTO message(creator_id, kind, status, utm_content) SELECT id,'first','sent','rf-cr-emailed' FROM creator WHERE handle='emailed'")
    add_streamer(db, "stale", extra={"last_active": "2026-08-01"})
    add_streamer(db, "unverified", extra={"last_active_src": "list", "verified_at": None})
    db.commit()
    cands, counts = whisper.candidates(db, TODAY)
    assert [d["creator"]["handle"] for d in cands] == ["okstreamer"]
    assert cands[0]["game"] == "MENACE"
    assert counts["already_contacted"] == 1 and counts["off_genre"] + counts["no_game"] == 1


def test_no_contact_txt_is_honoured(db, sandbox):
    add_streamer(db, "listed", "Listed Person")
    (config.ensure_state() / "no_contact.txt").write_text("Listed Person\n")
    from rf_outreach import pipeline
    pipeline.ingest(db)
    assert whisper.candidates(db, TODAY)[0] == []


def test_text_shape_and_cap(db):
    t = whisper.whisper_text("Ok Streamer", "MENACE", "rf-tw-okstreamer")
    assert t.startswith("Hi Ok Streamer, I'm Ben.") and "<KEY>" in t and "utm_source=creator-whisper" in t
    assert "utm_content=rf-tw-okstreamer" in t and "starts January 12" in t and t.endswith("No need to reply.")
    assert whisper.whisper_problems(t) == []
    assert len(t.replace("<KEY>", "X" * 17)) <= 450
    long_game = "G" * 300
    assert any("characters" in p for p in whisper.whisper_problems(whisper.whisper_text("A", long_game, "rf-tw-a")))
    assert "!" not in t and "—" not in t
    assert any("exclamation" in p for p in whisper.whisper_problems(t + "!"))


def test_odd_display_name_falls_back_to_login(db):
    add_streamer(db, "plainlogin", name="!!! Shouty \U0001F525")
    c = db.execute("SELECT * FROM creator WHERE handle='plainlogin'").fetchone()
    assert whisper.greeting(c) == "plainlogin"


# ------------------------------------------------------------ keys
def write_csv(tmp, rows):
    p = tmp / "keys.csv"
    p.write_text("Key\n" + "\n".join(rows) + "\n")
    return p


def test_import_assign_unique_and_masked(db, sandbox, capsys):
    for h in ("one", "two", "three"):
        add_streamer(db, h)
    cands, _ = whisper.candidates(db, TODAY)
    assert len(cands) == 3
    assert [r[1] for r in whisper.queue_whispers(db, cands, TODAY)] and True
    imp = whisper.import_keys(db, write_csv(sandbox, KEYS[:2] + [KEYS[0]]), TODAY)
    assert imp == {"keys_in_file": 2, "imported": 2, "already_known": 0}
    assert whisper.import_keys(db, write_csv(sandbox, KEYS[:2]), TODAY)["imported"] == 0
    r = whisper.assign_keys(db, TODAY)
    assert len(r["assigned"]) == 2 and r["without_key"] == 1 and r["unused_left"] == 0
    assert all(m.startswith("...") and len(m) == 7 for _, m in r["assigned"])
    assert whisper.assign_keys(db, TODAY)["assigned"] == []                      # idempotent, never a second key
    owners = db.execute("SELECT message_id FROM steam_key WHERE status='assigned'").fetchall()
    assert len({o[0] for o in owners}) == 2
    whisper.import_keys(db, write_csv(sandbox, KEYS), TODAY)
    assert len(whisper.assign_keys(db, TODAY)["assigned"]) == 1
    cli.main(["--today", TODAY.isoformat(), "status"])
    out = capsys.readouterr().out
    assert not any(k in out for k in KEYS)


def test_cli_prints_no_key(sandbox, capsys):
    p = write_csv(sandbox, KEYS)
    cli.main(["--today", TODAY.isoformat(), "keys-import", str(p)])
    assert not any(k in capsys.readouterr().out for k in KEYS)


# ------------------------------------------------------------ queue, gating, sending
def queue_cmd(*args):
    return subprocess.run([sys.executable, str(QUEUE), *args], capture_output=True, text=True)


def setup_queue(db, sandbox, handles, with_keys=True):
    for h in handles:
        add_streamer(db, h)
    cands, _ = whisper.candidates(db, TODAY)
    queued = whisper.queue_whispers(db, cands, TODAY)
    assert all(q[1].startswith("q-") for q in queued), queued
    if with_keys:
        whisper.import_keys(db, write_csv(sandbox, KEYS), TODAY)
        whisper.assign_keys(db, TODAY)
    return dict(queued)


def approve(qid):
    p = queue_cmd("approve", qid, "--by-ben")
    assert p.returncode == 0, p.stdout + p.stderr


def no_sleep(log):
    return lambda s: log.append(s)


def test_needs_ben_blocks_plain_approve(db, sandbox):
    q = setup_queue(db, sandbox, ["alpha"])
    text = next((whisper.queue_root() / "pending").glob("*.md")).read_text()
    assert "needs_ben: true" in text and "<KEY>" in text and not any(k in text for k in KEYS)
    assert "VOD: https://www.twitch.tv/videos/" in text
    p = queue_cmd("approve", q["alpha"])                       # what the daily auto-approve task does
    assert p.returncode != 0 and "needs Ben" in (p.stdout + p.stderr)


def test_unapproved_and_unkeyed_are_never_sent(db, sandbox, creds):
    q = setup_queue(db, sandbox, ["alpha", "beta"])
    approve(q["alpha"])
    db.execute("UPDATE steam_key SET status='unused', message_id=NULL WHERE message_id=(SELECT id FROM message WHERE queue_id=?)", (q["alpha"],))
    db.commit()
    f = FakeTwitch(); u = make_user(f); u.login(say=lambda m: None)
    f.calls.clear()
    res = whisper.send_whispers(db, u, TODAY, sleep=no_sleep([]))
    assert res["sent"] == 0 and {w for _, w in res["skipped"]} == {"no key assigned", "not approved yet"}
    assert not any("/whispers" in c[1] for c in f.calls)


def test_send_marks_done_records_key_and_spaces(db, sandbox, creds):
    q = setup_queue(db, sandbox, ["alpha", "beta"])
    for v in q.values():
        approve(v)
    f = FakeTwitch(); u = make_user(f); u.login(say=lambda m: None)
    gaps = []
    res = whisper.send_whispers(db, u, TODAY, sleep=no_sleep(gaps), rng=lambda a, b: 33.0)
    assert res["sent"] == 2 and gaps == [33.0]                 # spacing between, not before the first
    posts = [c for c in f.calls if "/helix/whispers" in c[1]]
    assert len(posts) == 2 and "from_user_id=111" in posts[0][1] and "to_user_id=222" in posts[0][1]
    assert posts[0][4]["message"].count("-") >= 2 and "<KEY>" not in posts[0][4]["message"]
    assert db.execute("SELECT COUNT(*) FROM steam_key WHERE status='spent'").fetchone()[0] == 2
    assert db.execute("SELECT COUNT(*) FROM message WHERE kind='whisper' AND status='sent'").fetchone()[0] == 2
    assert db.execute("SELECT COUNT(*) FROM send").fetchone()[0] == 2
    assert len(list((whisper.queue_root() / "done").glob("*.md"))) == 2
    done_text = "".join(p.read_text() for p in (whisper.queue_root() / "done").glob("*.md"))
    assert not any(k in done_text for k in KEYS)
    assert whisper.send_whispers(db, u, TODAY, sleep=no_sleep([]))["sent"] == 0   # nothing sent twice


def test_daily_cap(db, sandbox, creds):
    q = setup_queue(db, sandbox, ["alpha", "beta"])
    for v in q.values():
        approve(v)
    for i in range(config.WHISPER_DAY_CAP - 1):
        db.execute("INSERT INTO whisper_log(message_id, attempted_at, outcome) VALUES(0, ?, 'sent')", (TODAY.isoformat() + "T08:00:00",))
    db.commit()
    f = FakeTwitch(); u = make_user(f); u.login(say=lambda m: None)
    assert whisper.send_whispers(db, u, TODAY, sleep=no_sleep([]))["sent"] == 1
    assert whisper.send_whispers(db, u, TODAY, sleep=no_sleep([]))["stopped"] == "daily cap reached"


def test_queue_stops_at_daily_cap(db):
    for i in range(12):
        add_streamer(db, f"s{i:02d}")
    cands, _ = whisper.candidates(db, TODAY)
    assert len(whisper.queue_whispers(db, cands, TODAY)) == config.WHISPER_DAY_CAP


def test_blocked_recipient_recorded_and_moves_on(db, sandbox, creds):
    q = setup_queue(db, sandbox, ["alpha", "beta"])
    for v in q.values():
        approve(v)
    f = FakeTwitch(whisper_replies=[(403, {"message": "The recipient's settings prevent this sender from whispering them."}), (204, {})])
    u = make_user(f); u.login(say=lambda m: None)
    res = whisper.send_whispers(db, u, TODAY, sleep=no_sleep([]))
    assert res["blocked"] == 1 and res["sent"] == 1 and not res["stopped"]
    assert db.execute("SELECT COUNT(*) FROM message WHERE status='blocked'").fetchone()[0] == 1
    assert db.execute("SELECT COUNT(*) FROM steam_key WHERE status='spent'").fetchone()[0] == 2   # blocked key is not reused


@pytest.mark.parametrize("status,body", [(429, {"message": "Rate limit exceeded"}), (400, {"message": "bad"}), (403, {"message": "Sender must verify phone"})])
def test_other_4xx_stop_the_run_and_key_stays_spent(db, sandbox, creds, status, body):
    q = setup_queue(db, sandbox, ["alpha", "beta"])
    for v in q.values():
        approve(v)
    f = FakeTwitch(whisper_replies=[(status, body)])
    u = make_user(f); u.login(say=lambda m: None)
    res = whisper.send_whispers(db, u, TODAY, sleep=no_sleep([]))
    assert res["sent"] == 0 and str(status) in res["stopped"]
    assert len([c for c in f.calls if "/helix/whispers" in c[1]]) == 1
    assert db.execute("SELECT COUNT(*) FROM steam_key WHERE status='spent'").fetchone()[0] == 1
    assert db.execute("SELECT COUNT(*) FROM message WHERE status='failed'").fetchone()[0] == 1


def test_edited_queue_text_is_refused(db, sandbox, creds):
    q = setup_queue(db, sandbox, ["alpha"])
    approve(q["alpha"])
    p = next((whisper.queue_root() / "approved").glob("*.md"))
    p.write_text(p.read_text().replace("Hi Alpha", "Hi Someone"))
    f = FakeTwitch(); u = make_user(f); u.login(say=lambda m: None)
    res = whisper.send_whispers(db, u, TODAY, sleep=no_sleep([]))
    assert res["sent"] == 0 and res["skipped"][0][1].startswith("queue item text")


def test_dry_run_masks_key_and_sends_nothing(db, sandbox, creds):
    q = setup_queue(db, sandbox, ["alpha"])
    approve(q["alpha"])
    f = FakeTwitch(); u = make_user(f)
    lines = []
    res = whisper.send_whispers(db, u, TODAY, dry_run=True, say=lines.append)
    assert res["would_send"] == 1 and "..." in lines[0] and not any(k in lines[0] for k in KEYS)
    assert f.calls == []


def test_pause_blocks_cli_and_stops_mid_run(db, sandbox, creds, capsys):
    q = setup_queue(db, sandbox, ["alpha", "beta"])
    for v in q.values():
        approve(v)
    f = FakeTwitch(); u = make_user(f); u.login(say=lambda m: None)

    def pause_during_spacing(s):
        (config.state_dir() / "PAUSE").write_text("")
    res = whisper.send_whispers(db, u, TODAY, sleep=pause_during_spacing)
    assert res["sent"] == 1 and res["stopped"] == "PAUSE file appeared"
    assert cli.main(["--today", TODAY.isoformat(), "send-whispers"]) == 0
    assert "PAUSE" in capsys.readouterr().out
    assert len([c for c in f.calls if "/helix/whispers" in c[1]]) == 1
