"""Tests for unrouted_approved.py on a throwaway queue; never reads the real queue."""
import importlib.util
import json
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("unrouted_approved", Path(__file__).with_name("unrouted_approved.py"))
ur = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ur)
TODAY = "2027-01-02"


def item(q, qid, kind="pr", folder="approved", note="", **fm):
    d = q / folder
    d.mkdir(parents=True, exist_ok=True)
    head = {"id": qid, "kind": kind, "status": "approved", **fm}
    body = "---\n" + "".join(f"{k}: {v}\n" for k, v in head.items()) + "---\n\n## Ask\nx\n"
    if note:
        body += f"\n## Decision note\n{note}\n"
    (d / f"{qid}.md").write_text(body)


def got(q):
    return {r["id"]: r["action"] for r in ur.find(q, today=TODAY)}


def test_a_pr_approved_from_the_office_page_is_listed(tmp_path):
    item(tmp_path, "q-104", job="website-wren", needs_ben="")
    assert got(tmp_path) == {"q-104": "ROUTE"}


def test_routed_done_expired_and_dispatch_approved_items_are_left_out(tmp_path):
    item(tmp_path, "q-routed")
    item(tmp_path, "q-done")
    item(tmp_path, "q-old", expires="2027-01-01")
    item(tmp_path, "q-disp", note="standing approval (queue-auto-approve-dispatch)")
    item(tmp_path, "q-today", expires=TODAY)
    (tmp_path / "dispatch-routed.txt").write_text("q-routed\n")
    (tmp_path / "log.jsonl").write_text(json.dumps({"id": "q-done", "action": "done"}) + "\n")
    assert got(tmp_path) == {"q-today": "ROUTE"}


def test_actions_by_kind_and_needs_ben(tmp_path):
    item(tmp_path, "q-mail", "email", job="linkdesk", needs_ben="false")
    item(tmp_path, "q-hold", "email", job="linkdesk", needs_ben="true")
    item(tmp_path, "q-sub", "submission", needs_ben="true")
    item(tmp_path, "q-money", "spend")
    assert got(tmp_path) == {"q-mail": "SEND", "q-sub": "BEN", "q-money": "BEN"}


def test_jobs_that_carry_out_their_own_items_are_not_routed(tmp_path):
    item(tmp_path, "q-yt", "post", job="comments-replies-daily")
    item(tmp_path, "q-news", "email", job="newsletter-monthly")
    assert got(tmp_path) == {}


def test_a_replaced_item_is_superseded_even_when_the_replacement_is_done(tmp_path):
    item(tmp_path, "q-old1")
    item(tmp_path, "q-new1", replaces="q-old1")
    item(tmp_path, "q-old2")
    item(tmp_path, "q-new2", folder="done", status="done", replaces="q-old2")
    assert got(tmp_path) == {"q-old1": "SUPERSEDED", "q-new1": "ROUTE", "q-old2": "SUPERSEDED"}


def test_an_empty_value_does_not_swallow_the_next_line(tmp_path):
    item(tmp_path, "q-1", needs_ben="", job="website-wren")
    assert ur.find(tmp_path, today=TODAY)[0]["job"] == "website-wren"


def test_a_replacement_still_pending_supersedes_the_original(tmp_path):
    item(tmp_path, "q-old")
    item(tmp_path, "q-new", folder="pending", status="pending", replaces="q-old")
    assert got(tmp_path) == {"q-old": "SUPERSEDED"}


def test_a_stale_pending_copy_does_not_hide_the_approved_item(tmp_path):
    item(tmp_path, "q-1")
    stale = (tmp_path / "approved" / "q-1.md").read_text().replace("status: approved", "status: pending")
    (tmp_path / "approved" / "a-first-copy.md").write_text(stale)
    assert got(tmp_path) == {"q-1": "ROUTE"}
