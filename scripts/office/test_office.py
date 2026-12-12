"""Tests for the office daemon. A fake `claude` (written per test) stands in for the CLI: no model calls, no usage.
Run: python3 -m pytest -q scripts/office  (or python3 -m unittest scripts/office/test_office.py)
"""
import json
import os
import stat
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
TMP = Path(tempfile.mkdtemp(prefix="office-test-"))
os.environ["OFFICE_HOME"] = str(TMP / "home")
os.environ["OFFICE_QUEUE_DIR"] = str(TMP / "queue")
os.environ["OFFICE_PROJECTS"] = str(TMP / "projects")
os.environ["OFFICE_CAP"] = "2"
sys.path.insert(0, str(HERE))
import office  # noqa: E402

FAKE = r'''#!/usr/bin/env python3
import json, sys, time, os
src = os.environ.get("FAKE_SRC", "none")
args = sys.argv[1:]
if args[:2] == ["auth", "status"]:
    print(json.dumps({"loggedIn": True, "authMethod": os.environ.get("FAKE_AUTH", "claude.ai")}))
    sys.exit(0)
sid = args[args.index("--resume") + 1] if "--resume" in args else "sess-" + str(os.getpid())
def out(e): print(json.dumps(e), flush=True)
out({"type": "system", "subtype": "init", "session_id": sid, "apiKeySource": src, "model": "fake"})
for line in sys.stdin:
    msg = json.loads(line)["message"]["content"]
    if "SLOW" in msg:
        out({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": "sleep 1"}}]}})
        time.sleep(float(os.environ.get("FAKE_SLOW", "1.0")))
    if "mid-task" in msg:
        out({"type": "assistant", "message": {"content": [{"type": "text", "text": "heard: " + msg}]}})
        continue
    out({"type": "assistant", "message": {"content": [{"type": "thinking", "thinking": "considering " + msg}]}})
    out({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Edit", "input": {"file_path": "/x"}}]}})
    reply = "did it"
    if "ASK" in msg:
        reply = "partial.\nNEEDS BEN: which colour?"
    out({"type": "result", "subtype": "success", "is_error": False, "result": reply, "session_id": sid,
         "num_turns": 2, "duration_ms": 5, "usage": {"output_tokens": 3}, "total_cost_usd": 0.0})
'''


def write_fake():
    p = TMP / "fake-claude"
    p.write_text(FAKE)
    p.chmod(p.stat().st_mode | stat.S_IEXEC)
    office.CLAUDE = str(p)


def roles_dir():
    d = TMP / "roles"
    d.mkdir(exist_ok=True)
    for rid, jobs in (("alpha", "job-a, prefix-x"), ("beta", "job-b"), ("gamma", "job-c")):
        (d / f"{rid}.md").write_text(f"---\nid: {rid}\nname: {rid.title()}\ntitle: T {rid}\nhue: 100\n"
                                     f"cwd: {TMP}\ntools: Read, Bash(git push:*), Bash(ls:*)\n"
                                     f"shifts: Shift {rid}, with comma | Other {rid}\nqueue_jobs: {jobs}\n---\nBrief {rid}.\n")
    return d


def wait(cond, t=8.0):
    end = time.time() + t
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


class Base(unittest.TestCase):
    def setUp(self):
        write_fake()
        os.environ.pop("FAKE_SRC", None)
        home = TMP / f"home-{self._testMethodName}"
        self.o = office.Office(office.load_roles(roles_dir()), home=home)

    def tearDown(self):
        for w in self.o.workers.values():
            if w.running:
                w.proc.kill()


class PureTests(unittest.TestCase):
    def test_role_files_parse(self):
        roles = office.load_roles(office.HERE / "roles")
        self.assertEqual(set(roles), {"website", "support", "security", "appdev"})
        self.assertEqual({r["room"] for r in roles.values()}, {"hq"})
        self.assertEqual(office.ownership_conflicts(roles), [])
        sec = roles["security"]["shifts"]
        self.assertIn("Monthly security audit 4/5: local tools, BatteryMeter, Keyfeel, Legroom", sec)
        for r in roles.values():
            self.assertTrue(Path(r["cwd"]).is_absolute())
            self.assertNotIn("Bash(rm", " ".join(r["tools"]))

    def test_private_roles_rooms_and_owners(self):
        pub, priv = TMP / "pub", TMP / "priv"
        for d in (pub, priv):
            d.mkdir(exist_ok=True)
        mk = lambda d, rid, extra: (d / f"{rid}.md").write_text(
            f"---\nid: {rid}\nname: N\ntitle: T\ncwd: {TMP}\nshifts: S {rid}\nqueue_jobs: j-{rid}\n{extra}---\nB\n")
        mk(pub, "one", "")
        mk(priv, "two", "room: video\n")
        roles = office.load_roles(pub, priv)
        self.assertEqual((roles["one"]["room"], roles["two"]["room"]), ("hq", "video"))
        mk(priv, "three", "room: video\nshifts: S two\n")
        self.assertEqual(len(office.ownership_conflicts(office.load_roles(pub, priv))), 1)
        mk(priv, "four", "room: attic\n")
        with self.assertRaises(ValueError):
            office.load_roles(pub, priv)
        (priv / "four.md").unlink()
        for k in range(4):
            mk(priv, f"crowd{k}", "room: video\n")
        with self.assertRaises(ValueError):   # 2 + 4 > 4 desks
            office.load_roles(pub, priv)

    def test_split_list_keeps_parens(self):
        self.assertEqual(office.split_list("Read, Bash(a, b:*), Edit"), ["Read", "Bash(a, b:*)", "Edit"])

    def test_needs_ben(self):
        self.assertEqual(office.needs_ben("done\n**NEEDS BEN: pick A or B**"), "pick A or B")
        self.assertIsNone(office.needs_ben("all good"))

    def test_summarize_poses(self):
        _, pose = office.summarize({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "Grep", "input": {"pattern": "x"}}]}})
        self.assertEqual(pose[0], "reading")
        ents, pose = office.summarize({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "mcp__foo__bar_baz", "input": {}}]}})
        self.assertEqual(pose[0], "running")
        self.assertEqual(ents[0]["tool"], "mcp__foo__bar_baz")

    def test_deny_list_blocks_push_main_and_approve(self):
        joined = " ".join(office.DENY)
        self.assertIn("git push origin main", joined)
        self.assertIn("approval_queue.py approve", joined)


class WorkerTests(Base):
    def test_assign_runs_and_returns_to_lounge(self):
        self.o.assign("alpha", "fix the thing")
        w = self.o.workers["alpha"]
        self.assertTrue(wait(lambda: w.last_result is not None and not w.running))
        self.assertEqual(w.last_result["text"], "did it")
        self.assertTrue(w.session_id.startswith("sess-"))
        kinds = [e["kind"] for e in w.events]
        for k in ("assigned", "thinking", "tool", "done"):
            self.assertIn(k, kinds)
        self.assertEqual(self.o.snapshot_worker("alpha")["status"], "idle")
        log = [json.loads(l) for l in (self.o.home / "log.jsonl").read_text().splitlines()]
        self.assertTrue(any(e["ev"] == "init" and e["billing"] == "plan" for e in log))

    def test_resume_uses_same_session(self):
        self.o.assign("alpha", "one")
        w = self.o.workers["alpha"]
        self.assertTrue(wait(lambda: w.last_result and not w.running))
        sid = w.session_id
        self.assertIn("--resume", self.o.command(w))
        self.o.assign("alpha", "two")
        self.assertTrue(wait(lambda: w.runs == 2 and not w.running and w.last_result["task"] == "two"))
        self.assertEqual(w.session_id, sid)

    def test_cap_two(self):
        os.environ["FAKE_SLOW"] = "1.2"
        for rid in ("alpha", "beta", "gamma"):
            self.o.assign(rid, "SLOW job")
        self.assertTrue(wait(lambda: self.o.running_count() == 2, 3))
        self.assertEqual(self.o.snapshot_worker("gamma")["status"], "waiting_slot")
        self.assertTrue(wait(lambda: self.o.workers["gamma"].last_result is not None, 10))

    def test_inbox_runs_in_same_process(self):
        os.environ["FAKE_SLOW"] = "0.6"
        self.o.assign("alpha", "SLOW first")
        self.o.assign("alpha", "second")
        w = self.o.workers["alpha"]
        self.assertTrue(wait(lambda: not w.running and w.last_result and w.last_result["task"] == "second", 10))
        self.assertEqual(w.runs, 1)

    def test_message_mid_task_is_delivered(self):
        os.environ["FAKE_SLOW"] = "1.0"
        self.o.assign("alpha", "SLOW work")
        w = self.o.workers["alpha"]
        self.assertTrue(wait(lambda: w.running and any(e["kind"] == "tool" for e in w.events)))
        self.assertEqual(self.o.message("alpha", "use blue")["delivered"], "now")
        self.assertTrue(wait(lambda: any(e["kind"] == "said" and "use blue" in e["text"] for e in w.events)))

    def test_needs_ben_then_answer(self):
        self.o.assign("alpha", "ASK me")
        w = self.o.workers["alpha"]
        self.assertTrue(wait(lambda: w.waiting_ben == "which colour?" and not w.running))
        self.assertEqual(self.o.snapshot_worker("alpha")["status"], "needs_ben")
        self.assertEqual(self.o.message("alpha", "blue")["delivered"], "queued as next task")
        self.assertTrue(wait(lambda: w.waiting_ben is None and w.last_result["text"] == "did it" and not w.running))

    def test_api_key_billing_is_refused(self):
        os.environ["FAKE_SRC"] = "ANTHROPIC_API_KEY"
        self.o.assign("alpha", "anything")
        w = self.o.workers["alpha"]
        self.assertTrue(wait(lambda: not w.running and any("refused" in e["text"] for e in w.events)))
        self.assertTrue(w.held)

    def test_preflight_refuses_non_plan_auth(self):
        os.environ["FAKE_AUTH"] = "api_key"
        try:
            self.o.assign("alpha", "anything")
            w = self.o.workers["alpha"]
            self.assertFalse(w.running)
            self.assertEqual(w.runs, 0)
            self.assertEqual(list(w.inbox), ["anything"])
            self.assertTrue(w.held and "claude.ai" in w.error)
        finally:
            os.environ.pop("FAKE_AUTH")

    def test_stop_and_hold(self):
        os.environ["FAKE_SLOW"] = "5"
        self.o.assign("alpha", "SLOW long")
        w = self.o.workers["alpha"]
        self.assertTrue(wait(lambda: w.running))
        self.assertTrue(self.o.stop("alpha")["stopped"])
        self.assertTrue(wait(lambda: not w.running))
        self.assertTrue(w.held)
        self.assertEqual(list(w.inbox), [])   # a stopped task is not silently retried

    def test_pause_file_blocks_start(self):
        (self.o.home / "PAUSE").write_text("")
        self.o.assign("alpha", "x")
        time.sleep(0.4)
        self.assertFalse(self.o.workers["alpha"].running)
        (self.o.home / "PAUSE").unlink()
        self.o.schedule()
        self.assertTrue(wait(lambda: self.o.workers["alpha"].last_result is not None))

    def test_state_survives_restart(self):
        (self.o.home / "PAUSE").write_text("")
        self.o.assign("beta", "later")
        o2 = office.Office(self.o.roles, home=self.o.home)
        self.assertEqual(list(o2.workers["beta"].inbox), ["later"])
        self.assertIn("beta", o2.order)


class ScanTests(Base):
    def test_queue_mapping(self):
        pend = Path(os.environ["OFFICE_QUEUE_DIR"]) / "pending"
        pend.mkdir(parents=True, exist_ok=True)
        for i, job in enumerate(("job-a", "prefix-x-2026", "job-zzz")):
            (pend / f"q-{i}.md").write_text(f"---\nid: q-{i}\njob: {job}\nkind: post\ntarget: t{i}\n---\nbody\n")
        self.o.scan_queue()
        st = self.o.snapshot()
        alpha = next(w for w in st["workers"] if w["id"] == "alpha")
        self.assertEqual([q["id"] for q in alpha["queue"]], ["q-0", "q-1"])
        self.assertEqual([q["id"] for q in st["unassigned_queue"]], ["q-2"])

    def test_queue_action_rejects_bad_id(self):
        with self.assertRaises(ValueError):
            self.o.queue_action("approve", "../x")

    def test_shift_detection(self):
        proj = Path(os.environ["OFFICE_PROJECTS"]) / "p"
        proj.mkdir(parents=True, exist_ok=True)
        f = proj / "s.jsonl"
        f.write_text(json.dumps({"type": "custom-title", "customTitle": "Shift beta, with comma"}) + "\n"
                     + json.dumps({"type": "user", "text": 'quoting "custom-title" here'}) + "\n")
        self.o.scan_shifts({})
        snap = self.o.snapshot_worker("beta")
        self.assertEqual(snap["shift"]["active"]["title"], "Shift beta, with comma")
        self.assertEqual(snap["pose"], "shift")
        old = time.time() - 600
        os.utime(f, (old, old))
        self.o.scan_shifts({})
        self.assertIsNone(self.o.snapshot_worker("beta")["shift"]["active"])


class HttpTests(Base):
    def setUp(self):
        super().setUp()
        from http.server import ThreadingHTTPServer
        self.token = "tok123"
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), None)
        self.port = self.httpd.server_address[1]
        self.httpd.RequestHandlerClass = office.make_handler(self.o, self.token, self.port)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        super().tearDown()

    def req(self, path, body=None, headers=None):
        h = {"Content-Type": "application/json"}
        h.update(headers or {})
        r = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}",
                                   data=json.dumps(body).encode() if body is not None else None, headers=h)
        try:
            resp = urllib.request.urlopen(r, timeout=5)
            return resp.status, resp.read()
        except urllib.error.HTTPError as ex:
            return ex.code, ex.read()

    def test_page_carries_token_and_csp(self):
        code, body = self.req("/")
        self.assertEqual(code, 200)
        self.assertIn(b'content="tok123"', body)

    def test_art_is_served_and_paths_cannot_escape(self):
        code, body = self.req("/static/art/manifest.json")
        self.assertEqual(code, 200)
        art = json.loads(body)
        rooms = art.pop("rooms")
        self.assertIn("hq", rooms)
        for name in [*art, *(f"room-{r}" for r in rooms)]:   # every sprite and room the page can ask for exists
            self.assertEqual(self.req(f"/static/art/{name}.webp")[0], 200, name)
        self.assertNotEqual(self.req("/static/art/../office.py")[0], 200)
        self.assertNotEqual(self.req("/static/art/%2e%2e/office.py")[0], 200)

    def test_api_needs_token(self):
        self.assertEqual(self.req("/api/state")[0], 401)
        self.assertEqual(self.req("/api/state", headers={"X-Office-Token": "nope"})[0], 401)
        self.assertEqual(self.req("/api/state", headers={"X-Office-Token": self.token})[0], 200)

    def test_foreign_origin_and_host_refused(self):
        tok = {"X-Office-Token": self.token}
        self.assertEqual(self.req("/api/state", headers={**tok, "Origin": "https://evil.example"})[0], 403)
        self.assertEqual(self.req("/api/state", headers={**tok, "Host": "evil.example"})[0], 403)

    def test_queue_actions_only_from_page(self):
        tok = {"X-Office-Token": self.token}
        self.assertEqual(self.req("/api/queue/approve", {"id": "q-1"}, tok)[0], 403)

    def test_assign_over_http(self):
        tok = {"X-Office-Token": self.token}
        code, body = self.req("/api/assign", {"role": "alpha", "task": "via http"}, tok)
        self.assertEqual(code, 200)
        self.assertEqual(self.req("/api/assign", {"role": "nobody", "task": "x"}, tok)[0], 400)


class McpTests(unittest.TestCase):
    def test_tools_list_has_no_approve(self):
        import mcp_server
        out = mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        names = [t["name"] for t in out["result"]["tools"]]
        self.assertIn("office_assign", names)
        self.assertFalse(any("approve" in n for n in names))
        init = mcp_server.handle({"jsonrpc": "2.0", "id": 0, "method": "initialize",
                                  "params": {"protocolVersion": "2025-06-18"}})
        self.assertEqual(init["result"]["serverInfo"]["name"], "office")
        self.assertIsNone(mcp_server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}))


if __name__ == "__main__":
    unittest.main()
