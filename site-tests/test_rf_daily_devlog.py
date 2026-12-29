"""RubbleFront dev log episodes: wording, subtitle pages, and the shelf that feeds the daily slot."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

RF = Path(__file__).resolve().parents[1] / "video" / "rf-daily"
sys.path.insert(0, str(RF))
import shelf  # noqa: E402
from rf_lint import lint  # noqa: E402

EPISODES = json.loads((RF / "devlogs.json").read_text())["episodes"]


def _state(root, ready):
    for e in ready:
        d = root / "devlog" / e
        d.mkdir(parents=True)
        (d / "clip.mp4").write_bytes(b"x")
        (d / "qa.png").write_bytes(b"x")
        (d / "meta.json").write_text(json.dumps({"kind": "devlog", "episode": e}))
        (d / "READY").touch()
    return root


def _posted(state, day):
    with (state / "ledger.jsonl").open("a") as f:
        f.write(json.dumps({"date": day, "platform": "youtube", "status": "posted"}) + "\n")


class Episodes(unittest.TestCase):
    def test_every_episode_is_complete_and_clean(self):
        for ep in EPISODES:
            with self.subTest(ep["id"]):
                for text in [ep["hook"], ep["sub"], ep["summary"], *(b["say"] for b in ep["beats"])]:
                    self.assertEqual(lint(text), [])
                self.assertTrue(ep["pr"])
                self.assertGreaterEqual(len(ep["after"]), 8)
                views = [b["view"] for b in ep["beats"]]
                self.assertEqual(views[0], "before")
                self.assertIn("wipe", views)
                self.assertLessEqual(len(f"{ep['hook']} | RubbleFront dev log"), 100)
                for b in ep["beats"]:
                    self.assertEqual(sum(k in b for k in ("at", "still", "replay", "hold", "picture")), 1)
                    if "picture" in b:
                        self.assertTrue((RF / b["picture"]).is_file(), b["picture"])
                        self.assertTrue(b["tag"], "a still from elsewhere says where it is from")


class Shelf(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def _episode(self, state, day):
        return json.loads((state / day / "meta.json").read_text())["episode"]

    def test_each_episode_posts_once_on_its_days(self):
        first, second = EPISODES[0]["id"], EPISODES[1]["id"]
        state = _state(self.root, [first, second])
        sat, sun, tue, sat2 = "2026-12-26", "2026-12-27", "2026-12-29", "2027-01-02"
        self.assertEqual(shelf.take(state, sun, state / sun), shelf.NONE_TODAY)
        self.assertFalse((state / sun).exists())
        self.assertEqual(shelf.take(state, sat, state / sat), 0)
        self.assertEqual(self._episode(state, sat), first)
        self.assertEqual(shelf.waiting(state), [first, second])     # nothing posted yet, so it is still next
        _posted(state, sat)
        self.assertEqual(shelf.take(state, sat, state / sat), 0)    # a rerun that day keeps the same episode
        self.assertEqual(self._episode(state, sat), first)
        self.assertEqual(shelf.take(state, tue, state / tue), 0)
        self.assertEqual(self._episode(state, tue), second)
        _posted(state, tue)
        self.assertEqual(shelf.take(state, sat2, state / sat2), shelf.NONE_TODAY)

    def test_an_unwatched_episode_never_posts(self):
        state = _state(self.root, [EPISODES[0]["id"]])
        (state / "devlog" / EPISODES[0]["id"] / "READY").unlink()
        self.assertEqual(shelf.take(state, "2026-12-26", state / "d"), shelf.NONE_TODAY)


if __name__ == "__main__":
    unittest.main()
