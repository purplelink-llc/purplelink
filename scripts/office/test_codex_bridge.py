"""Tests for codex_bridge.py. A fake `codex` stands in for the CLI: no model calls, no plan usage."""
import json
import os
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import autopilot as ap  # noqa: E402
import codex_bridge as cb  # noqa: E402

FAKE = r'''#!/usr/bin/env python3
import json, os, sys, time
args = sys.argv[1:]
open(os.environ["FAKE_CX_LOG"], "a").write(json.dumps(args) + "\n")
if args[:2] == ["login", "status"]:
    print(os.environ.get("FAKE_CX_LOGIN", "Logged in using ChatGPT")); sys.exit(0)
after = os.environ.get("FAKE_CX_AFTER")
if after:                                   # the session file Codex writes, with the plan figures after this turn
    d = os.path.join(os.environ["CODEX_HOME"], "sessions", "2026", "12", "15")
    os.makedirs(d, exist_ok=True)
    time.sleep(0.01)
    open(os.path.join(d, "rollout-%f.jsonl" % time.time()), "w").write(
        json.dumps({"type": "event_msg", "payload": {"type": "token_count", "rate_limits": json.loads(after)}}) + "\n")
def out(e): print(json.dumps(e), flush=True)
if "resume" not in args:
    out({"type": "thread.started", "thread_id": "th-1"})
out({"type": "turn.started"})
out({"type": "item.completed", "item": {"type": "command_execution", "command": "ls"}})
if os.environ.get("FAKE_CX_FAIL"):
    out({"type": "turn.failed", "error": {"message": os.environ["FAKE_CX_FAIL"]}}); sys.exit(1)
out({"type": "item.completed", "item": {"type": "agent_message", "text": "Second opinion: ship it."}})
out({"type": "turn.completed", "usage": {"output_tokens": 42}})
'''


def limits(used, win_min=43200, start_ago_s=None, bal="246.40", reached=None, plan="go", has=True):
    now = time.time()
    start = now - (start_ago_s if start_ago_s is not None else win_min * 60 / 2)
    return {"primary": {"used_percent": used, "window_minutes": win_min, "resets_at": int(start + win_min * 60)},
            "credits": {"has_credits": has, "balance": bal}, "plan_type": plan, "rate_limit_reached_type": reached}


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="codex-bridge-"))
        self.fake = self.tmp / "codex"
        self.fake.write_text(FAKE)
        self.fake.chmod(self.fake.stat().st_mode | stat.S_IEXEC)
        self.home = self.tmp / "codex-home"
        (self.home / "sessions").mkdir(parents=True)
        self.log = self.tmp / "calls.jsonl"
        self.stop = self.tmp / "CODEX-STOP"
        self.cwd = self.tmp / "own"
        self.cwd.mkdir()
        (self.cwd / "sys.md").write_text("You are Vera.")
        self.env = dict(os.environ, CODEX_HOME=str(self.home), FAKE_CX_LOG=str(self.log), OPENAI_API_KEY="sk-x")

    def seed(self, rl):
        d = self.home / "sessions" / "2026" / "12" / "14"
        d.mkdir(parents=True, exist_ok=True)
        (d / "rollout-seed.jsonl").write_text(json.dumps({"payload": {"rate_limits": rl}}) + "\n")

    def run_bridge(self, *msgs, env=None, extra=()):
        stdin = "".join(json.dumps({"type": "user", "message": {"role": "user", "content": m}}) + "\n" for m in msgs)
        r = subprocess.run([sys.executable, str(HERE / "codex_bridge.py"), "--codex", str(self.fake), "--cwd",
                            str(self.cwd), "--system-file", str(self.cwd / "sys.md"), "--stop-file", str(self.stop),
                            *extra], input=stdin, capture_output=True, text=True, timeout=30, env=env or self.env)
        return [json.loads(x) for x in r.stdout.splitlines() if x.strip()]

    def calls(self):
        return [json.loads(x) for x in self.log.read_text().splitlines()] if self.log.exists() else []

    def test_turns_speak_the_office_protocol_and_resume_the_thread(self):
        ev = self.run_bridge("Review PR 1252", "And the tests?")
        init = [e for e in ev if e.get("subtype") == "init"]
        self.assertEqual(len(init), 1)
        self.assertEqual((init[0]["session_id"], init[0]["apiKeySource"]), ("th-1", "none"))
        res = [e for e in ev if e["type"] == "result"]
        self.assertEqual([r["result"] for r in res], ["Second opinion: ship it."] * 2)
        self.assertTrue(all(not r["is_error"] and r["num_turns"] >= 2 and r["total_cost_usd"] == 0 for r in res))
        self.assertTrue(any(e["type"] == "assistant" and e["message"]["content"][0].get("name") == "Bash" for e in ev))
        execs = [c for c in self.calls() if c[0] == "exec"]
        self.assertNotIn("resume", execs[0])
        self.assertTrue(execs[0][-1].startswith("You are Vera.") and execs[0][-1].endswith("Review PR 1252"))
        self.assertEqual(execs[1][:3], ["exec", "resume", "th-1"])
        self.assertEqual(execs[1][-1], "And the tests?")
        for c in execs:
            self.assertIn("mcp_servers={}", c)
            self.assertIn('sandbox_mode="workspace-write"', c)
            self.assertFalse(any("writable_roots" in x for x in c))     # a reviewer writes only in its own folder

    def test_a_maker_gets_its_write_dirs(self):
        self.run_bridge("make it", extra=("--write-dir", "/w/_worktrees", "--write-dir", "/w/Repo/.git"))
        ex = [c for c in self.calls() if c[0] == "exec"][0]
        self.assertIn('sandbox_workspace_write.writable_roots=["/w/_worktrees", "/w/Repo/.git"]', ex)
        self.assertIn("sandbox_workspace_write.network_access=false", ex)

    def test_a_render_role_gets_only_the_pre_approved_render_server(self):
        self.run_bridge("render it", extra=("--render-root", "/w/nova", "--render-root", "/w/_worktrees"))
        ex = [c for c in self.calls() if c[0] == "exec"][0]
        srv = [x for x in ex if x.startswith("mcp_servers=")]
        self.assertEqual(len(srv), 1)
        self.assertIn("render_mcp.py", srv[0])
        self.assertIn('"--root", "/w/nova", "--root", "/w/_worktrees"', srv[0])
        self.assertIn('default_tools_approval_mode="approve"', srv[0])
        self.assertTrue(srv[0].startswith("mcp_servers={render={") and srv[0].endswith("}}"))

    def test_mcp_tool_calls_show_on_the_page(self):
        e = cb.summarize_item({"type": "mcp_tool_call", "server": "render", "tool": "blender_run"})
        self.assertEqual(e["message"]["content"][0]["name"], "mcp__render__blender_run")

    def test_api_key_is_stripped_and_a_non_chatgpt_login_reads_as_not_plan(self):
        env = dict(self.env, FAKE_CX_LOGIN="Logged in using an API key")
        ev = self.run_bridge("hi", env=env)
        self.assertEqual([e.get("apiKeySource") for e in ev if e.get("subtype") == "init"], ["api-key"])
        self.assertFalse([c for c in self.calls() if c[0] == "exec"])        # nothing ran
        b = cb.Bridge.__new__(cb.Bridge)
        os.environ["OPENAI_API_KEY"] = "sk-x"
        try:
            cb.Bridge.__init__(b, type("A", (), {"resume": None, "stop_file": str(self.stop), "codex": "/bin/false"})())
        finally:
            os.environ.pop("OPENAI_API_KEY")
        self.assertNotIn("OPENAI_API_KEY", b.env)

    def test_pacing_holds_turns_ahead_of_the_window(self):
        self.seed(limits(40.0, start_ago_s=2 * 86400))        # 2 of 30 days passed (~7%), 40% used
        ev = self.run_bridge("hi")
        res = [e for e in ev if e["type"] == "result"]
        self.assertTrue(res[0]["is_error"])
        self.assertIn("pacing", res[0]["result"])
        self.assertFalse([c for c in self.calls() if c[0] == "exec"])
        self.assertFalse(ap.usage_limited(res[0]["result"], True, res[0]["num_turns"]))   # Claude workers keep going

    def test_pacing_allows_and_stops_at_the_cap(self):
        ok, _ = cb.allowed(limits(10.0, start_ago_s=15 * 86400))
        self.assertTrue(ok)
        ok, why = cb.allowed(limits(96.0, start_ago_s=29.9 * 86400))
        self.assertFalse(ok)
        self.assertIn("95%", why)
        self.assertFalse(cb.allowed(limits(1.0, reached="primary"))[0])
        self.assertEqual(cb.allowed(None), (True, ""))

    def test_a_credit_drop_stops_codex_for_good(self):
        self.seed(limits(5.0, bal="246.40"))
        env = dict(self.env, FAKE_CX_AFTER=json.dumps(limits(5.0, bal="240.00")))
        ev = self.run_bridge("hi", "again", env=env)
        res = [e for e in ev if e["type"] == "result"]
        self.assertIn("CODEX STOPPED", res[0]["result"])
        self.assertTrue(self.stop.exists())
        self.assertTrue(res[1]["is_error"])
        self.assertIn("stopped", res[1]["result"])
        self.assertEqual(len([c for c in self.calls() if c[0] == "exec"]), 1)       # the second turn never ran

    def test_first_turn_without_a_session_file_still_checks_the_balance(self):
        env = dict(self.env, FAKE_CX_AFTER=json.dumps(limits(5.0, bal="246.40")))
        self.run_bridge("hi", env=env)                              # no seed: the first turn ever
        self.assertEqual(json.loads((self.tmp / "codex-balance.json").read_text())["balance"], 246.40)
        self.assertFalse(self.stop.exists())
        for f in (self.home / "sessions").rglob("*.jsonl"):
            f.unlink()                                               # sessions cleared: only the saved balance is left
        env = dict(self.env, FAKE_CX_AFTER=json.dumps(limits(5.0, bal="200.00")))
        res = [e for e in self.run_bridge("hi", env=env) if e["type"] == "result"]
        self.assertTrue(self.stop.exists())
        self.assertIn("CODEX STOPPED", res[0]["result"])

    def test_a_drop_between_turns_stops_before_the_next_turn(self):
        (self.tmp / "codex-balance.json").write_text(json.dumps({"balance": 246.40, "tag": "?:go"}))
        self.seed(limits(5.0, bal="230.00"))
        res = [e for e in self.run_bridge("hi") if e["type"] == "result"]
        self.assertTrue(res[0]["is_error"] and self.stop.exists())
        self.assertFalse([c for c in self.calls() if c[0] == "exec"])

    def sign_in_as(self, acct, when="2026-12-15T02:38:07Z"):
        f = self.home / "auth.json"
        f.write_text(json.dumps({"auth_mode": "chatgpt", "tokens": {"account_id": acct, "access_token": "x"}}))
        e = self.epoch(when)
        os.utime(f, (e, e))

    @staticmethod
    def epoch(when):
        from datetime import datetime
        return datetime.fromisoformat(when.replace("Z", "+00:00")).timestamp()

    def lab(self, when):
        return str(int(self.epoch(when)))

    def saved(self):
        return json.loads((self.tmp / "codex-balance.json").read_text())

    def test_a_switch_to_a_workspace_without_credits_is_not_a_drain(self):
        # 2026-12-16: the "go" plan held $246.40; Codex was signed in to a "team" workspace with no credits.
        self.seed(limits(5.0, bal="246.4046325000"))
        (self.tmp / "codex-balance.json").write_text(json.dumps({"balance": 246.4046325, "tag": "?:go"}))
        env = dict(self.env, FAKE_CX_AFTER=json.dumps(limits(22.0, bal="0", plan="team", has=False)))
        res = [e for e in self.run_bridge("hi", "again", env=env) if e["type"] == "result"]
        self.assertFalse(self.stop.exists())
        self.assertFalse(any(r["is_error"] for r in res))
        self.assertEqual((self.saved()["balance"], self.saved()["tag"]), (0.0, "?:team"))

    def test_a_reading_from_another_plan_between_turns_is_a_new_baseline(self):
        (self.tmp / "codex-balance.json").write_text(json.dumps({"balance": 246.40, "tag": "?:go"}))
        self.seed(limits(5.0, bal="0", plan="team", has=False))
        res = [e for e in self.run_bridge("hi") if e["type"] == "result"]
        self.assertFalse(self.stop.exists() or res[0]["is_error"])
        self.assertEqual(self.saved()["tag"], "?:team")

    def test_another_account_on_the_same_plan_is_not_a_drain(self):
        self.sign_in_as("acct-old", when="2020-01-01T00:00:00Z")
        env = dict(self.env, FAKE_CX_AFTER=json.dumps(limits(5.0, bal="246.40")))
        self.run_bridge("hi", env=env)
        self.assertEqual(self.saved()["tag"], cb.tag({"plan_type": "go"}, self.lab("2020-01-01T00:00:00Z")))
        self.sign_in_as("acct-new", when="2020-01-02T00:00:00Z")
        env = dict(self.env, FAKE_CX_AFTER=json.dumps(limits(5.0, bal="10.00")))
        self.run_bridge("hi", env=env)
        self.assertFalse(self.stop.exists())
        self.assertNotIn("acct-new", (self.tmp / "codex-balance.json").read_text())    # auth.json contents never stored
        self.assertEqual((self.saved()["balance"], self.saved()["tag"]), (10.0, cb.tag({"plan_type": "go"}, self.lab("2020-01-02T00:00:00Z"))))

    def test_a_reading_older_than_the_sign_in_is_never_compared(self):
        self.seed(limits(5.0, bal="246.40"))                       # written before the sign-in below
        self.sign_in_as("acct-new", when="2099-01-01T00:00:00Z")
        (self.tmp / "codex-balance.json").write_text(json.dumps({"balance": 300.0, "tag": self.lab("2099-01-01T00:00:00Z") + ":go"}))
        res = [e for e in self.run_bridge("hi") if e["type"] == "result"]
        self.assertFalse(self.stop.exists() or res[0]["is_error"])

    def test_a_real_drain_on_the_same_account_and_plan_still_stops(self):
        self.sign_in_as("acct-1", when="2020-01-01T00:00:00Z")
        self.seed(limits(99.0, start_ago_s=43200 * 60 - 60, bal="246.40", plan="team"))
        (self.tmp / "codex-balance.json").write_text(json.dumps({"balance": 246.40, "tag": self.lab("2020-01-01T00:00:00Z") + ":team"}))
        cb_env = dict(self.env, FAKE_CX_AFTER=json.dumps(limits(5.0, bal="0", plan="team", has=False)))
        self.seed(limits(5.0, bal="246.40", plan="team"))
        res = [e for e in self.run_bridge("hi", "again", env=cb_env) if e["type"] == "result"]
        self.assertTrue(self.stop.exists())
        self.assertIn("CODEX STOPPED", res[0]["result"])
        self.assertIn("(team)", self.stop.read_text())
        self.assertTrue(res[1]["is_error"])

    def test_an_untagged_saved_balance_is_a_new_baseline(self):
        (self.tmp / "codex-balance.json").write_text(json.dumps({"balance": 0.0, "t": 1}))   # written before tags
        env = dict(self.env, FAKE_CX_AFTER=json.dumps(limits(5.0, bal="246.40")))
        self.run_bridge("hi", env=env)
        self.assertFalse(self.stop.exists())
        self.assertEqual(self.saved()["tag"], "?:go")

    def test_codex_limit_text_never_reads_as_the_claude_plan_spent(self):
        env = dict(self.env, FAKE_CX_FAIL="You've hit your usage limit. Upgrade to Plus.")
        res = [e for e in self.run_bridge("hi", env=env) if e["type"] == "result"]
        self.assertTrue(res[0]["is_error"])
        self.assertIn("Codex plan cap", res[0]["result"])
        self.assertFalse(ap.usage_limited(res[0]["result"], True, 1))
        self.assertFalse(ap.USAGE_LIMIT.search(cb.clean("limit reached; out of usage; rate_limit_error")))


if __name__ == "__main__":
    unittest.main()
