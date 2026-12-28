"""A paid job that fails: never shown as finished, one working replacement, one email, however often it is retried.
Also the 48-hour deletion of results, which must not touch a job that is still running."""

import re
import time
from urllib.parse import parse_qs, urlparse

import pytest

from latextools import delivery
from latextools import papercheck as pc
from test_app_paper_review_endpoints import PDF_BYTES, _register, _register_volume_pack, client  # noqa: F401

HOUR = 3600
REAL: dict = {}


@pytest.fixture(autouse=True)
def _real_pipelines():
    """The `client` fixture swaps the pipelines for fakes, so keep the real ones."""
    import app
    REAL.setdefault("paper", app.paper_review_pipeline)
    REAL.setdefault("adjacent", app.adjacent_tool_pipeline)


@pytest.fixture
def mails(monkeypatch):
    """Every email the app tries to send. `mails.answer` is what the sender returns."""
    class Mails(list):
        answer = {"status": "ok"}

    box = Mails()

    async def _send(_client, **kw):
        box.append(kw)
        return box.answer
    monkeypatch.setattr(delivery, "send_email", _send)
    return box


def _failures(mails):
    return [m for m in mails if "did not finish" in m["subject"]]


def _crash(monkeypatch):
    async def _boom(*_a, **_k):
        raise RuntimeError("model down")
    monkeypatch.setattr(pc, "run_review_pipeline", _boom)


def _run_paper(token, email="buyer@example.com"):
    REAL["paper"].local(token, PDF_BYTES, "general", tier="standard", deliver_email=email)


def _link(mail):
    return re.search(r'href="(https://purplelink\.llc/tools/[^"]+)"', mail["html"]).group(1).replace("&amp;", "&")


def _seed(app, product_key, sid):
    token = _register(app, product_key=product_key, session_id=sid)
    app.paper_token_index_dict[token] = sid
    app.paper_tokens_dict[sid] = {**app.paper_tokens_dict[sid], "consumed_tokens": [token], "redeemed": True}
    return token


def _submit(http, category, token):
    from latextools import journals
    pdf = {"file": ("p.pdf", PDF_BYTES, "application/pdf")}
    txt = {"file": ("d.txt", ("A plain sentence about the study. " * 60).encode(), "text/plain")}
    path, data, files = {
        "paper-review": ("/paper-review/submit", {}, pdf),
        "cover-letter": ("/cover-letter/submit", {"abstract": "This paper investigates how information systems research can improve "
                                                               "manuscript quality through automated review tooling and structured feedback loops.", "journal_name": "MISQ"}, None),
        "anonymity-check": ("/anonymity-check/submit", {}, pdf),
        "journal-check": ("/journal-check/submit", {"journal_key": next(iter(journals.JOURNAL_SPECS))}, pdf),
        "citation-gap": ("/citation-gap/submit", {}, pdf),
        "revision-review": ("/revision-review/submit", {"original_review_md": "# Review\n\n" + "Fix the sample. " * 30}, pdf),
        "response-review": ("/response-review/submit", {"reviewer_comments": "Reviewer 1: the sample is small. " * 5,
                                                        "author_response": "We added 200 participants. " * 5}, pdf),
        "response-draft": ("/response-review/draft/submit",
                           {"reviewer_comments": "Reviewer 1: the sample is small. " * 5}, pdf),
        "resume-review": ("/resume-review/submit", {}, pdf),
        "prose-review": ("/prose-review/submit", {}, txt),
    }[category]
    return http.post(path, data={"token": token, **data}, files=files)


ONE_OFF = ["paper-review-standard", "paper-review-journal", "paper-review-deep", "cover-letter", "anonymity-check",
           "journal-check", "citation-gap", "revision-review", "response-review", "response-draft", "resume-review",
           "prose-review", "prose-review-long"]


# ---------- the replacement works, through the link in the email ----------

@pytest.mark.parametrize("expired", [False, True])
@pytest.mark.parametrize("product_key", ONE_OFF)
def test_the_emailed_link_runs_the_order_again(client, mails, monkeypatch, product_key, expired):  # noqa: F811
    http, app = client
    sid = "cs_" + product_key
    token = _seed(app, product_key, sid)
    if expired:   # paid six days ago, failed in the last hour of the purchase's week
        app.paper_tokens_dict[sid] = {**app.paper_tokens_dict[sid], "expires_at": time.time() + 1}
    category = app.PAID_PRODUCTS[product_key]["category"]
    if category == "paper-review":
        _crash(monkeypatch)
        _run_paper(token)
    else:
        def _boom(*_a, **_k):
            raise RuntimeError("model down")
        monkeypatch.setattr(pc, "PaperStructure", _boom)
        monkeypatch.setattr(pc, "extract_paper", _boom)
        for mod, fn in (("resume_review", "run_resume_review"), ("response_review", "run_response_review"),
                        ("response_draft", "run_response_draft")):
            import importlib
            m = importlib.import_module("latextools." + mod)
            if hasattr(m, fn):
                monkeypatch.setattr(m, fn, _boom)
        REAL["adjacent"].local(token, product_key, PDF_BYTES, deliver_email="buyer@example.com",
                               abstract_only="x", journal_name="MISQ", reviewer_comments="c", author_response="r",
                               original_review_md="o", resume_filename="cv.pdf")
    assert app.paper_jobs_dict[token]["status"] == "error"
    [mail] = _failures(mails)
    assert mail["to"] == "buyer@example.com"

    if expired:
        real = time.time
        monkeypatch.setattr(time, "time", lambda: real() + 2 * 24 * HOUR)
    link = urlparse(_link(mail))
    q = {k: v[0] for k, v in parse_qs(link.query).items()}
    if "direct_token" in q:
        new = q["direct_token"]
    else:
        r = http.post("/paper-review/redeem-session", json={"session_id": q["session_id"]})
        assert r.status_code == 200, r.text
        body = r.json()
        new = body.get("token") or [t for t in body["tokens"] if t != token][0]
    assert new != token
    r = _submit(http, category, new)
    assert r.status_code == 200, r.text
    # And the status page gives the same way forward, without the address.
    s = http.get(f"/paper-review/status?token={token}").json()
    assert s["status"] == "error" and s["restart_url"] == _link(mail)
    assert "buyer@example.com" not in str(s)


def test_a_pack_gets_one_review_back_and_keeps_the_rest(client, mails, monkeypatch):  # noqa: F811
    http, app = client
    tokens = _register_volume_pack(app, session_id="cs_pack", qty=5, product_key="paper-review-pack-5")
    for t in tokens:
        app.paper_token_index_dict[t] = "cs_pack"
    app.paper_tokens_dict["cs_pack"] = {**app.paper_tokens_dict["cs_pack"], "consumed_tokens": [tokens[0]]}
    _crash(monkeypatch)
    _run_paper(tokens[0])
    entry = app.paper_tokens_dict["cs_pack"]
    unused = [t for t in entry["tokens"] if t not in entry["consumed_tokens"]]
    assert len(unused) == 5 and tokens[0] not in unused
    new = parse_qs(urlparse(_link(_failures(mails)[0])).query)["direct_token"][0]
    assert new in unused and new not in tokens
    assert _submit(http, "paper-review", new).status_code == 200


# ---------- retries ----------

def test_a_job_that_runs_three_times_gives_one_replacement_and_one_email(client, mails, monkeypatch):  # noqa: F811
    _, app = client
    token = _seed(app, "paper-review-standard", "cs_again")
    _crash(monkeypatch)
    for _ in range(3):   # Modal re-runs a preempted function with the same input
        _run_paper(token)
    app.sweep_stale_paper_jobs()
    assert len(_failures(mails)) == 1
    assert len(app.paper_tokens_dict["cs_again"]["tokens"]) == 2


def test_a_refused_email_is_sent_by_the_next_sweep_and_only_once(client, mails, monkeypatch):  # noqa: F811
    _, app = client
    token = _seed(app, "paper-review-standard", "cs_refused")
    _crash(monkeypatch)
    mails.answer = {"status": "error", "detail": "503"}
    _run_paper(token)
    assert app.paper_jobs_dict[token]["failure_email"] == "unsent"
    mails.answer = {"status": "ok"}
    del mails[:]
    for _ in range(3):
        app.sweep_stale_paper_jobs()
    assert len(_failures(mails)) == 1
    assert "notify_email" not in app.paper_jobs_dict[token]
    assert len(app.paper_tokens_dict["cs_refused"]["tokens"]) == 2


@pytest.mark.parametrize("hours,sends", [(20, 1), (30, 0)])
def test_an_email_with_no_reply_is_repeated_only_while_resend_remembers_it(client, mails, monkeypatch, hours, sends):  # noqa: F811
    _, app = client
    token = _seed(app, "paper-review-standard", "cs_noreply")
    _crash(monkeypatch)
    mails.answer = {"status": "error", "reason": "timeout", "no_reply": True}
    _run_paper(token)
    key = _failures(mails)[0]["idempotency_key"]
    assert token in key
    mails.answer = {"status": "ok"}
    del mails[:]
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + hours * HOUR)
    app.sweep_stale_paper_jobs()
    assert [m["idempotency_key"] for m in _failures(mails)] == [key] * sends


def test_a_failed_free_check_sends_no_email(client, mails, monkeypatch):  # noqa: F811
    _, app = client
    token = _seed(app, "citation-gap", "cs_free")

    def _boom(*_a, **_k):
        raise RuntimeError("model down")
    monkeypatch.setattr(pc, "extract_paper", _boom)
    REAL["adjacent"].local(token, "citation-gap", PDF_BYTES, deliver_email="a@example.com", free_check=True)
    assert app.paper_jobs_dict[token]["status"] == "error"
    assert not _failures(mails)


# ---------- a hollow review is not a finished one ----------

@pytest.mark.parametrize("ok,finished", [(7, True), (4, True), (3, False), (0, False)])
def test_too_few_reviewers_is_not_a_review(ok, finished):
    assert (7 - pc.failed_reviewers({"panel": [{"status": "ok"}] * ok + [{"status": "error"}] * (7 - ok)})
            >= pc.MIN_PANEL_REVIEWERS) is finished


@pytest.mark.parametrize("result", [
    {"status": "done", "result_md": ""},
    {"status": "done", "result_md": "  \n"},
    {"status": "error", "error": "review_incomplete", "result_md": ""},
])
def test_an_empty_report_is_a_failed_order(client, mails, monkeypatch, result):  # noqa: F811
    _, app = client
    token = _seed(app, "paper-review-standard", "cs_hollow")

    async def _hollow(*_a, **_k):
        return dict(result)
    monkeypatch.setattr(pc, "run_review_pipeline", _hollow)
    _run_paper(token)
    job = app.paper_jobs_dict[token]
    assert job["status"] == "error" and job["replacement_token"]
    assert len(mails) == 1 and _failures(mails)


# ---------- deletion ----------

def test_a_finished_result_nobody_opened_is_deleted_within_48_hours(client, mails):  # noqa: F811
    _, app = client
    now = time.time()
    jobs = app.paper_jobs_dict
    jobs["old"] = {"status": "done", "result_md": "# R", "started_at": now - 25 * HOUR, "finished_at": now - 24.9 * HOUR}
    jobs["old-no-start"] = {"status": "done", "result_md": "# R", "finished_at": now - 25 * HOUR}
    jobs["new"] = {"status": "done", "result_md": "# R", "started_at": now - 2 * HOUR, "finished_at": now - HOUR}
    assert app.sweep_stale_paper_jobs() == 2
    assert [k for k, _ in jobs.items()] == ["new"]
    assert app.PAPER_JOB_TTL_SECONDS + 24 * HOUR <= 48 * HOUR   # the sweep runs once a day


def test_a_job_that_is_still_running_is_left_alone(client, mails):  # noqa: F811
    _, app = client
    now = time.time()
    jobs = app.paper_jobs_dict
    jobs["running"] = {"status": "running", "started_at": now - 1.5 * HOUR}
    jobs["queued"] = {"status": "queued", "started_at": now - 20 * HOUR}
    jobs["no-time"] = {"status": "running"}
    before = {k: dict(v) for k, v in jobs.items()}
    assert app.sweep_stale_paper_jobs() == 0
    assert {k: v["status"] for k, v in jobs.items()} == {k: v["status"] for k, v in before.items()}
    assert not mails


def test_a_job_killed_part_way_gets_its_replacement_and_email_from_the_sweep(client, mails):  # noqa: F811
    _, app = client
    token = _seed(app, "paper-review-standard", "cs_killed")
    app.paper_jobs_dict[token] = {"status": "running", "started_at": time.time() - 3 * HOUR}
    for _ in range(2):
        app.sweep_stale_paper_jobs()
    job = app.paper_jobs_dict[token]
    assert job["status"] == "error" and job["replacement_token"]
    assert len(_failures(mails)) == 1   # to the address on the purchase


def test_an_old_failed_entry_is_deleted_without_an_email(client, mails):  # noqa: F811
    """Failures recorded before this change carry no email state, so no past customer hears from the first sweep."""
    _, app = client
    token = _seed(app, "paper-review-standard", "cs_legacy")
    app.paper_jobs_dict[token] = {"status": "error", "error": "pipeline_failed"}
    assert app.sweep_stale_paper_jobs() == 1
    assert not mails and len(app.paper_tokens_dict["cs_legacy"]["tokens"]) == 1
