"""A model reply nobody could read now leaves a log line.

- `_call_json_findings` returning "unparsed" (used by the Response Review personas, Response Draft
  batches and others) marked the section as an error with nothing in the logs saying why.
- AI-SCoRe with no readable evaluations scored every item notMet: the customer saw a low score and
  the logs were silent.
Return values are unchanged."""
import logging
from types import SimpleNamespace

import pytest

from latextools import aiscore, papercheck


@pytest.mark.asyncio
async def test_unparsed_reply_is_logged(caplog):
    calls = []

    async def _fake_message(client, **kw):
        calls.append(kw)
        return "Sorry, here is prose instead of JSON."

    with caplog.at_level(logging.WARNING, logger=papercheck.logger.name):
        found, status = await papercheck._call_json_findings(
            None, system="s", user_content=[{"type": "text", "text": "x"}], max_tokens=10,
            model="m-test", message_fn=_fake_message,
        )
    assert (found, status, len(calls)) == ([], "unparsed", 2)
    assert "model reply unreadable as a JSON array twice (model=m-test" in caplog.text


@pytest.mark.asyncio
async def test_parsed_reply_logs_nothing(caplog):
    async def _fake_message(client, **kw):
        return '[{"id": "a"}]'

    with caplog.at_level(logging.WARNING, logger=papercheck.logger.name):
        found, status = await papercheck._call_json_findings(
            None, system="s", user_content=[], max_tokens=10, message_fn=_fake_message,
        )
    assert status == "ok" and found == [{"id": "a"}]
    assert "unreadable" not in caplog.text


@pytest.mark.asyncio
async def test_aiscore_with_no_readable_evaluations_is_logged(monkeypatch, caplog):
    monkeypatch.setattr(papercheck, "extract_paper",
                        lambda b: SimpleNamespace(title="T", abstract="A", body="Body text."))

    async def _fake_message(client, **kw):
        return "no json here"

    monkeypatch.setattr(papercheck, "_anthropic_message", _fake_message)
    with caplog.at_level(logging.ERROR, logger=aiscore.logger.name):
        result = await aiscore.run_aiscore(b"%PDF-1.4")
    assert result["status"] == "done"          # unchanged: still a scored result
    assert result["evaluations"] == []
    assert "aiscore: no checklist evaluations could be read from the model reply (12 chars)" in caplog.text
