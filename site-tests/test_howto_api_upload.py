"""Daily how-to uploads go through the YouTube Data API (scripts/howto-publish.py upload, via yt_guard), and the
Studio-only A/B/C thumbnail test is queued instead of blocking the publish when the automation Chrome is signed out.
Fake guard and fake subprocess: no network, no browser."""
import datetime as dt
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("howto_publish_api", ROOT / "scripts" / "howto-publish.py")
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)

TODAY = dt.date(2026, 12, 17)


class FakeGuard:
    def __init__(self, result=None, error=None):
        self.calls, self.result, self.error = [], result, error

    def guarded_upload(self, channel, kind, path, title, desc, **kw):
        self.calls.append((channel, kind, str(path), title, desc, kw))
        if self.error:
            raise self.error
        return self.result


def ok(vid="-abc123DEF4", privacy="public", duplicate=False):
    return {"id": vid, "url": f"https://youtu.be/{vid}", "channel_id": "UCUv28P5SUzT4RLQOmi3EK8w",
            "channel_title": "Purplelink", "privacy": privacy, "duplicate": duplicate, "thumbnail": True}


def test_upload_uses_the_guard_public_on_purplelink_with_thumbnail_a(tmp_path):
    g = FakeGuard(ok())
    vid = H.upload(tmp_path / "x-16x9.mp4", "howto", "Title", "Desc", tmp_path / "x-thumb-A.jpg", guard=g)
    assert vid == "-abc123DEF4"
    channel, kind, _, title, desc, kw = g.calls[0]
    assert (channel, kind, title, desc) == ("purplelink", "howto", "Title", "Desc")
    assert kw["privacy"] == "public" and kw["thumbnail"].endswith("x-thumb-A.jpg")


def test_both_kinds_are_allowed_for_the_purplelink_channel():
    reg = json.loads((ROOT / "scripts" / "yt-channels.json").read_text())
    ch = reg.get("purplelink") or reg["channels"]["purplelink"]
    assert {"howto", "howto-short"} <= set(ch["kinds"]) and ch["confirmed"] is True


def test_guard_refusal_or_quota_stops_the_publish(tmp_path):
    g = FakeGuard(error=RuntimeError("quotaExceeded"))
    with pytest.raises(SystemExit, match="upload failed for a.mp4: RuntimeError: quotaExceeded"):
        H.upload(tmp_path / "a.mp4", "howto", "T", "D", tmp_path / "A.jpg", guard=g)


def test_a_video_that_is_not_public_stops_the_publish(tmp_path):
    with pytest.raises(SystemExit, match="is private, not public"):
        H.upload(tmp_path / "a.mp4", "howto", "T", "D", tmp_path / "A.jpg", guard=FakeGuard(ok(privacy="private")))


def test_start_abtest_reports_failure_without_raising():
    def run(cmd, **kw):
        assert cmd[2:4] == ["start", "-abc123DEF4"]
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="Studio not signed in")
    assert H.start_abtest("-abc123DEF4", [Path("A"), Path("B"), Path("C")], run=run) == {
        "started": False, "detail": "Studio not signed in"}

    def boom(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 1200)
    assert H.start_abtest("v", [Path("A")] * 3, run=boom)["started"] is False


def _thumbs(tmp_path, n=3):
    out = []
    for k in "ABC"[:n]:
        p = tmp_path / f"t-{k}.jpg"
        p.write_bytes(b"x")
        out.append(p)
    return out


def test_queue_then_retry_starts_drops_and_keeps(tmp_path):
    q = tmp_path / "pending.json"
    th = _thumbs(tmp_path)
    H.queue_abtest("old", "s0", th, "signed out", TODAY - dt.timedelta(days=20), path=q)
    H.queue_abtest("good", "s1", th, "signed out", TODAY - dt.timedelta(days=1), path=q)
    H.queue_abtest("bad", "s2", th, "signed out", TODAY, path=q)
    H.queue_abtest("today", "s3", th, "signed out", TODAY, path=q)
    H.queue_abtest("good", "s1", th, "again", TODAY - dt.timedelta(days=1), path=q)  # re-queue replaces, no duplicate
    assert [i["video_id"] for i in json.loads(q.read_text())] == ["old", "bad", "today", "good"]

    tried = []

    def start(vid, thumbs):
        tried.append(vid)
        return {"started": vid == "good", "detail": "still signed out"}

    out = H.retry_pending_abtests(TODAY, skip={"today"}, path=q, start=start)
    assert out == {"old": "dropped", "bad": "still queued", "good": "started"}
    assert tried == ["bad", "good"]  # old dropped before trying; today's own video is skipped
    assert [i["video_id"] for i in json.loads(q.read_text())] == ["bad", "today"]


def test_retry_drops_an_entry_whose_thumbnails_are_gone(tmp_path):
    q = tmp_path / "pending.json"
    th = _thumbs(tmp_path)
    H.queue_abtest("v", "s", th, "x", TODAY, path=q)
    th[1].unlink()
    assert H.retry_pending_abtests(TODAY, path=q, start=lambda v, t: pytest.fail("must not start")) == {"v": "dropped"}
    assert json.loads(q.read_text()) == []


def test_no_queue_file_means_nothing_to_do(tmp_path):
    assert H.retry_pending_abtests(TODAY, path=tmp_path / "none.json") == {}


def test_publish_no_longer_calls_the_studio_uploader():
    src = (ROOT / "scripts" / "howto-publish.py").read_text()
    assert '"yt-upload.py"' not in src
