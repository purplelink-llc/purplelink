"""The Instagram leg of the RubbleFront daily post survives a dropped status request, and still stops on a real error."""
import importlib.util
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "video" / "rf-daily" / "post_meta.py"
spec = importlib.util.spec_from_file_location("rf_post_meta", SRC)
pm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pm)
DROP = {"error": "network: timed out"}
DONE = {"status_code": "FINISHED"}


def wait(monkeypatch, replies):
    it = iter(replies)
    monkeypatch.setattr(pm, "_call", lambda *a, **k: next(it))
    return pm._wait_ig({"token": "t"}, "1", pause=0)


def test_dropped_request_is_asked_again(monkeypatch):
    assert wait(monkeypatch, [{"status_code": "IN_PROGRESS"}, DROP, DONE]) is None


def test_an_outage_still_ends(monkeypatch):
    assert "network" in wait(monkeypatch, [DROP] * 6 + [DONE])


def test_real_errors_stop_at_once(monkeypatch):
    assert wait(monkeypatch, [{"status_code": "ERROR"}, DONE])
    assert wait(monkeypatch, [{"error": "Invalid token (code 190)"}, DONE])
