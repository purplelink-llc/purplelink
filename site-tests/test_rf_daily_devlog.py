"""RubbleFront dev log episodes: wording, subtitle pages, and the shelf that feeds the daily slot."""
import json
import sys
from pathlib import Path

import pytest

RF = Path(__file__).resolve().parents[1] / "video" / "rf-daily"
sys.path.insert(0, str(RF))
import shelf  # noqa: E402
from rf_lint import lint  # noqa: E402

EPISODES = json.loads((RF / "devlogs.json").read_text())["episodes"]


@pytest.mark.parametrize("ep", EPISODES, ids=lambda e: e["id"])
def test_episode_is_complete_and_clean(ep):
    for text in [ep["hook"], ep["sub"], ep["summary"], *(b["say"] for b in ep["beats"])]:
        assert lint(text) == []
    assert ep["pr"] and len(ep["after"]) >= 8
    assert [b["view"] for b in ep["beats"]][0] == "before" and "wipe" in [b["view"] for b in ep["beats"]]
    assert len(f"{ep['hook']} | RubbleFront dev log") <= 100
    for b in ep["beats"]:
        assert sum(k in b for k in ("at", "still", "replay")) == 1


def _state(tmp_path, ready):
    for e in ready:
        d = tmp_path / "devlog" / e
        d.mkdir(parents=True)
        (d / "clip.mp4").write_bytes(b"x")
        (d / "qa.png").write_bytes(b"x")
        (d / "meta.json").write_text(json.dumps({"kind": "devlog", "episode": e}))
        (d / "READY").touch()
    return tmp_path


def _posted(state, day):
    with (state / "ledger.jsonl").open("a") as f:
        f.write(json.dumps({"date": day, "platform": "youtube", "status": "posted"}) + "\n")


def test_shelf_posts_each_episode_once_on_its_days(tmp_path):
    first, second = EPISODES[0]["id"], EPISODES[1]["id"]
    state = _state(tmp_path, [first, second])
    sat, sun, tue, sat2 = "2026-12-26", "2026-12-27", "2026-12-29", "2027-01-02"
    assert shelf.take(state, sun, state / sun) == shelf.NONE_TODAY
    assert not (state / sun).exists()
    assert shelf.take(state, sat, state / sat) == 0
    assert json.loads((state / sat / "meta.json").read_text())["episode"] == first
    # nothing was posted that day, so the episode is still next
    assert shelf.waiting(state) == [first, second]
    _posted(state, sat)
    # a rerun on the same day keeps the same episode; the next day moves on
    assert shelf.take(state, sat, state / sat) == 0
    assert json.loads((state / sat / "meta.json").read_text())["episode"] == first
    assert shelf.take(state, tue, state / tue) == 0
    assert json.loads((state / tue / "meta.json").read_text())["episode"] == second
    _posted(state, tue)
    assert shelf.take(state, sat2, state / sat2) == shelf.NONE_TODAY


def test_an_unwatched_episode_never_posts(tmp_path):
    state = _state(tmp_path, [EPISODES[0]["id"]])
    (state / "devlog" / EPISODES[0]["id"] / "READY").unlink()
    assert shelf.take(state, "2026-12-26", state / "d") == shelf.NONE_TODAY
