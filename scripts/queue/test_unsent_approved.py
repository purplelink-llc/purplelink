"""Tests for unsent_approved.py on a throwaway queue; never reads the real queue."""
import importlib.util
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location("unsent_approved", Path(__file__).with_name("unsent_approved.py"))
NOW = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def ua():
    m = importlib.util.module_from_spec(SPEC)
    SPEC.loader.exec_module(m)
    return m


def item(q, qid, job, target, executor="claude-code", needs_ben="false", status="approved", name=None):
    d = q / "approved"
    d.mkdir(parents=True, exist_ok=True)
    (d / (name or f"2026-12-15-email-{qid}.md")).write_text(
        f'---\nid: {qid}\njob: {job}\nkind: email\ntarget: "{target}"\nexecutor: {executor}\n'
        f"needs_ben: {needs_ben}\nstatus: {status}\n---\n\n## Ask\nx\n")


def log(q, *rows):
    (q / "log.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))


def make(tmp_path):
    q = tmp_path / "queue"
    q.mkdir()
    sl = tmp_path / "send-log.csv"
    sl.write_text("ts,to,subject\n2026-12-10,already.sent@example.com,hi\n")
    return q, sl


def test_unsent_means_no_done_entry_and_no_send_log_row(tmp_path, ua):
    q, sl = make(tmp_path)
    item(q, "q-1", "dana-local-business-site", "Athens: info@athens.example")
    item(q, "q-2", "dana-local-business-site", "Rhodes: bakery@rhodes.example")
    item(q, "q-3", "dana-local-business-site", "Sent by hand: already.sent@example.com")
    log(q, {"ts": "2026-12-16T07:31:42-05:00", "id": "q-1", "action": "approved"},
        {"ts": "2026-12-19T09:00:00-05:00", "id": "q-2", "action": "done"})
    rows = ua.find_unsent(q, sl, now=NOW)
    assert [r["id"] for r in rows] == ["q-1"]                        # q-2 is done, q-3 is in the send log
    assert rows[0]["approved_hours_ago"] > 24 * 2


def test_groups_follow_the_owner_of_the_item(tmp_path, ua):
    q, sl = make(tmp_path)
    item(q, "q-20261213-008", "juno-rubblefront-outreach", "Creator: a@yt.example", executor="ben", needs_ben="true")
    item(q, "q-20261209-lib1", "outreach-session-2026-12-09", "Library: b@uni.example", needs_ben="true")
    item(q, "q-20261216-009", "company-outreach-email-weekly", "Harvard: c@harvard.example", needs_ben="true")
    item(q, "q-20261215-029", "newsletter-monthly", "purplelink-newsletter 2027-01", needs_ben="true")
    item(q, "q-20261211-rf2", "outreach-session-2026-12-11", "Turn Based Lovers: d@tbl.example", needs_ben="true")
    got = {r["id"]: r["group"] for r in ua.find_unsent(q, sl, now=NOW)}
    assert got == {"q-20261213-008": "rubblefront", "q-20261209-lib1": "library-press", "q-20261216-009": "library-press",
                   "q-20261215-029": "newsletter", "q-20261211-rf2": "rubblefront"}


def test_skip_list_and_stale_pending_copies_are_left_out(tmp_path, ua):
    q, sl = make(tmp_path)
    item(q, "q-rf08b", "juno-rubblefront-outreach", "IndieForGames: p@ifg.example", executor="ben", needs_ben="true")
    item(q, "q-12", "company-outreach-email-weekly", "TidBITS: e@tidbits.example", needs_ben="true")
    item(q, "q-12", "company-outreach-email-weekly", "TidBITS: e@tidbits.example", needs_ben="true",
         status="pending", name="2026-12-16-email-tidbits-dup.md")
    (q / "unsent-skip.txt").write_text("# Ben dropped it\nq-rf08b\n")
    rows = ua.find_unsent(q, sl, skip=ua.skips(q, []), now=NOW)
    assert [r["id"] for r in rows] == ["q-12"]                       # one copy only, the approved one


def test_older_than_filter(tmp_path, ua):
    q, sl = make(tmp_path)
    item(q, "q-new", "dana-local-business-site", "N: n@x.example")
    item(q, "q-old", "dana-local-business-site", "O: o@x.example")
    recent = (NOW - timedelta(hours=2)).isoformat()
    long_ago = (NOW - timedelta(hours=60)).isoformat()
    log(q, {"ts": recent, "id": "q-new", "action": "approved"}, {"ts": long_ago, "id": "q-old", "action": "approved"})
    rows = ua.find_unsent(q, sl, older_than_hours=24, now=NOW)
    assert [r["id"] for r in rows] == ["q-old"]


def test_briefs_are_written_per_group_and_the_queue_is_untouched(tmp_path, ua, monkeypatch, capsys):
    q, sl = make(tmp_path)
    item(q, "q-1", "juno-rubblefront-outreach", "C: a@yt.example", executor="ben", needs_ben="true")
    item(q, "q-2", "company-outreach-email-weekly", "H: c@harvard.example", needs_ben="true")
    before = sorted(str(p) for p in q.rglob("*"))
    monkeypatch.setattr(ua, "QUEUE", q)
    monkeypatch.setattr(ua, "SEND_LOG", sl)
    out = tmp_path / "briefs"
    rc = ua.main(["--briefs", "--out", str(out)])
    assert rc == 1                                                    # something is unsent
    assert sorted(p.name for p in out.iterdir()) == ["library-press.md", "rubblefront.md"]
    text = (out / "rubblefront.md").read_text()
    assert "q-1" in text and "Georgia State" in text and "Mail Sent" in text and "q-2" not in text
    assert sorted(str(p) for p in q.rglob("*") if "briefs" not in str(p)) == [b for b in before if "briefs" not in b]


def test_nothing_unsent_exits_zero(tmp_path, ua, monkeypatch):
    q, sl = make(tmp_path)
    monkeypatch.setattr(ua, "QUEUE", q)
    monkeypatch.setattr(ua, "SEND_LOG", sl)
    assert ua.main([]) == 0


def test_needs_ben_lines_keep_edited_items_and_mark_what_must_not_be_sent(tmp_path, ua):
    q, sl = make(tmp_path)
    item(q, "q-1", "job", "A: a@a.example", needs_ben="true")
    item(q, "q-2", "job", "B: b@b.example", needs_ben="true", status="edited")
    item(q, "q-3", "linkdesk", "C: c@c.example", needs_ben="true")
    item(q, "q-4", "linkdesk-dry-run", "DRY RUN link desk", needs_ben="true")
    item(q, "q-5", "job", "E: e@e.example")                                   # needs_ben false: dispatch's own
    item(q, "q-6", "job", "F: f@f.example", needs_ben="true", status="pending")   # stale copy, never approved
    held = q / "approved" / "2026-12-15-email-q-3.md"
    held.write_text(held.read_text() + "HOLD, do not send before 2027-01-12.\n")
    old = q / "approved" / "2026-12-15-email-q-1.md"
    old.write_text(old.read_text().replace("needs_ben: true", "needs_ben: true\nexpires: 2026-12-14"))
    lines = ua.needs_ben_lines(ua.find_unsent(q, sl, now=NOW), "2026-12-19")
    assert lines[0] == "Approved, needs you, not sent: 4"
    by = {line.split()[1]: line for line in lines[1:]}
    assert sorted(by) == ["q-1", "q-2", "q-3", "q-4"]
    assert by["q-1"].endswith("EXPIRED 2026-12-14, check before sending")
    assert by["q-2"].endswith(".md")                                           # nothing to warn about
    assert "ON HOLD" in by["q-3"] and "DRY RUN, never send" in by["q-4"]
    assert ua.needs_ben_lines([], "2026-12-19") == []
