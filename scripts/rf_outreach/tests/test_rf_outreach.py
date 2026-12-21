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


def verify(db, *handles):
    """Stand in for an API refresh: mark verified and add two current API signals per creator."""
    for h in handles:
        c = creator(db, h)
        db.execute("UPDATE creator SET last_active='2026-12-10', last_active_src='api', verified_at=? WHERE id=?", (TODAY.isoformat(), c["id"]))
        for i, d in enumerate(("2026-12-10", "2026-12-03")):
            db.execute("INSERT INTO signal(creator_id, kind, title, date, url, source) VALUES(?,?,?,?,?,?)",
                       (c["id"], "video", f"Tactics video {i} of {h}", d, f"https://www.youtube.com/watch?v=ZZZZZZZZZZ{i}", "youtube-api"))
    db.commit()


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
    bad = body.replace("No need to reply if it's not your thing.", "More at https://example-test.org/x")
    assert any("link not allowed" in p for p in draft.own_checks(bad))
    assert draft.guard_check(subject, bad)   # the guard still sees the unmasked link
    two = body + "\n" + draft.steam_link("rf-cr-other")
    assert draft.own_checks(two)


def test_banned_and_missing_parts():
    _, body = draft.first_touch("Chan", facts(), "rf-cr-chan", config.settings())
    assert draft.own_checks(body.replace("mostly on my own", "mostly on my own, a game-changer"))
    assert draft.own_checks(body.replace('reply "no"', "tell me"))
    assert draft.own_checks(body.replace(config.POSTAL, "somewhere"))
    assert draft.own_checks(body.replace("No need to reply if it's not your thing.", "I watched your video."))
    assert draft.own_checks(body.replace("No need to reply if it's not your thing.", "Great — really."))


def test_pitch_names_only_a_real_tactics_game():
    sig = [{"kind": "video", "title": "MENACE: Campaign Explained", "date": "2026-12-03", "url": "u1"},
           {"kind": "video", "title": "Defilade tips", "date": "2026-12-10", "url": "u2"}]
    assert draft.pick_game(sig) == "MENACE"   # the RTS is newer but is not named
    assert draft.pick_game([{"kind": "video", "title": "Endless Legend 2 guide", "date": "2026-12-01", "url": "u"}]) is None
    assert draft.pick_game([{"kind": "video", "title": "MENACE run", "date": "", "url": "u"}]) is None   # undated
    comparison = [{"kind": "video", "title": "Could this be the Next XCOM or Jagged Alliance? | End State", "date": "2026-11-30", "url": "u"}]
    assert draft.pick_game(comparison) is None   # XCOM is a comparison, the video is about End State
    assert draft.pick_game([{"kind": "video", "title": "Dancer is Here | Fire Emblem Fortune's Weave HARD MODE", "date": "2026-12-14", "url": "u"}]) == "Fire Emblem"
    assert draft.pick_game([{"kind": "video", "title": "Deathball! | Menace | 200% Enemy Supply | Ep 2", "date": "2026-12-01", "url": "u"}]) == "MENACE"
    _, body = draft.first_touch("Chan", facts(), "rf-cr-chan", config.settings(), game="MENACE")
    assert "You've had MENACE on the channel lately" in body
    _, body = draft.first_touch("Chan", facts(), "rf-cr-chan", config.settings())
    assert "You cover a lot of strategy games" in body
    assert 'went up on' not in body and "Before that" not in body   # no listed video titles in the email


def test_facts_two_required_and_gap():
    sig = [{"kind": "video", "title": "Only", "date": "2026-10-01", "url": "u"}]
    assert draft.pick_facts(sig) == []
    old = sig + [{"kind": "video", "title": "XCOM Old", "date": "2026-01-01", "url": "u2"}]
    assert draft.pick_facts(old) == []   # too far apart, and no "also covered" fallback any more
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
    verify(db, "AlphaTactics", "BetaPlays")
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
    verify(db, "AlphaTactics", "BetaPlays")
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


# ------------------------------------------------------------------ review fixes
def test_facts_need_exact_date_and_url():
    no_url = [{"kind": "video", "title": "Alpha one", "date": "2026-10-01", "url": ""}, {"kind": "video", "title": "Beta two", "date": "2026-09-30", "url": "u"}]
    assert draft.pick_facts(no_url) == []
    no_date = [{"kind": "video", "title": "Alpha one", "date": "", "url": "u1"}, {"kind": "video", "title": "Beta two", "date": "2026-09-30", "url": "u"}]
    assert draft.pick_facts(no_date) == []
    ok = [{"kind": "video", "title": "Alpha one", "date": "2026-10-01", "url": "u1"}, {"kind": "topic", "title": "Beta two", "date": "2026-09-30", "url": "u2"}]
    f = draft.pick_facts(ok)
    assert [x[1] for x in f] == ["u1", "u2"] and "Oct 1, 2026" in f[0][0]


def test_approximate_dates_are_stored_without_a_date(db):
    items = parse.parse_items("Foo preview, ~2 weeks ago https://www.youtube.com/watch?v=ABCDEFGHIJK", dt.date(2026, 10, 11))
    assert items[0]["approx"] and items[0]["date"] == "2026-09-27"
    row = {"source": "x.md", "list_kind": "wave1", "name": "Rel", "platform": "youtube", "handle": "Rel", "url": "u", "size": 5000,
           "size_kind": "subscribers", "language": "english", "last_active": "2026-09-27", "list_as_of": "2026-10-11",
           "contact_kind": "email", "contact_route": "r@example-test.org", "list_fit": 3, "ai_note": "", "notes": "",
           "raw_coverage": "", "items": items, "games": [], "raw_row": ""}
    cid = store.upsert_creator(db, row)
    assert db.execute("SELECT date FROM signal WHERE creator_id=?", (cid,)).fetchone()["date"] == ""


def test_greeting_names():
    assert draft.greeting_name("Taktikfuchs (Tactical Gaming)") == "Taktikfuchs"
    assert draft.greeting_name("The Singleplayer Squad") == "Singleplayer Squad"


def test_empty_run_keeps_previous_drafts(sandbox, db):
    pipeline.run(db, TODAY, queue=False, assume_list_activity=True)
    before = sorted(p.name for p in (config.state_dir() / "drafts").glob("*.md"))
    r = pipeline.run(db, TODAY, queue=False, assume_list_activity=False)   # fails closed: zero drafts
    assert r["drafts"] == 0 and "kept" in r["note"]
    assert sorted(p.name for p in (config.state_dir() / "drafts").glob("*.md")) == before


def test_empty_uploads_fail_closed(db):
    def fake(url, headers=None):
        if "/channels?" in url:
            return {"items": [{"snippet": {"description": ""}, "statistics": {}, "contentDetails": {"relatedPlaylists": {"uploads": "UUx"}}}]}
        return {"items": []}
    enrich.enrich_youtube(db, creator(db, "AlphaTactics"), enrich.YouTube("k", get=fake), TODAY)
    c = creator(db, "AlphaTactics")
    assert c["last_active"] is None and c["last_active_src"] == "api"
    assert "inactive_or_unverified" in reasons(db, "AlphaTactics")


def test_oauth_adapter_and_api_only_facts(db):
    class Call:
        def __init__(self, r): self.r = r
        def execute(self): return self.r

    class Svc:
        def channels(self): return self
        def playlistItems(self): return self
        def list(self, **kw):
            if "forHandle" in kw:
                assert kw["forHandle"] == "@AlphaTactics"
                return Call({"items": [{"snippet": {"description": "tactics"}, "statistics": {"subscriberCount": "15000"},
                                        "contentDetails": {"relatedPlaylists": {"uploads": "UUx"}}}]})
            return Call({"items": [{"snippet": {"title": "Fresh A tactics", "publishedAt": "2026-12-10T00:00:00Z", "resourceId": {"videoId": "AAAAAAAAAAA"}}},
                                   {"snippet": {"title": "Fresh B tactics", "publishedAt": "2026-12-03T00:00:00Z", "resourceId": {"videoId": "BBBBBBBBBBB"}}}]})

    assert enrich.enrich_youtube(db, creator(db, "AlphaTactics"), enrich.YouTubeOAuth(Svc()), TODAY) == "ok"
    r = pipeline.run(db, TODAY, queue=False, assume_list_activity=False)
    assert [d["creator"]["handle"] for d in r["_drafts"]] == ["AlphaTactics"]
    text = (config.state_dir() / "drafts" / r["files"][0]).read_text()
    assert "Fresh A tactics" in text and "Gridfall" not in text and "verified 2026-12-14" in text


def test_oauth_loader_returns_none_without_a_token(sandbox):
    assert enrich.oauth_service() is None   # temp HOME has no token file


def test_titles_quoted_exactly_or_not_at_all():
    assert not draft.exact_ok('Big news!') and not draft.exact_ok("Run #3") and not draft.exact_ok("A \u2014 B") and not draft.exact_ok("x" * 101)
    sig = [{"kind": "video", "title": "Run #3", "date": "2026-10-02", "url": "u1"},
           {"kind": "video", "title": "Plain one", "date": "2026-10-01", "url": "u2"},
           {"kind": "video", "title": "Plain two", "date": "2026-09-30", "url": "u3"}]
    f = draft.pick_facts(sig)
    assert "Run #3" not in f[0][0] and "Plain one" in f[0][0]


def test_off_genre_channels_are_dropped(db):
    verify(db, "AlphaTactics", "BetaPlays")
    db.execute("UPDATE signal SET title='Cooking dungeon game' WHERE source='youtube-api' AND creator_id=?", (creator(db, "BetaPlays")["id"],))
    r = pipeline.run(db, TODAY, queue=False, assume_list_activity=False)
    assert [d["creator"]["handle"] for d in r["_drafts"]] == ["AlphaTactics"]
    assert r["first_reason"]["off_genre"] == 1


def test_agency_routes_are_not_creator_routes():
    assert parse.contact_from('About prints only a "Chinese Business" address, x@example-test.org; nothing for general game submissions')[0] == "none"
    assert parse.contact_from("For business enquiries contact me here: x@some.agency")[0] == "none"
    assert parse.contact_from("Their contact page is about advertising: x@example-test.org")[0] == "none"
    assert parse.contact_from('Description: "Business: x@example-test.org"') == ("email", "x@example-test.org")


def test_one_twitch_stream_is_enough_only_with_min_facts_1():
    one = [{"kind": "video", "title": "Night run | Battle Brothers", "date": "2026-12-10", "url": "u1"}]
    assert draft.pick_facts(one) == []                    # YouTube and list rows still need two
    f = draft.pick_facts(one, min_facts=1)
    assert len(f) == 1 and f[0][1] == "u1"
    assert draft.pick_game(one) == "Battle Brothers"


def test_twitch_follower_floor_is_lower_than_youtube():
    assert config.TWITCH_MIN_FOLLOWERS < config.MIN_SIZE


def test_shouted_twitch_title_still_counts_as_evidence():
    one = [{"kind": "video", "title": "Unleash THE HOUNDS OF WAR!!! | Warhounds", "date": "2026-11-25", "url": "u"}]
    assert len(draft.pick_facts(one, min_facts=1)) == 1
    assert draft.pick_facts(one + [{"kind": "video", "title": "Other!!", "date": "2026-11-20", "url": "u2"}]) == []


def test_shouted_handle_is_written_as_a_name():
    assert draft.greeting_name("LORDJESSIAH1") == "Lordjessiah"
    assert draft.greeting_name("TitaniumLegman") == "TitaniumLegman"
    assert draft.greeting_name("XCOM") == "XCOM"
