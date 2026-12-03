"""One request to one ModernTex instance over its MCP socket, addressed by pid (never by routing).

    python3 -I moderntex_mcp.py <pid> compile
    python3 -I moderntex_mcp.py <pid> edit <path> <old text> <new text>

The app writes /private/tmp/moderntex-<uid>/<pid>.json with its socket path. Requests and replies are one JSON line
each (MCPWire.Request / MCPWire.Response in ModernTexCore/MCPProtocol.swift). edit reads the file first for its
revision. Prints the reply text; exits 1 when the app answers with an error.
"""
import json
import os
import socket
import sys

pid, tool = sys.argv[1], sys.argv[2]
info_path = f"/private/tmp/moderntex-{os.getuid()}/{pid}.json"
for _ in range(50):
    if os.path.exists(info_path):
        break
    import time
    time.sleep(0.2)
info = json.load(open(info_path))
if str(info["pid"]) != pid:
    sys.exit(f"{info_path} names pid {info['pid']}, not {pid}")


def call(req_id, name, args):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(150)
    s.connect(info["socketPath"])
    s.sendall((json.dumps({"id": req_id, "tool": name, "arguments": args}) + "\n").encode())
    buf = b""
    while b"\n" not in buf:
        chunk = s.recv(65536)
        if not chunk:
            break
        buf += chunk
    s.close()
    return json.loads(buf.split(b"\n", 1)[0])


if tool == "compile":
    reply = call(1, "compile", {})
elif tool == "edit":
    path, old, new = sys.argv[3], sys.argv[4], sys.argv[5]
    read = call(1, "read_file", {"path": path})
    revision = next((line.split(": ", 1)[1] for line in read["text"].splitlines() if line.startswith("revision: ")), None)
    if revision is None:
        sys.exit("no revision in read_file reply: " + read["text"][:300])
    reply = call(2, "edit_file", {"path": path, "old_text": old, "new_text": new,
                                  "expected_revision": int(revision) if revision.isdigit() else revision})
else:
    sys.exit("tool must be compile or edit")
print(reply["text"])
sys.exit(1 if reply["isError"] else 0)
