#!/usr/bin/env python3
"""MCP server (stdio) for the Office: lets the orchestrator session hire, brief, steer and stop worker agents.

A thin client: the workers live in the office daemon (office.py serve), which outlives any one chat. This server
starts the daemon when it is not running. It has no approve tool on purpose: only Ben approves (queue items, Done
tray, proposals), on the office page.
Stdlib only; newline-delimited JSON-RPC 2.0.
"""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = Path(os.environ.get("OFFICE_HOME", Path.home() / ".purplelink" / "office"))
PORT = int(os.environ.get("OFFICE_PORT", "8765"))
ROLE = {"type": "string", "description": "Role id (office_status lists them)"}
ITEM = {"type": "string", "description": "Backlog item id (office_backlog_list shows them)"}
BL = {"type": "string", "description": "Role id, or project:<id> for a project's shared backlog (any member may take "
                                       "its top item; office_status lists projects)"}

TOOLS = [
    {"name": "office_open", "description": "Start the office if needed and return the page URL (open it with the "
     "browser pane's preview_start url).", "inputSchema": {"type": "object", "properties": {}}},
    {"name": "office_status", "description": "Every worker: status, pose, current task, inbox, last result, "
     "scheduled shift, pending queue items. Also running/cap and whether the office is paused.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "office_assign", "description": "Give a worker a task. It starts now if a slot is free (cap 2), else "
     "waits in its inbox. Write the task as a complete brief: goal, files or area, what done looks like.",
     "inputSchema": {"type": "object", "properties": {"role": ROLE, "task": {"type": "string"}},
                     "required": ["role", "task"]}},
    {"name": "office_message", "description": "Steer a worker. Delivered mid-task if it is running; otherwise "
     "queued as its next task (resuming its session). Use it to answer a worker's NEEDS BEN question only when "
     "quoting Ben's own words.",
     "inputSchema": {"type": "object", "properties": {"role": ROLE, "text": {"type": "string"}},
                     "required": ["role", "text"]}},
    {"name": "office_events", "description": "A worker's recent live events: thoughts, tool calls, results.",
     "inputSchema": {"type": "object", "properties": {"role": ROLE, "n": {"type": "integer", "default": 30}},
                     "required": ["role"]}},
    {"name": "office_hold", "description": "Hold (on=true) or release (on=false) a worker: a held worker finishes "
     "nothing new from its inbox.", "inputSchema": {"type": "object", "properties": {
         "role": ROLE, "on": {"type": "boolean", "default": True}}, "required": ["role"]}},
    {"name": "office_backlog_list", "description": "A worker's ranked backlog (top runs first when a desk is free and "
     "the weekly plan usage is under the limit), or every backlog when role is left out.",
     "inputSchema": {"type": "object", "properties": {"role": BL}}},
    {"name": "office_backlog_add", "description": "Add a task to a worker's backlog (bottom, or top=true). Backlog "
     "work is self-started: it stops when plan usage passes the limit. For work that must run now, use office_assign.",
     "inputSchema": {"type": "object", "properties": {"role": BL, "task": {"type": "string"},
                                                      "top": {"type": "boolean", "default": False}},
                     "required": ["role", "task"]}},
    {"name": "office_backlog_remove", "description": "Remove one item from a worker's backlog.",
     "inputSchema": {"type": "object", "properties": {"role": BL, "id": ITEM}, "required": ["role", "id"]}},
    {"name": "office_backlog_move", "description": "Re-rank a backlog item: to = top, up, down or bottom.",
     "inputSchema": {"type": "object", "properties": {"role": BL, "id": ITEM, "to": {
         "type": "string", "enum": ["top", "up", "down", "bottom"]}}, "required": ["role", "id", "to"]}},
    {"name": "office_done", "description": "The Done tray: finished tasks with result, origin, branch and PR state, "
     "newest first. Approve, Reject and Follow-up happen on the page.",
     "inputSchema": {"type": "object", "properties": {"n": {"type": "integer", "default": 15}}}},
    {"name": "office_proposals", "description": "Pending worker proposals (ideas outside their role). Only Ben "
     "approves them, on the page.", "inputSchema": {"type": "object", "properties": {}}},
    {"name": "office_digest", "description": "The latest morning digest (written at 08:00): what ran overnight, what "
     "waits on Ben, plan usage. With hourly: true, the stored hourly digests instead (newest first; never pushed): "
     "what finished, PRs, asks and how they were settled, permission decisions, errors and holds.",
     "inputSchema": {"type": "object", "properties": {
         "hourly": {"type": "boolean", "description": "Read the hourly digests instead of the morning one."},
         "since": {"type": "string", "description": "Only hours after this: YYYY-MM-DD or YYYY-MM-DDTHH (local)."},
         "limit": {"type": "integer", "description": "Most hours to return (default 24)."}}}},
    {"name": "office_stop", "description": "Stop a running worker now (kills its process; it is put on hold; its "
     "session can resume later).", "inputSchema": {"type": "object", "properties": {"role": ROLE},
                                                   "required": ["role"]}},
]


def token_info():
    try:
        return json.loads((HOME / "token").read_text())
    except (OSError, ValueError):
        return None


def healthy(port):
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1.5)
        return True
    except (urllib.error.URLError, OSError):
        return False


def ensure_daemon():
    info = token_info()
    if info and healthy(info["port"]):
        return info
    HOME.mkdir(parents=True, exist_ok=True)
    log = open(HOME / "daemon.log", "a")
    subprocess.Popen([sys.executable, str(HERE / "office.py"), "serve", "--port", str(PORT)], stdout=log,
                     stderr=log, stdin=subprocess.DEVNULL, start_new_session=True, cwd=str(HERE))
    for _ in range(40):
        time.sleep(0.25)
        info = token_info()
        if info and info.get("port") == PORT and healthy(PORT):
            return info
    raise RuntimeError(f"office did not start; see {HOME / 'daemon.log'}")


def api(method, path, body=None):
    info = ensure_daemon()
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"http://127.0.0.1:{info['port']}{path}", data=data, method=method,
                                 headers={"X-Office-Token": info["token"], "Content-Type": "application/json"})
    try:
        return json.loads(urllib.request.urlopen(req, timeout=15).read())
    except urllib.error.HTTPError as ex:
        return {"error": json.loads(ex.read() or b"{}").get("error", str(ex))}


def brief_state(st):
    lines = [f"{st['running']}/{st['cap']} working" + (" (PAUSED)" if st["paused"] else "")
             + f", queue {st['queue_total']} pending ({len(st['unassigned_queue'])} unassigned)"]
    u, g = st.get("usage") or {}, st.get("gate") or {}
    if u:
        lines.append(f"Plan this week: {'?' if u.get('pct') is None else round(u['pct'])}% of {u['limit']}% limit; "
                     + ("self-started work running" if g.get("open") else f"self-started work stopped: {g.get('why')}")
                     + f"; {len(st.get('proposals') or [])} proposals, "
                     f"{sum(1 for d in st.get('done') or [] if d['status'] == 'new')} new in Done")
    for w in st["workers"]:
        s = f"- {w['name']} ({w['id']}, {w['title']}): {w['status']}, {w['label']}"
        if w["task"]:
            s += f"; task: {w['task'][:160]}"
        if w["inbox"]:
            s += f"; inbox {len(w['inbox'])}"
        if w["needs_ben"]:
            s += f"; NEEDS BEN: {w['needs_ben']}"
        if w["last_result"] and not w["task"]:
            s += f"; last: {w['last_result']['text'][:200]!r}"
        sh = w.get("shift") or {}
        if sh.get("active"):
            s += f"; on shift: {sh['active']['title']}"
        if w["queue"]:
            s += f"; {len(w['queue'])} queue items"
        if w.get("backlog"):
            s += f"; backlog {len(w['backlog'])}"
        if w.get("partners"):
            s += f"; partners {', '.join(w['partners'])}"
        lines.append(s)
    for p in st.get("projects") or []:
        lines.append(f"Project {p['id']} ({p['name']}): members {', '.join(p['members'])}; backlog {p['backlog']}")
    for x in st.get("links") or []:
        lines.append(f"{x['kind'].upper()} {x['from']} -> {x['to']}: {x['state']}; {x['text'][:160]}")
    return "\n".join(lines)


def call(name, a):
    if name == "office_open":
        info = ensure_daemon()
        return f"Office running at http://127.0.0.1:{info['port']}/ (open it in the browser pane)."
    if name == "office_status":
        return brief_state(api("GET", "/api/state"))
    if name == "office_assign":
        return json.dumps(api("POST", "/api/assign", {"role": a.get("role"), "task": a.get("task")}))[:1500]
    if name == "office_message":
        return json.dumps(api("POST", "/api/message", {"role": a.get("role"), "text": a.get("text")}))
    if name == "office_events":
        d = api("GET", f"/api/events/{a.get('role')}?n={int(a.get('n') or 30)}")
        if "error" in d:
            return json.dumps(d)
        out = [f"{d['name']}: {d['status']}, {d['label']}" + (f"; task: {d['task']}" if d["task"] else "")]
        for e in d.get("events", []):
            out.append(f"[{time.strftime('%H:%M:%S', time.localtime(e['t']))}] {e['kind']}"
                       + (f" {e['tool']}" if e.get("tool") else "") + f": {e.get('text', '')[:400]}")
        return "\n".join(out)
    if name == "office_hold":
        return json.dumps(api("POST", "/api/hold", {"role": a.get("role"), "on": a.get("on", True)}))
    if name == "office_stop":
        return json.dumps(api("POST", "/api/stop", {"role": a.get("role")}))
    if name == "office_backlog_list":
        if a.get("role"):
            d = api("GET", f"/api/backlog/{a['role']}")
            if "error" in d:
                return json.dumps(d)
            d = {a["role"]: d["items"]}
        else:
            d = api("GET", "/api/backlogs")
            if "error" in d:
                return json.dumps(d)
        out = []
        for rid, items in d.items():
            if items or a.get("role"):
                out.append(f"{rid}: {len(items)} item(s)")
                out += [f"  {k + 1}. [{it['id']}] ({it.get('src')}) {it['text'][:300]}" for k, it in enumerate(items)]
        return "\n".join(out) or "Every backlog is empty."
    if name == "office_backlog_add":
        return json.dumps(api("POST", "/api/backlog/add", {"role": a.get("role"), "task": a.get("task"),
                                                           "top": bool(a.get("top"))}))
    if name == "office_backlog_remove":
        return json.dumps(api("POST", "/api/backlog/remove", {"role": a.get("role"), "id": a.get("id")}))
    if name == "office_backlog_move":
        return json.dumps(api("POST", "/api/backlog/move", {"role": a.get("role"), "id": a.get("id"),
                                                            "to": a.get("to")}))
    if name == "office_done":
        d = api("GET", "/api/done")
        if "error" in d:
            return json.dumps(d)
        out = []
        for x in d["done"][: int(a.get("n") or 15)]:
            out.append(f"[{x['id']}] {time.strftime('%m-%d %H:%M', time.localtime(x['t']))} {x['role']} "
                       f"({x['origin']}, {x['status']}): {x['task'][:160]} -> {x['text'][:300]}"
                       + (f" | branch {x['branch']}" if x.get("branch") else "")
                       + (f" | manager: {x['manager']}" if x.get("manager") else "")
                       + (f" | PR {x['pr']['url']}" if x.get("pr") else ""))
        return "\n".join(out) or "The Done tray is empty."
    if name == "office_proposals":
        d = api("GET", "/api/proposals")
        if "error" in d:
            return json.dumps(d)
        return "\n".join(f"[{p['id']}] {p['from_role']} -> {p['role']}: {p['title']} :: {p['text'][:400]}"
                         for p in d["proposals"]) or "No pending proposals."
    if name == "office_digest" and a.get("hourly"):
        qs = {"limit": str(int(a.get("limit") or 24))}
        if a.get("since"):
            qs["since"] = str(a["since"])
        hours = api("GET", "/api/digest/hours?" + urllib.parse.urlencode(qs)).get("hours") or []
        if not hours:
            return "No hourly digests stored for that range."
        out = []
        for h in hours:
            out.append(f"## {h['date']} {h['hour']:02d}:00 ({h['runs']} runs)")
            for s in h["sections"]:
                out += [f"{s['title']}:"] + [f"- {(ln.get('role') + ': ') if ln.get('role') else ''}{ln['text']}"
                                             + (f" ({ln['url']})" if ln.get('url') else "") for ln in s["lines"]]
        return "\n".join(out)
    if name == "office_digest":
        d = api("GET", "/api/digest")
        return d.get("text") or json.dumps(d)
    raise ValueError(f"unknown tool {name}")


def handle(msg):
    mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": mid, "result": {
            "protocolVersion": params.get("protocolVersion", "2025-06-18"),
            "capabilities": {"tools": {}}, "serverInfo": {"name": "office", "version": "0.1.0"},
            "instructions": "Purplelink's office: standing worker agents (website, support, security, appdev) on "
                            "Ben's plan. Use office_open first, then office_status. Approvals happen only on the "
                            "office page, by Ben."}}
    if method == "ping":
        return {"jsonrpc": "2.0", "id": mid, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        try:
            text = call(params.get("name"), params.get("arguments") or {})
            return {"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": text}]}}
        except Exception as ex:
            return {"jsonrpc": "2.0", "id": mid, "result": {
                "content": [{"type": "text", "text": f"error: {ex}"}], "isError": True}}
    if mid is None:
        return None   # notification
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"no method {method}"}}


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        out = handle(msg)
        if out is not None:
            sys.stdout.write(json.dumps(out) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
