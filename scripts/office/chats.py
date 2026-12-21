"""Chats: every worker conversation as a list and a readable transcript (read-only), plus Ben's unread markers.

A worker's conversation is its headless `claude -p` session, a JSONL file under ~/.claude/projects/*/<session>.jsonl.
This module only reads those files. It never writes them, and it never sends anything: a reply goes through the
existing Office.message(), so the worker picks it up exactly as before.

Safety: text is cut to a size, and anything that looks like a secret is masked before it leaves the server.
"""
import json
import os
import re
import threading
import time
from pathlib import Path

SESSION_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
TAIL_BYTES = 2_000_000          # a long transcript is read from its end; earlier turns are loaded on request
MAX_TEXT = 6000                 # one message, characters
MAX_TOOL = 400                  # one tool call or result line, characters
SECRET = re.compile(
    r"(sk-ant-[A-Za-z0-9_\-]{10,}|sk-[A-Za-z0-9]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|xox[abprs]-[A-Za-z0-9\-]{10,}"
    r"|AKIA[0-9A-Z]{16}|Bearer\s+[A-Za-z0-9._\-]{20,}|X-Office-Token[:=]\s*\S+"
    r"|[sr]k_(?:live|test)_[A-Za-z0-9]{10,}|whsec_[A-Za-z0-9]{10,}|EAA[A-Za-z0-9]{40,}"
    r"|eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)"
    r"|api\.netlify\.com/build_hooks/\S+"
    r"|[A-Z][A-Z0-9_]*(?:SECRET|TOKEN|PASSWORD|API_KEY|PRIVATE_KEY)[A-Z0-9_]*\s*=\s*\S+"
    r"|(?:token|secret|password|api[_-]?key)[\"']?\s*[:=]\s*[\"']?[A-Za-z0-9_\-./+]{16,})", re.I)


def mask(text):
    return SECRET.sub("[hidden]", text or "")


def clip(text, n):
    text = text or ""
    return text if len(text) <= n else text[:n].rstrip() + " ..."


def find_session(projects, sid):
    """The JSONL file for a session id, or None. The id is validated first, so no path can come from the caller."""
    if not sid or not SESSION_ID.fullmatch(sid):
        return None
    for f in Path(projects).glob(f"*/{sid}.jsonl"):
        if f.is_file():
            return f
    return None


def _tool_line(block):
    inp = block.get("input") or {}
    detail = inp.get("command") or inp.get("file_path") or inp.get("path") or inp.get("pattern") \
        or inp.get("description") or inp.get("url") or inp.get("prompt") or ""
    return clip(mask(f"{block.get('name', 'tool')}: {detail}"), MAX_TOOL)


def _entries(d):
    """One JSONL record -> zero or more {who, kind, text}."""
    t = d.get("type")
    if t not in ("user", "assistant") or d.get("isSidechain"):
        return []
    msg = d.get("message") or {}
    content = msg.get("content")
    out = []
    if isinstance(content, str):
        who = "ben" if t == "user" else "worker"
        out.append({"who": who, "kind": "text", "text": clip(mask(content), MAX_TEXT)})
    elif isinstance(content, list):
        for b in content:
            if not isinstance(b, dict):
                continue
            bt = b.get("type")
            if bt == "text" and (b.get("text") or "").strip():
                out.append({"who": "ben" if t == "user" else "worker", "kind": "text",
                            "text": clip(mask(b["text"]), MAX_TEXT)})
            elif bt == "tool_use":
                out.append({"who": "worker", "kind": "tool", "text": _tool_line(b)})
            elif bt == "tool_result":
                c = b.get("content")
                if isinstance(c, list):
                    c = " ".join(x.get("text", "") for x in c if isinstance(x, dict))
                out.append({"who": "tool", "kind": "result", "text": clip(mask(str(c or "")), MAX_TOOL),
                            "error": bool(b.get("is_error"))})
    for e in out:
        e["t"] = d.get("timestamp")
    return out


def _is_prompt(e):
    """A user turn the office wrote (self-start, task, message) reads as Ben/office; tag the first line."""
    return e["who"] == "ben" and e["kind"] == "text"


def read_transcript(projects, sid, limit=80, before=None):
    """The last `limit` messages of a session (or the `limit` before index `before`). Returns
    {"messages": [...], "start": index of the first returned message, "total": count in the window, "more": bool}.
    Indexes count from the start of the part of the file that was read, which is stable between calls."""
    f = find_session(projects, sid)
    if not f:
        return {"messages": [], "start": 0, "total": 0, "more": False, "missing": True}
    size = f.stat().st_size
    with f.open("rb") as fh:
        if size > TAIL_BYTES:
            fh.seek(size - TAIL_BYTES)
            fh.readline()            # drop the partial first line
        raw = fh.read().decode("utf-8", "replace")
    msgs = []
    for line in raw.splitlines():
        try:
            d = json.loads(line)
        except ValueError:
            continue
        msgs.extend(_entries(d))
    total = len(msgs)
    end = total if before is None else max(0, min(int(before), total))
    start = max(0, end - max(1, min(int(limit), 300)))
    return {"messages": msgs[start:end], "start": start, "total": total, "more": start > 0 or size > TAIL_BYTES}


def search(projects, sessions, q, per=3, max_total=40):
    """Full-text search of the readable messages (not tool lines) of each worker's transcript.
    sessions: [(role id, name, session id)]. Case-insensitive; each hit is a short masked snippet around the match.
    Only the tail that read_transcript reads is searched, and the query is matched against masked text, so a secret
    can neither be found nor shown."""
    q = re.sub(r"\s+", " ", (q or "")).strip().lower()
    if len(q) < 3 or len(q) > 120:
        return {"hits": [], "short": True}
    hits = []
    for rid, name, sid in sessions:
        f = find_session(projects, sid)
        if not f:
            continue
        got = 0
        for i, m in reversed(list(enumerate(_all_messages(f)))):
            if m["kind"] != "text":
                continue
            low = m["text"].lower()
            at = low.find(q)
            if at < 0:
                continue
            a = max(0, at - 60)
            hits.append({"id": rid, "name": name, "who": m["who"], "t": m.get("t"), "index": i,
                         "snippet": ("... " if a else "") + clip(re.sub(r"\s+", " ", m["text"][a:a + 200]), 160),
                         "at": at - a + (4 if a else 0), "len": len(q)})
            got += 1
            if got >= per or len(hits) >= max_total:
                break
        if len(hits) >= max_total:
            break
    hits.sort(key=lambda h: h.get("t") or "", reverse=True)
    return {"hits": hits, "short": False}


def _all_messages(f):
    size = f.stat().st_size
    with f.open("rb") as fh:
        if size > TAIL_BYTES:
            fh.seek(size - TAIL_BYTES)
            fh.readline()
        raw = fh.read().decode("utf-8", "replace")
    msgs = []
    for line in raw.splitlines():
        try:
            d = json.loads(line)
        except ValueError:
            continue
        msgs.extend(_entries(d))
    return msgs


def last_activity(projects, sid):
    f = find_session(projects, sid)
    return f.stat().st_mtime if f else 0


def snippet(text, n=110):
    text = re.sub(r"\s+", " ", mask(text or "")).strip()
    return clip(text, n)


# ---- unread markers (Ben's own, kept on the Mac in chat_seen.json) ----

def load_seen(home):
    try:
        return json.loads((Path(home) / "chat_seen.json").read_text())
    except (OSError, ValueError):
        return {}


def mark_seen(home, rid, t=None):
    seen = load_seen(home)
    seen[rid] = float(t or time.time())
    tmp = Path(home) / f"chat_seen.json.{os.getpid()}.{threading.get_ident()}.tmp"
    tmp.write_text(json.dumps(seen))
    tmp.replace(Path(home) / "chat_seen.json")
    return seen


def build_list(workers, seen, projects):
    """workers: snapshot_worker() dicts. One row per worker conversation, waiting-on-Ben first, then newest."""
    rows = []
    for w in workers:
        res = w.get("last_result") or {}
        act = max(last_activity(projects, w.get("session")), float(res.get("t") or 0), float(w.get("started") or 0))
        text = snippet(res.get("text") or w.get("task") or "")
        if re.match(r"API Error\b|Unable to connect|Credit balance|Invalid API key", text or ""):
            text = "Could not reach the API on its last turn. Open the conversation for the error."
        state = ("waiting" if w.get("needs_ben") else "working" if w.get("started") or w.get("task")
                 else "held" if w.get("held") else "idle")
        if w.get("error") and state == "idle":
            state = "failed"
        rows.append({"id": w["id"], "name": w["name"], "title": w.get("title"), "room": w.get("room"),
                     "hue": w.get("hue"), "state": state, "status": w.get("status"), "label": w.get("label"),
                     "snippet": text, "t": act, "runs": w.get("runs"), "has_session": bool(w.get("session")),
                     "unread": act > float(seen.get(w["id"], 0)) and bool(res.get("text")),
                     "held": bool(w.get("held")), "needs": w.get("needs_ben")})
    order = {"waiting": 0, "failed": 1, "working": 2, "held": 3, "idle": 4}
    rows.sort(key=lambda r: (order.get(r["state"], 5), -r["t"]))
    return rows
