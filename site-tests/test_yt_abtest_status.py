"""The weekly thumbnail-test check: a finished test is reported, and one video that fails to load does not stop the
others. scripts/yt-abtest.py status is driven with a stubbed Studio reader; no browser, no network."""
import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "yt-abtest.py"


@pytest.fixture
def abtest(tmp_path, monkeypatch):
    log = tmp_path / "ab-tests.json"
    log.write_text(json.dumps([{"video": v, "status": "Running…"} for v in ("vidDONE", "vidFAIL", "vidRUN")]))
    monkeypatch.setenv("YT_ABTEST_LOG", str(log))
    spec = importlib.util.spec_from_file_location("yt_abtest_under_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod, log


def test_results_ready_is_a_result_and_one_failure_does_not_drop_the_rest(abtest, capsys):
    mod, log = abtest
    studio = {"vidDONE": "Thumbnail Learn more Results ready Get suggestions",
              "vidRUN": "Thumbnail Learn more Running… Get suggestions"}

    def status_of(vid):
        if vid == "vidFAIL":
            raise TimeoutError("document.querySelectorAll('#textbox').length >= 2")
        return studio[vid]

    mod.status_of = status_of
    with pytest.raises(SystemExit) as exit_:
        mod.status([])
    assert exit_.value.code == 1
    out, err = capsys.readouterr()
    assert "RESULT vidDONE" in out and "open vidRUN" in out
    assert "ERROR vidFAIL: TimeoutError" in err
    saved = {x["video"]: x["status"] for x in json.loads(log.read_text())}
    assert "Results ready" in saved["vidDONE"] and "Running" in saved["vidRUN"]
    assert saved["vidFAIL"] == "Running…"           # unread, still checked next week


def test_a_reported_result_is_not_checked_again(abtest, capsys):
    mod, log = abtest
    log.write_text(json.dumps([{"video": "vidDONE", "status": "Results ready"}]))
    mod.status_of = lambda vid: pytest.fail("a finished test was opened again")
    mod.status([])
