"""A paid job that leaves the customer with nothing now leaves a log line:
- `_reissue_token_on_failure` finding no purchase for the failed token (the customer sees replacement_token: null);
- `sweep_stale_paper_jobs` purging a job still "running" a day later (killed by a timeout or out of memory before
  any handler ran: no result, no replacement).
Return values and what is purged are unchanged."""
import logging
import time

import pytest


class _FakeDict:
    def __init__(self):
        self._data = {}

    def get(self, key, default=None):
        return self._data.get(key, default)

    def __getitem__(self, key):
        return self._data[key]

    def __setitem__(self, key, value):
        self._data[key] = value

    def __delitem__(self, key):
        del self._data[key]

    def items(self):
        return self._data.items()


@pytest.fixture
def backend_app(monkeypatch):
    import app as backend_app

    monkeypatch.setattr(backend_app, "paper_tokens_dict", _FakeDict())
    monkeypatch.setattr(backend_app, "paper_token_index_dict", _FakeDict())
    monkeypatch.setattr(backend_app, "paper_jobs_dict", _FakeDict())
    return backend_app


def test_reissue_with_no_purchase_is_logged(backend_app, caplog):
    with caplog.at_level(logging.WARNING, logger=backend_app.logger.name):
        assert backend_app._reissue_token_on_failure("tok-orphan-123456") is None
    assert "token reissue: no purchase found for failed token=tok-orphan-1" in caplog.text


def test_sweep_logs_a_job_that_never_finished_and_still_purges_it(backend_app, caplog):
    old = time.time() - backend_app.PAPER_JOB_TTL_SECONDS - 3600
    backend_app.paper_jobs_dict["tok-killed-abcdef"] = {"status": "running", "started_at": old}
    backend_app.paper_jobs_dict["tok-errored-abcdef"] = {"status": "error", "started_at": old}
    with caplog.at_level(logging.ERROR, logger=backend_app.logger.name):
        assert backend_app.sweep_stale_paper_jobs() == 2
    errs = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
    assert len(errs) == 1
    assert "paid job never finished: token=tok-killed-a status=running" in errs[0]
    assert "abcdef" not in errs[0]  # token is truncated in the log


def test_sweep_of_finished_jobs_logs_no_error(backend_app, caplog):
    old = time.time() - backend_app.PAPER_JOB_TTL_SECONDS - 3600
    backend_app.paper_jobs_dict["tok-done"] = {"status": "done", "started_at": old}
    with caplog.at_level(logging.ERROR, logger=backend_app.logger.name):
        assert backend_app.sweep_stale_paper_jobs() == 1
    assert [r for r in caplog.records if r.levelno >= logging.ERROR] == []
