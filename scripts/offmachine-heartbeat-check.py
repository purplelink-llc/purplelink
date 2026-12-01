#!/usr/bin/env python3
"""Off-machine check that the Mac (and its output watch) is still alive (2026-12-01).

The output watch on the Mac (scripts/output-watch.py, every 4 h) posts "hb <iso time>" to a private ntfy topic. This
script runs in GitHub Actions (.github/workflows/heartbeat.yml), reads that topic's 12 h message cache, and pushes an
alert to the normal alert topic when no heartbeat arrived for over MAX_GAP_H hours. It records "alerted" / "recovered"
markers in the heartbeat topic itself, so it needs no other state.

Env: NTFY_TOPIC (alert topic), NTFY_HEARTBEAT_TOPIC, optional NTFY_SERVER, optional HB_TEST=1 (send a test push).
Never print either topic: the repo is public and so are its Actions logs.
Exit 0 ok/quiet/alerted/recovered, 2 when the poll or a push failed.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.request

MAX_GAP_H = 10  # watch runs every 4 h, so this is two missed runs plus slack


def decide(msgs: list[dict], now: float) -> str:
    """Return ok | alert | quiet | recovered from the cached heartbeat-topic messages."""
    def times(prefix):
        return [m["time"] for m in msgs if m.get("event", "message") == "message"
                and str(m.get("message", "")).startswith(prefix)]
    last_hb = max(times("hb"), default=None)
    last_alert = max(times("alerted"), default=None)
    recovered = times("recovered")
    if last_hb is None or now - last_hb > MAX_GAP_H * 3600:
        return "quiet" if last_alert is not None else "alert"
    if last_alert is not None and last_hb > last_alert and not any(r > last_alert for r in recovered):
        return "recovered"
    return "ok"


def parse_ndjson(raw: bytes) -> list[dict]:
    out = []
    for line in raw.decode("utf-8", "replace").splitlines():
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


def _post(url: str, body: str, headers: dict | None = None) -> None:
    req = urllib.request.Request(url, data=body.encode(), method="POST", headers=headers or {})
    urllib.request.urlopen(req, timeout=20).read()


def main(fetch=None, post=None, env=None, now=None) -> int:
    env = os.environ if env is None else env
    server = env.get("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
    alert_topic, hb_topic = env.get("NTFY_TOPIC", "").strip(), env.get("NTFY_HEARTBEAT_TOPIC", "").strip()
    if not alert_topic or not hb_topic:
        print("missing NTFY_TOPIC or NTFY_HEARTBEAT_TOPIC secret")
        return 2
    fetch = fetch or (lambda url: urllib.request.urlopen(url, timeout=20).read())
    post = post or _post
    now = time.time() if now is None else now
    alert_url, hb_url = f"{server}/{alert_topic}", f"{server}/{hb_topic}"
    try:
        if env.get("HB_TEST") == "1":
            post(alert_url, "Test from the off-machine heartbeat check. Nothing is wrong.",
                 {"Title": "Purplelink: heartbeat test", "Tags": "white_check_mark"})
            print("test push sent")
        msgs = parse_ndjson(fetch(f"{hb_url}/json?poll=1&since=all"))
        state = decide(msgs, now)
        hb = [m["time"] for m in msgs if str(m.get("message", "")).startswith("hb")]
        age = f"{(now - max(hb)) / 3600:.1f} h" if hb else "none in the 12 h cache"
        print(f"state={state} last heartbeat age={age}")
        if state == "alert":
            post(alert_url, f"No heartbeat from the Mac for over {MAX_GAP_H} h (last: {age}). The output watch cannot "
                 "alert while it is down. Check power, sleep, login and network.",
                 {"Title": "Purplelink: Mac is silent", "Priority": "high", "Tags": "rotating_light"})
            post(hb_url, f"alerted {int(now)}")
        elif state == "recovered":
            post(alert_url, f"Heartbeat is back (last {age} ago).", {"Title": "Purplelink: Mac back", "Tags": "ok"})
            post(hb_url, f"recovered {int(now)}")
    except Exception as e:  # topic URLs are never in the message: urllib errors carry only status text
        print(f"heartbeat check failed: {type(e).__name__}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
