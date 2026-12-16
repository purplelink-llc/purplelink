#!/usr/bin/env python3
"""Run a Codex worker on Ben's ChatGPT plan behind the office's worker protocol.

The office drives every worker as `claude -p --input-format stream-json --output-format stream-json`: one JSON user
message per stdin line in, stream-json events out (system/init, assistant, result). This bridge speaks that protocol
and runs each message as one `codex exec --json` turn (`codex exec resume <thread>` after the first), so the office
treats a Codex role like any other: Done tray, manager review, daily cap.

Safety, all enforced here and not left to the model:
- ChatGPT sign-in only. `codex login status` must say ChatGPT; API keys are stripped from the environment. Otherwise
  the init event says apiKeySource "api-key" and the office holds the worker as not-plan.
- Plan pacing. Before each turn the newest Codex session file gives the plan window (used %, length, reset). A turn
  runs only while used % is under the even share of the window that has passed plus PACE_SLACK, and never at or
  over MAX_PCT, so the plan lasts to its reset and is never run past.
- No paid credits. The account also holds prepaid credits, which Codex may draw on once the plan is used up. If the
  credit balance ever drops across a turn, the bridge writes STOP_FILE and refuses every later turn until Ben deletes it.
  Each balance is tagged with the account and plan it was read under (auth.json account_id + rate_limits plan_type);
  readings under different tags are never compared, and a reading older than the last sign-in is not trusted. A
  switch of account or workspace therefore starts a new baseline instead of reading as a drain (2026-12-16: a move
  from the "go" plan with $246.40 of credits to a "team" workspace with none read as $246.40 spent).
- Sandbox. workspace-write in the worker's own office folder (its cwd): reads anywhere, writes only there and in /tmp,
  no network from the shell. No MCP servers. Codex's own tools (web search, image generation) stay on. A maker role
  (--write-dir) may also write in the office worktrees and their repos' .git, so it can commit on a branch; with no
  network it can never push, and the manager reviews the branch like any other.

Its error texts never contain the phrases the office reads as "the Claude plan is spent" (autopilot.USAGE_LIMIT), so
a Codex cap never pauses the Claude workers.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

DEFAULT_CODEX = "/Volumes/Extreme SSD/ChatGPT.app/Contents/Resources/codex"
CODEX_HOME = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
MAX_PCT = 95.0
PACE_SLACK = 10.0
STOP_NAME = "CODEX-STOP"


def out(e):
    sys.stdout.write(json.dumps(e) + "\n")
    sys.stdout.flush()


def clean(text):
    """Codex's own limit wording would read as a Claude plan limit in the office: name it as a Codex cap instead."""
    s = str(text or "")
    s = re.sub(r"usage limit|limit reached|hit your (?:\w+ )?limit|out of (?:extra )?usage|rate_limit_error",
               "Codex plan cap", s, flags=re.I)
    return s


def latest_limits(home=CODEX_HOME):
    """The newest rate_limits block Codex wrote in a session file, or None."""
    return latest_reading(home)[0]


def _when(e, fallback):
    ts = e.get("timestamp") if isinstance(e, dict) else None
    if isinstance(ts, str):
        try:
            return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
        except ValueError:
            pass
    return fallback


def latest_reading(home=CODEX_HOME):
    """-> (rate_limits, epoch seconds it was written) for the newest block in a session file, or (None, None)."""
    files = sorted((home / "sessions").glob("*/*/*/*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
    for p in files[:5]:
        try:
            text, mtime = p.read_text(errors="replace"), p.stat().st_mtime
        except OSError:
            continue
        for line in reversed(text.splitlines()):
            if '"rate_limits"' not in line:
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            rl = find_key(e, "rate_limits")
            if isinstance(rl, dict):
                return rl, _when(e, mtime)
    return None, None


def sign_in(home=CODEX_HOME):
    """-> (fingerprint of the account_id, epoch of the last sign-in or token refresh) from auth.json; (None, None) when unreadable.
    Only the account id is read, never a token."""
    try:
        a = json.loads((home / "auth.json").read_text())
    except (OSError, ValueError):
        return None, None
    raw = ((a.get("tokens") or {}).get("account_id")) if isinstance(a, dict) else None
    # Only a short fingerprint leaves this function: it is all the tag needs, and nothing from auth.json is stored.
    acct = hashlib.sha256(str(raw).encode()).hexdigest()[:12] if raw else None
    try:
        t = datetime.fromisoformat(str(a.get("last_refresh")).replace("Z", "+00:00")).timestamp()
    except ValueError:
        t = None
    return acct, t


def tag(rl, acct):
    """The account and plan a balance belongs to. Balances under different tags are never compared."""
    return "%s:%s" % (acct or "?", (rl or {}).get("plan_type") or "?")


def find_key(o, key):
    if isinstance(o, dict):
        if key in o:
            return o[key]
        for v in o.values():
            r = find_key(v, key)
            if r is not None:
                return r
    elif isinstance(o, list):
        for v in o:
            r = find_key(v, key)
            if r is not None:
                return r
    return None


def balance(rl):
    try:
        return float(((rl or {}).get("credits") or {}).get("balance"))
    except (TypeError, ValueError):
        return None


def allowed(rl, t=None, max_pct=MAX_PCT, slack=PACE_SLACK):
    """-> (ok, why). Paces the plan window evenly; unknown limits are allowed (the first turn has none to read)."""
    t = time.time() if t is None else t
    p = (rl or {}).get("primary") or {}
    if rl and rl.get("rate_limit_reached_type"):
        return False, f"Codex reports its plan cap reached ({rl['rate_limit_reached_type']})"
    used = p.get("used_percent")
    if used is None:
        return True, ""
    used = float(used)
    if used >= max_pct:
        return False, f"Codex plan at {used:.0f}% of its window, at or over the {max_pct:.0f}% stop"
    win, reset = p.get("window_minutes"), p.get("resets_at")
    if win and reset:
        start = float(reset) - float(win) * 60
        share = 100.0 * min(1.0, max(0.0, (t - start) / (float(win) * 60)))
        if used >= min(max_pct, share + slack):
            when = time.strftime("%b %d %H:%M", time.localtime(float(reset)))
            return False, (f"Codex plan pacing: {used:.0f}% used, {share:.0f}% of its window has passed "
                           f"(resets {when}); waiting so the plan lasts")
    return True, ""


def signed_in_with_chatgpt(codex, env):
    try:
        r = subprocess.run([codex, "login", "status"], capture_output=True, text=True, timeout=30, env=env)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return "chatgpt" in (r.stdout + r.stderr).lower()


def render_servers(roots):
    """The only MCP server a Codex worker gets: none, or the office render tool (render_mcp.py), which runs Blender
    and Godot outside the Codex sandbox (it blocks Metal) under its own seatbelt: no network, writes only in roots.
    Its tools are pre-approved; a headless turn has no one to approve them."""
    if not roots:
        return "{}"
    args = [str(Path(__file__).resolve().parent / "render_mcp.py")] + [x for r in roots for x in ("--root", r)]
    return ("{render={command=%s,args=%s,default_tools_approval_mode=\"approve\",tool_timeout_sec=1900}}"
            % (json.dumps(sys.executable), json.dumps(args)))


def summarize_item(it):
    """A finished Codex item -> a stream-json assistant event the office page can show, or None."""
    kind = it.get("type")
    if kind == "agent_message" and it.get("text"):
        return {"type": "assistant", "message": {"content": [{"type": "text", "text": it["text"]}]}}
    if kind == "command_execution":
        return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash",
                                                              "input": {"command": str(it.get("command"))[:400]}}]}}
    if kind == "web_search":
        return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "WebSearch",
                                                              "input": {"query": str(it.get("query"))[:200]}}]}}
    if kind == "mcp_tool_call":
        return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "mcp__%s__%s" % (
            it.get("server") or "codex", it.get("tool") or "tool"), "input": {}}]}}
    if kind == "file_change":
        return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Edit", "input": {}}]}}
    return None


class Bridge:
    def __init__(self, a):
        self.a, self.thread, self.inited = a, a.resume, False
        self.env = {k: v for k, v in os.environ.items() if k not in ("OPENAI_API_KEY", "CODEX_API_KEY")}
        self.stop_file = Path(a.stop_file)
        self.seen_file = self.stop_file.with_name("codex-balance.json")   # last balance seen, across processes
        self.on_plan = signed_in_with_chatgpt(a.codex, self.env)

    def init(self, tid):
        if self.inited:
            return
        self.inited = True
        out({"type": "system", "subtype": "init", "session_id": tid or "", "model": "codex:" + (self.a.model or "default"),
             "apiKeySource": "none" if self.on_plan else "api-key", "permissionMode": "codex-workspace-write",
             "tools": ["codex"], "mcp_servers": [{"name": "render", "status": "connected"}] if self.a.render_root else []})

    def seen(self):
        """-> (balance, tag) last saved by any turn; (None, None) when missing or saved before balances were tagged."""
        try:
            d = json.loads(self.seen_file.read_text())
            return float(d["balance"]), str(d["tag"])
        except (OSError, ValueError, KeyError, TypeError):
            return None, None

    def save_seen(self, b, t):
        try:
            self.seen_file.write_text(json.dumps({"balance": b, "tag": t, "t": int(time.time())}))
        except OSError:
            pass

    def stop(self, b0, b1, when, t):
        self.stop_file.write_text(f"{time.ctime()}: credit balance fell from {b0} to {b1} {when}, "
                                  f"same account and plan ({t.split(':')[-1]}).\n")

    def fail(self, text, t0):
        out({"type": "result", "subtype": "error_during_execution", "is_error": True, "result": clean(text),
             "session_id": self.thread or "", "num_turns": 2, "duration_ms": int((time.time() - t0) * 1000),
             "usage": {"output_tokens": 0}, "total_cost_usd": 0.0})

    def turn(self, text):
        t0 = time.time()
        if not self.on_plan:
            self.init(self.thread)       # the office reads apiKeySource and holds the worker
            return
        if self.stop_file.exists():
            self.init(self.thread)
            self.fail(f"Codex is stopped: {self.stop_file} exists (a turn drew on paid credits). Ben deletes it to "
                      "allow Codex again.", t0)
            return
        acct, signed_at = sign_in()
        before, before_at = latest_reading()
        # A reading written before the last sign-in may belong to another account: pace by it, never compare it.
        b_seen, t_seen = self.seen()
        same_acct = t_seen is None or t_seen.split(":")[0] == (acct or "?")
        trusted = before if (before is not None and same_acct
                             and (signed_at is None or (before_at or 0) >= signed_at)) else None
        t_before = tag(trusted, acct)
        if trusted is not None and balance(trusted) is not None:
            if b_seen is not None and t_seen == t_before and balance(trusted) < b_seen - 1e-9:
                self.stop(b_seen, balance(trusted), "between turns", t_before)
            elif t_seen != t_before:
                self.save_seen(balance(trusted), t_before)        # new account or plan: a new baseline, not a drain
                b_seen, t_seen = balance(trusted), t_before
        if self.stop_file.exists():
            self.init(self.thread)
            self.fail(f"Codex is stopped: {self.stop_file} exists (paid credits were drawn). Ben deletes it to "
                      "allow Codex again.", t0)
            return
        ok, why = allowed(before, max_pct=self.a.max_pct)
        if not ok:
            self.init(self.thread)
            self.fail(why + ". WAITING: the Codex plan window", t0)
            return
        cfg = ["-c", "mcp_servers=" + render_servers(self.a.render_root), "-c", 'sandbox_mode="workspace-write"',
               "-c", "sandbox_workspace_write.network_access=false"]
        if self.a.write_dir:           # a maker role: office worktrees and their repos' .git, so it can branch
            cfg += ["-c", "sandbox_workspace_write.writable_roots=" + json.dumps(self.a.write_dir)]
        model = ["-m", self.a.model] if self.a.model else []
        if self.thread:
            cmd = [self.a.codex, "exec", "resume", self.thread, "--json", "--skip-git-repo-check", *cfg, *model, text]
        else:
            prompt = (Path(self.a.system_file).read_text() if self.a.system_file else "") + "\n\n---\n\n" + text
            cmd = [self.a.codex, "exec", "--json", "--skip-git-repo-check", *cfg, *model, prompt]
        try:
            p = subprocess.Popen(cmd, cwd=self.a.cwd, env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, text=True, bufsize=1)
        except OSError as ex:
            self.init(self.thread)
            self.fail(f"could not start codex: {ex}", t0)
            return
        last, items, done, err, usage = "", 0, False, None, {}
        for line in p.stdout:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            typ = e.get("type")
            if typ == "thread.started":
                self.thread = e.get("thread_id") or self.thread
                self.init(self.thread)
            elif typ == "item.completed":
                it = e.get("item") or {}
                items += 1
                if it.get("type") == "agent_message":
                    last = it.get("text") or last
                ev = summarize_item(it)
                if ev:
                    self.init(self.thread)
                    out(ev)
            elif typ == "turn.completed":
                done, usage = True, e.get("usage") or {}
            elif typ in ("turn.failed", "error"):
                err = (e.get("error") or {}).get("message") if isinstance(e.get("error"), dict) else e.get("message")
                err = err or json.dumps(e)[:300]
        p.wait()
        self.init(self.thread)
        acct1, _ = sign_in()
        after, after_at = latest_reading()
        # Fresh means this turn wrote it: newer than the pre-turn reading and the sign-in, and the account unchanged.
        fresh = (after is not None and after_at is not None and after_at >= t0 - 1 and acct1 == acct
                 and (before_at is None or after_at > before_at) and (signed_at is None or after_at >= signed_at))
        # Compare only a reading this turn wrote with the last balance under the same account and plan.
        b1, t1 = (balance(after), tag(after, acct1)) if fresh else (None, None)
        b0 = balance(trusted) if (trusted is not None and balance(trusted) is not None and t_before == t1) else (
            b_seen if t_seen == t1 else None)
        if b0 is not None and b1 is not None and b1 < b0 - 1e-9:
            self.stop(b0, b1, "during a turn", t1)
            last = (last + f"\n\nCODEX STOPPED: the prepaid credit balance fell from {b0:.2f} to {b1:.2f} during this "
                    "turn, so Codex is stopped until Ben deletes " + str(self.stop_file) + ".")
        if b1 is not None:
            self.save_seen(b1, t1)
        if not done:
            self.fail(err or f"codex exited (code {p.returncode}) without finishing the turn", t0)
            return
        out({"type": "result", "subtype": "success", "is_error": False, "result": clean(last),
             "session_id": self.thread or "", "num_turns": max(2, items), "duration_ms": int((time.time() - t0) * 1000),
             "usage": {"output_tokens": usage.get("output_tokens") or 0}, "total_cost_usd": 0.0})

    def run(self):
        for line in sys.stdin:
            try:
                m = json.loads(line)
            except ValueError:
                continue
            c = (m.get("message") or {}).get("content")
            if isinstance(c, list):
                c = "\n".join(x.get("text", "") for x in c if isinstance(x, dict))
            if str(c or "").strip():
                self.turn(str(c))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--codex", default=os.environ.get("OFFICE_CODEX", DEFAULT_CODEX))
    ap.add_argument("--cwd", required=True)
    ap.add_argument("--system-file")
    ap.add_argument("--resume")
    ap.add_argument("--model")
    ap.add_argument("--max-pct", type=float, default=MAX_PCT)
    ap.add_argument("--stop-file", required=True)
    ap.add_argument("--write-dir", action="append", default=[])
    ap.add_argument("--render-root", action="append", default=[])
    Bridge(ap.parse_args(argv)).run()


if __name__ == "__main__":
    main()
