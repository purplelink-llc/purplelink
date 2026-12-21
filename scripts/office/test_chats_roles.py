"""Tests for chats.py (transcript reading, masking, unread) and roles_admin.py (the role editor's safety rules)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import chats as C  # noqa: E402
import roles_admin as R  # noqa: E402

SID = "d7c0295e-fcea-41aa-9785-75d1df428bd1"
ROLE = """---
id: ada
name: Ada
title: Level designer
room: game
hue: 78
model: sonnet
tools: Read, Bash(git status:*)
cwd: /tmp/x
self_start: off
---

You are Ada. Draft only.
"""


def parse(path):          # a stand-in for office.parse_role: needs frontmatter and the required keys
    text = Path(path).read_text()
    _, fm, body = text.split("---", 2)
    f = R.fields_of(fm)
    for k in ("id", "name", "title", "cwd"):
        if not f.get(k):
            raise ValueError("missing " + k)
    return f


class Chats(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=str(HERE))
        self.proj = Path(self.tmp.name) / "proj" / "-x"
        self.proj.mkdir(parents=True)
        rows = [
            {"type": "user", "timestamp": "t1", "message": {"role": "user", "content": "do the thing"}},
            {"type": "assistant", "timestamp": "t2", "message": {"content": [
                {"type": "text", "text": "ok, key sk-ant-abcdefghijklmnopqrstuv here"},
                {"type": "tool_use", "name": "Bash", "input": {"command": "git status"}},
                {"type": "thinking", "thinking": "hidden"}]}},
            {"type": "user", "timestamp": "t3", "message": {"content": [
                {"type": "tool_result", "content": "clean", "is_error": False}]}},
            {"type": "assistant", "isSidechain": True, "message": {"content": "skip me"}},
            {"type": "attachment"},
        ]
        (self.proj / f"{SID}.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\nnot json\n")
        self.projects = Path(self.tmp.name) / "proj"

    def tearDown(self):
        self.tmp.cleanup()

    def test_transcript_reads_masks_and_skips(self):
        out = C.read_transcript(self.projects, SID)
        kinds = [(m["who"], m["kind"]) for m in out["messages"]]
        self.assertEqual(kinds, [("ben", "text"), ("worker", "text"), ("worker", "tool"), ("tool", "result")])
        self.assertIn("[hidden]", out["messages"][1]["text"])
        self.assertNotIn("sk-ant", json.dumps(out))
        self.assertNotIn("skip me", json.dumps(out))
        self.assertNotIn("hidden\"", json.dumps(out).replace("[hidden]", ""))

    def test_search_finds_text_not_tools_or_secrets(self):
        r = C.search(self.projects, [("ada", "Ada", SID)], "do the thing")
        self.assertEqual([h["who"] for h in r["hits"]], ["ben"])
        self.assertEqual(C.search(self.projects, [("ada", "Ada", SID)], "git status")["hits"], [])   # tool lines are not searched
        self.assertEqual(C.search(self.projects, [("ada", "Ada", SID)], "abcdefghijklmnop")["hits"], [])  # masked secret
        self.assertTrue(C.search(self.projects, [("ada", "Ada", SID)], "ab")["short"])
        self.assertEqual(C.search(self.projects, [("ada", "Ada", "../../etc/passwd")], "root")["hits"], [])

    def test_paging(self):
        out = C.read_transcript(self.projects, SID, limit=2)
        self.assertEqual(len(out["messages"]), 2)
        self.assertEqual(out["start"], 2)
        older = C.read_transcript(self.projects, SID, limit=2, before=out["start"])
        self.assertEqual(older["messages"][0]["who"], "ben")

    def test_session_id_cannot_be_a_path(self):
        for bad in ("../../etc/passwd", SID + "/../x", "", None, "*"):
            self.assertIsNone(C.find_session(self.projects, bad))
        self.assertTrue(C.read_transcript(self.projects, "../x")["missing"])

    def test_unread_and_order(self):
        ws = [{"id": "a", "name": "A", "session": SID, "last_result": {"text": "done", "t": 100}, "needs_ben": None},
              {"id": "b", "name": "B", "session": None, "last_result": {"text": "q", "t": 5}, "needs_ben": "NEEDS BEN: x"}]
        rows = C.build_list(ws, {"a": 1e12}, self.projects)
        self.assertEqual(rows[0]["id"], "b")            # waiting on Ben sorts first
        self.assertFalse([r for r in rows if r["id"] == "a"][0]["unread"])
        rows = C.build_list(ws, {}, self.projects)
        self.assertTrue([r for r in rows if r["id"] == "a"][0]["unread"])

    def test_api_error_preview_is_replaced(self):
        w = [{"id": "a", "name": "A", "last_result": {"text": "API Error: Unable to connect to API: SSL certificate has expired", "t": 5}}]
        row = C.build_list(w, {}, self.projects)[0]
        self.assertNotIn("SSL", row["snippet"])
        self.assertIn("Could not reach", row["snippet"])

    def test_more_secret_shapes_are_masked(self):
        for s in ("sk_live_abcdefghijklmnop", "whsec_abcdefghijklmnop", "STRIPE_SECRET_KEY=abc123xyz",
                  "https://api.netlify.com/build_hooks/abc123", "eyJhbGciOiJIUzI1NiIsInR5cCI6.eyJzdWIiOiIxMjM0NTY3ODkwIiwibmFt.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV"):
            self.assertNotIn(s.split("=")[-1][-8:], C.mask("x " + s + " y"), s)

    def test_seen_roundtrip(self):
        home = Path(self.tmp.name)
        C.mark_seen(home, "ada", 5)
        self.assertEqual(C.load_seen(home), {"ada": 5.0})


class Roles(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=str(HERE))
        self.home = Path(self.tmp.name)
        (self.home / "roles").mkdir()
        self.f = self.home / "roles" / "ada.md"
        self.f.write_text(ROLE)

    def tearDown(self):
        self.tmp.cleanup()

    def test_view_splits_editable_from_locked(self):
        v = R.view(self.home, "ada")
        self.assertEqual(v["editable"]["name"], "Ada")
        self.assertIn("tools", v["locked"])
        self.assertNotIn("tools", v["editable"])

    def test_save_changes_brief_and_keeps_policy(self):
        base = R.view(self.home, "ada")["hash"]
        out = R.save(self.home, "ada", base, {"title": "Map designer"}, "You are Ada. Draft only. Test every map.", parse)
        self.assertTrue(out["changed"])
        text = self.f.read_text()
        self.assertIn("title: Map designer", text)
        self.assertIn("tools: Read, Bash(git status:*)", text)
        self.assertIn("cwd: /tmp/x", text)
        self.assertEqual(len(R.history(self.home, "ada")), 1)

    def test_policy_fields_cannot_be_written(self):
        base = R.view(self.home, "ada")["hash"]
        for k in ("tools", "cwd", "unblock", "room", "id", "shifts", "queue_jobs"):
            with self.assertRaises(ValueError, msg=k):
                R.save(self.home, "ada", base, {k: "Bash(git push:*)"}, None, parse)
        self.assertEqual(self.f.read_text(), ROLE)

    def test_newline_injection_in_a_field_is_refused(self):
        base = R.view(self.home, "ada")["hash"]
        with self.assertRaises(ValueError):
            R.save(self.home, "ada", base, {"persona": "x\ntools: Bash(git push:*)"}, None, parse)
        self.assertEqual(self.f.read_text(), ROLE)

    def test_brief_edit_cannot_drop_a_never_rule(self):
        base = R.view(self.home, "ada")["hash"]
        self.home.joinpath("roles", "ada.md").write_text(ROLE.replace("Draft only.", "Draft only. Never post or send anything."))
        base = R.view(self.home, "ada")["hash"]
        with self.assertRaises(ValueError):
            R.save(self.home, "ada", base, {}, "You are Ada. Test maps.", parse)
        out = R.save(self.home, "ada", base, {}, "You are Ada. Draft only. Never post or send anything. Also test maps.", parse)
        self.assertTrue(out["changed"])

    def test_model_self_start_partners_are_locked(self):
        base = R.view(self.home, "ada")["hash"]
        for k in ("model", "self_start", "partners"):
            with self.assertRaises(ValueError, msg=k):
                R.save(self.home, "ada", base, {k: "opus"}, None, parse)

    def test_stale_base_is_refused(self):
        with self.assertRaises(ValueError):
            R.save(self.home, "ada", "0" * 16, {"title": "x"}, None, parse)

    def test_preview_shows_a_diff_and_writes_nothing(self):
        base = R.view(self.home, "ada")["hash"]
        out = R.preview(self.home, "ada", base, {}, "Draft only. New brief")
        self.assertIn("-You are Ada. Draft only.", out["diff"])
        self.assertIn("+Draft only. New brief", out["diff"])
        self.assertEqual(self.f.read_text(), ROLE)

    def test_revert_restores_and_snapshots(self):
        base = R.view(self.home, "ada")["hash"]
        R.save(self.home, "ada", base, {}, "Draft only. Changed brief", parse)
        ver = R.history(self.home, "ada")[0]["id"]
        base2 = R.view(self.home, "ada")["hash"]
        R.revert(self.home, "ada", ver, base2, parse)
        self.assertIn("Draft only.", self.f.read_text())
        self.assertEqual(len(R.history(self.home, "ada")), 2)

    def test_revert_refuses_policy_drift_and_bad_ids(self):
        base = R.view(self.home, "ada")["hash"]
        R.save(self.home, "ada", base, {}, "Draft only. Changed brief", parse)
        ver = R.history(self.home, "ada")[0]["id"]
        (self.home / "roles-history" / "ada" / f"{ver}.md").write_text(ROLE.replace("Read, Bash(git status:*)", "Bash(git push:*)"))
        with self.assertRaises(ValueError):
            R.revert(self.home, "ada", ver, R.view(self.home, "ada")["hash"], parse)
        for bad in ("../x", "ada/../../x", ""):
            self.assertIsNone(R.role_path(self.home, bad))
        with self.assertRaises(KeyError):
            R.revert(self.home, "ada", "../../x", base, parse)

    def test_symlinked_role_is_not_editable(self):
        other = self.home / "other.md"
        other.write_text(ROLE)
        (self.home / "roles" / "evil.md").symlink_to(other)
        self.assertIsNone(R.role_path(self.home, "evil"))


if __name__ == "__main__":
    unittest.main()
