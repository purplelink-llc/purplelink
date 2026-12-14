import datetime as dt
import json
import re
import sqlite3
from pathlib import Path

import pytest

from rf_outreach import cli, config, draft, enrich, filters, guard, parse, pipeline, store

TODAY = dt.date(2026, 12, 14)


@pytest.fixture
def db():
    d = store.connect()
    pipeline.ingest(d)
    return d


def creator(db, handle):
    return db.execute("SELECT * FROM creator WHERE lower(handle)=?", (handle.lower(),)).fetchone()


# ------------------------------------------------------------------ parse
def test_state_is_the_sandbox(sandbox):
    assert str(config.state_dir()).startswith(str(sandbox))
    assert not str(config.guard_path()).startswith("/Users/benampel")


def test_parse_rows_and_contacts(db):
    a = creator(db, "AlphaTactics")
    assert a["size"] == 14800 and a["contact_route"] == "alpha@example-test.org" and a["language"] == "english"
    assert creator(db, "BetaPlays")["contact_route"] == "beta@example-test.org"   # [at] form
    assert creator(db, "EtaNoContact")["contact_kind"] == "none"
    sigs = db.execute("SELECT title, kind FROM signal WHERE creator_id=?", (a["id"],)).fetchall()
    assert ("XCOM Night | Part 2", "video") in [(s["title"], s["kind"]) for s in sigs]   # pipe inside the cell survives


def test_unquoted_titles_are_topics(db):
    b = creator(db, "BetaPlays")
    kinds = {s["title"]: s["kind"] for s in db.execute("SELECT title, kind FROM signal WHERE creator_id=?", (b["id"],))}
    assert kinds["Dog Soldiers"] == "topic"


def test_relative_dates():
    items = parse.parse_items("Foo preview, ~2 weeks ago https://www.youtube.com/watch?v=ABCDEFGHIJK", dt.date(2026, 10, 11))
    assert items[0]["date"] == "2026-09-27"


def test_do_not_pitch_and_prose_suppressions(db):
    assert store.suppressed(db, {"name": "NoAiChannel", "handle": "x", "url": "", "contact_kind": "none", "contact_route": ""})
    kinds = {r["value"] for r in db.execute("SELECT value FROM suppression")}
    assert {"pressnoai", "a.i. police", "r/testsub"} <= kinds


# ------------------------------------------------------------------ filters
def reasons(db, handle, assume=True):
    c = creator(db, handle)
    return {code for code, _ in filters.static_reasons(db, c, TODAY, assume, store)}


def test_good_row_passes_with_override_only(db):
    assert reasons(db, "AlphaTactics") == set()
    assert "inactive_or_unverified" in reasons(db, "AlphaTactics", assume=False)   # fails closed without live data


def test_each_hard_filter(db):
    assert "ai_policy" in reasons(db, "GammaHostile")
    assert "language" in reasons(db, "DeltaDeutsch")
    assert "size_band" in reasons(db, "EpsilonHuge")
    assert "inactive_or_unverified" in reasons(db, "ZetaOld")
    assert "no_contact_route" in reasons(db, "EtaNoContact")
    assert "twitch_needs_credentials" in reasons(db, "ThetaTwitch")
    assert "long_shot_or_lead" in reasons(db, "LongShotOne")
    assert "mobile_list" in reasons(db, "MobileMike")


def test_neutral_ai_notes_do_not_match():
    for note in ("No policy found in About text read; not checked further.", "Not checked.", "None found",
                 "No AI policy on the contact page read"):
        assert not filters.ai_reason({"ai_note": note, "about_text": ""})
    assert filters.ai_reason({"ai_note": "", "about_text": "I will not cover games that use generative AI"})
    assert not filters.ai_reason({"ai_note": "", "about_text": "Weekly tactics videos and XCOM runs"})


def test_no_contact_text(db):
    db.execute("UPDATE creator SET about_text='Assistant Professor of games research' WHERE handle='AlphaTactics'")
    assert "no_contact_text" in reasons(db, "AlphaTactics")


def test_owner_no_contact_list(db, sandbox):
    (config.state_dir() / "no_contact.txt").write_text("# people Ben knows\nalpha@example-test.org\n@example-test.org\n")
    pipeline.ingest(db)
    assert "suppressed" in reasons(db, "AlphaTactics")
    assert "suppressed" in reasons(db, "BetaPlays")   # same domain


# ------------------------------------------------------------------ draft
def facts():
    return [('Your video "A" went up on Oct 1, 2026.', "u1"), ("Before that you posted about B on Sep 30, 2026.", "u2")]


def test_template_passes_own_checks_and_guard():
    subject, body = draft.first_touch("Chan", facts(), draft.utm_content("Chan"), config.settings())
    assert draft.own_checks(body) == []
    assert draft.guard_check(subject, body) == []
    assert len(body.split()) < 150
    assert body.index(config.DEMO_URL) < body.index("store.steampowered.com")
    assert "utm_content=rf-cr-chan" in body and "utm_source=creator-email" in body and "utm_campaign=" in body
    assert "—" not in body and "!" not in body and "watched" not in body
    assert "January 12" not in body   # date stays out until ea_date_public is set


def test_ea_date_only_when_public():
    _, body = draft.first_touch("Chan", facts(), "rf-cr-chan", {"sender_name": "Ben Ampel", "ea_date_public": True})
    assert "January 12, 2027" in body


def test_stray_links_fail_both_layers():
    subject, body = draft.first_touch("Chan", facts(), "rf-cr-chan", config.settings())
    bad = body.replace("No reply needed.", "More at https://example-test.org/x")
    assert any("link not allowed" in p for p in draft.own_checks(bad))
    assert draft.guard_check(subject, bad)   # the guard still sees the unmasked link
    two = body + "\n" + draft.steam_link("rf-cr-other")
    assert draft.own_checks(two)


def test_banned_and_missing_parts():
    _, body = draft.first_touch("Chan", facts(), "rf-cr-chan", config.settings())
    assert draft.own_checks(body.replace("I make alone", "I make alone, a game-changer"))
    assert draft.own_checks(body.replace('reply "no"', "tell me"))
    assert draft.own_checks(body.replace(config.POSTAL, "somewhere"))
    assert draft.own_checks(body.replace("No reply needed.", "I watched your video."))
    assert draft.own_checks(body.replace("No reply needed.", "Great — really."))


def test_facts_two_required_and_gap():
    sig = [{"kind": "video", "title": "Only", "date": "2026-10-01", "url": "u"}]
    assert draft.pick_facts(sig) == []
    old = sig + [{"kind": "video", "title": "XCOM Old", "date": "2026-01-01", "url": "u2"}]
    f = draft.pick_facts(old)
    assert len(f) == 2 and "Old" not in f[1][0] and "XCOM" in f[1][0]   # too far apart: falls back to games in titles
    assert draft.pick_facts(sig + [{"kind": "video", "title": "Plain", "date": "2026-01-01", "url": "u3"}]) == []
    near = sig + [{"kind": "video", "title": "Near", "date": "2026-09-20", "url": "u4"}]
    assert "Near" in draft.pick_facts(near)[1][0]


# ------------------------------------------------------------------ pipeline
def test_dry_run_writes_drafts_and_nothing_else(sandbox, db):
    r = pipeline.run(db, TODAY, queue=False, assume_list_activity=True)
    names = [d["creator"]["handle"] for d in r["_drafts"]]
    assert names == ["AlphaTactics", "BetaPlays"]
    files = sorted(p.name for p in (config.state_dir() / "drafts").glob("*.md"))
    assert len(files) == 2 and r["queue_lint_problems"] == []
    assert not (sandbox / "queue").exists()                      # nothing reached the approval queue
    assert db.execute("SELECT COUNT(*) FROM message").fetchone()[0] == 0
    assert store.counts_for_caps(db, TODAY) == (0, 0)             # dry-run drafts never count toward caps
    first = (config.state_dir() / "drafts" / files[0]).read_text()
    assert "NOT re-verified" in first and "DRY RUN" in first


def test_rerun_replaces_only_its_own_files(sandbox, db):
    pipeline.run(db, TODAY, queue=False, assume_list_activity=True)
    mine = config.state_dir() / "drafts" / "notes-by-hand.txt"
    mine.write_text("keep")
    pipeline.run(db, TODAY + dt.timedelta(days=1), queue=False, assume_list_activity=True)
    assert len(list((config.state_dir() / "drafts").glob("*.md"))) == 2
    assert mine.read_text() == "keep"


def test_without_override_nothing_is_drafted(db):
    r = pipeline.run(db, TODAY, queue=False, assume_list_activity=False)
    assert r["drafts"] == 0 and r["first_reason"]["inactive_or_unverified"] >= 2


def test_override_refused_with_queue(db):
    with pytest.raises(SystemExit):
        pipeline.run(db, TODAY, queue=True, assume_list_activity=True)


def test_queue_mode_adds_pending_items_and_respects_caps(sandbox, db):
    # live-verified rows only (no override): mark two creators as API-verified
    for h in ("AlphaTactics", "BetaPlays"):
        db.execute("UPDATE creator SET last_active='2026-12-10', last_active_src='api', verified_at=? WHERE handle=?", (TODAY.isoformat(), h))
    db.commit()
    r = pipeline.run(db, TODAY, queue=True, assume_list_activity=False, limit=1)
    assert len(r["queued"]) == 1 and r["queued"][0][1].startswith("q-")
    assert store.counts_for_caps(db, TODAY) == (1, 1)
    items = list((sandbox / "queue" / "pending").glob("*.md"))
    assert len(items) == 1 and "rf-cr-" in items[0].read_text()
    r2 = pipeline.run(db, TODAY, queue=True, assume_list_activity=False)
    assert [h for h, _ in r2["queued"]] == ["BetaPlays"]          # Alpha already queued, not repeated
    # the day cap
    monkey = config.DAY_CAP
    assert r2["caps"]["room"] == monkey - 1


def test_followup_after_seven_days_once_and_never_after_reply(sandbox, db):
    for h in ("AlphaTactics", "BetaPlays"):
        db.execute("UPDATE creator SET last_active='2026-12-10', last_active_src='api', verified_at=? WHERE handle=?", (TODAY.isoformat(), h))
    db.commit()
    pipeline.run(db, TODAY, queue=True, assume_list_activity=False)
    ids = [r[0] for r in db.execute("SELECT id FROM message ORDER BY id")]
    for i in ids:
        pipeline.mark_sent(db, i, TODAY)
    assert pipeline.due_followups(db, TODAY + dt.timedelta(days=6)) == []
    later = TODAY + dt.timedelta(days=7)
    assert len(pipeline.due_followups(db, later)) == 2
    assert pipeline.draft_followups(db, later, config.settings()) == []   # no followup_note: nothing new to say, send nothing
    pipeline.mark_reply(db, "@BetaPlays", "no", later)
    assert len(pipeline.due_followups(db, later)) == 1
    st = {"sender_name": "Ben Ampel", "followup_note": "The demo now has a new daily battle."}
    files = pipeline.draft_followups(db, later, st)
    assert len(files) == 1 and "betaplays" not in files[0]
    db.execute("INSERT INTO message(creator_id, kind, status, utm_content) SELECT creator_id, 'followup', 'queued', 'x-fu' FROM message WHERE id=?", (ids[0],))
    assert pipeline.due_followups(db, later) == []                         # one follow-up only


def test_reply_stops_all_contact(db):
    pipeline.mark_reply(db, "AlphaTactics", "reply", TODAY)
    pipeline.ingest(db)
    assert "suppressed" in reasons(db, "AlphaTactics")


# ------------------------------------------------------------------ guard, pause, enrich
def test_guard_rows_blocks_known_person(db):
    r = pipeline.evaluate(db, TODAY, True)
    assert "BlockedPerson" not in [c["handle"] for c in r["passing"]]
    assert r["dropped"][creator(db, "BlockedPerson")["id"]][0][0] == "guard"


def test_missing_guard_fails_closed(db, monkeypatch, tmp_path):
    monkeypatch.setenv("RF_GUARD_PATH", str(tmp_path / "nope.py"))
    with pytest.raises(guard.GuardError):
        pipeline.run(db, TODAY, queue=False, assume_list_activity=True)
    assert cli.main(["run", "--dry-run", "--assume-list-activity"]) == 2


def test_pause_file_stops_the_job(sandbox, capsys):
    config.ensure_state()
    (config.state_dir() / "PAUSE").write_text("")
    assert cli.main(["run", "--dry-run", "--assume-list-activity"]) == 0
    assert "PAUSE" in capsys.readouterr().out
    assert not list((config.state_dir() / "drafts").glob("*.md"))


def test_cli_dry_run_end_to_end(sandbox, capsys):
    assert cli.main(["run", "--dry-run", "--assume-list-activity"]) == 0
    out = capsys.readouterr().out
    assert "2 draft(s)" in out
    rep = json.loads(next((config.state_dir() / "reports").glob("run-*.json")).read_text())
    assert rep["mode"] == "dry-run"


def test_youtube_enrich_uses_no_search_and_marks_verified(db):
    calls = []

    def fake(url, headers=None):
        calls.append(url)
        if "/channels?" in url:
            return {"items": [{"snippet": {"description": "tactics videos"}, "statistics": {"subscriberCount": "15000"},
                               "contentDetails": {"relatedPlaylists": {"uploads": "UUx"}}}]}
        return {"items": [{"snippet": {"title": "New one", "publishedAt": "2026-12-10T10:00:00Z", "resourceId": {"videoId": "ZZZZZZZZZZZ"}}}]}

    yt = enrich.YouTube("test-key", get=fake)
    assert enrich.enrich_youtube(db, creator(db, "AlphaTactics"), yt, TODAY) == "ok"
    assert not any("/search" in u for u in calls)
    c = creator(db, "AlphaTactics")
    assert c["last_active_src"] == "api" and c["last_active"] == "2026-12-10" and c["size"] == 15000
    assert "inactive_or_unverified" not in reasons(db, "AlphaTactics", assume=False)


def test_credentials_report_missing(sandbox):
    assert enrich.credentials() == {"youtube": False, "twitch": False}


def test_no_real_addresses_or_handles_in_repo_files():
    here = Path(__file__).resolve().parents[1]
    text = "".join(p.read_text() for p in here.rglob("*") if p.is_file() and p.suffix in (".py", ".plist"))
    assert not re.search(r"[\w.]+@(?:gmail|hotmail|yahoo|outlook)\.com", text)
