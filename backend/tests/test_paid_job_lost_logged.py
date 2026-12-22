"""A paid job that leaves the customer with nothing now leaves a log line:
- `_reissue_token_on_failure` finding no purchase for the failed token (the customer sees replacement_token: null);
- `sweep_stale_paper_jobs` finding a job still "running" long after the time limit (killed by a timeout or out of
  memory before any handler ran). Since 2026-12-21 the sweep also closes that job with a replacement token, so the
  entry stays until its own clock runs out."""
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


def test_sweep_logs_a_job_that_never_finished_and_closes_it(backend_app, caplog):
    old = time.time() - backend_app.PAPER_JOB_TTL_SECONDS - 3600
    backend_app.paper_jobs_dict["tok-killed-abcdef"] = {"status": "running", "started_at": old}
    backend_app.paper_jobs_dict["tok-errored-abcdef"] = {"status": "error", "started_at": old}
    with caplog.at_level(logging.ERROR, logger=backend_app.logger.name):
        assert backend_app.sweep_stale_paper_jobs() == 1          # only the finished error entry is deleted
    errs = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
    lost = [e for e in errs if "paid job never finished" in e]
    assert len(lost) == 1 and "token=tok-killed-a status=running" in lost[0]
    assert not any("abcdef" in e for e in errs)  # token is truncated in the log
    assert backend_app.paper_jobs_dict.get("tok-killed-abcdef")["status"] == "error"


def test_sweep_of_finished_jobs_logs_no_error(backend_app, caplog):
    old = time.time() - backend_app.PAPER_JOB_TTL_SECONDS - 3600
    backend_app.paper_jobs_dict["tok-done"] = {"status": "done", "started_at": old}
    with caplog.at_level(logging.ERROR, logger=backend_app.logger.name):
        assert backend_app.sweep_stale_paper_jobs() == 1
    assert [r for r in caplog.records if r.levelno >= logging.ERROR] == []
