#!/usr/bin/env python3
"""Office render tool: a tiny stdio MCP server that runs Blender or Godot headless
outside the Codex sandbox (which blocks Metal) but inside a macOS seatbelt profile:
no network, writes only under the allowed roots, temp dirs and caches.

Usage: render_mcp.py --root DIR [--root DIR ...] [--blender PATH] [--godot PATH]
Script paths must resolve under a root. Output files land next to the script."""
import argparse, json, os, subprocess, sys, tempfile, time

PROFILE = """(version 1)
(allow default)
(deny network*)
(deny file-write*)
(allow file-write* %s (subpath "/private/var/folders") (subpath "/private/tmp") (subpath (param "CACHE")) (literal "/dev/null") (literal "/dev/dtracehelper"))
"""

TOOLS = [
    {"name": "blender_run",
     "description": "Run a Blender Python script headless (blender -b --factory-startup --python SCRIPT -- ARGS) with the GPU allowed, "
                    "network blocked and writes limited to your folders. Use it for every render and every .blend/.stl export. "
                    "Returns the exit code, the last lines of output and the files the run created or changed.",
     "inputSchema": {"type": "object", "properties": {
         "script": {"type": "string", "description": "Absolute path of the .py script, inside your folder or your worktree."},
         "args": {"type": "array", "items": {"type": "string"}, "description": "Arguments after --, read from sys.argv."},
         "timeout": {"type": "integer", "description": "Seconds, default 600, max 1800."}},
         "required": ["script"]}},
    {"name": "godot_run",
     "description": "Run Godot headless in a project folder (godot --headless --path PROJECT ARGS), network blocked, writes limited "
                    "to your folders. Use it for RubbleFront prototype checks and scripted screenshots.",
     "inputSchema": {"type": "object", "properties": {
         "project": {"type": "string", "description": "Absolute path of the Godot project folder (has project.godot)."},
         "args": {"type": "array", "items": {"type": "string"}},
         "timeout": {"type": "integer", "description": "Seconds, default 300, max 1800."}},
         "required": ["project"]}},
]


def under(path, roots):
    p = os.path.realpath(path)
    return any(p == r or p.startswith(r + os.sep) for r in roots)


def snapshot(d):
    out = {}
    for base, dirs, files in os.walk(d):
        dirs[:] = [x for x in dirs if not x.startswith(".")]
        for f in files:
            fp = os.path.join(base, f)
            try:
                out[fp] = os.stat(fp).st_mtime
            except OSError:
                pass
        if len(out) > 5000:
            break
    return out


def run(cmd, cwd, roots, timeout):
    allow = " ".join('(subpath "%s")' % r.replace('"', '') for r in roots)
    with tempfile.NamedTemporaryFile("w", suffix=".sb", delete=False) as f:
        f.write(PROFILE % allow)
        prof = f.name
    cache = os.path.realpath(os.path.expanduser("~/Library/Caches"))
    before = snapshot(cwd)
    t0 = time.time()
    try:
        p = subprocess.run(["/usr/bin/sandbox-exec", "-D", "CACHE=" + cache, "-f", prof] + cmd, cwd=cwd,
                           capture_output=True, text=True, timeout=timeout,
                           env={k: v for k, v in os.environ.items() if not k.endswith("API_KEY")})
        code, out = p.returncode, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired as e:
        code, out = -1, "TIMEOUT after %ss\n" % timeout + ((e.stdout or b"").decode("utf8", "replace") if isinstance(e.stdout, bytes) else (e.stdout or ""))
    finally:
        os.unlink(prof)
    after = snapshot(cwd)
    changed = sorted(k for k, v in after.items() if before.get(k) != v)
    lines = out.strip().splitlines()
    return {"exit_code": code, "seconds": round(time.time() - t0, 1),
            "files": changed[:50], "output_tail": "\n".join(lines[-40:])}


def call(name, a, cfg):
    roots = cfg.roots
    timeout = max(10, min(int(a.get("timeout") or (600 if name == "blender_run" else 300)), 1800))
    args = [str(x) for x in (a.get("args") or [])]
    if name == "blender_run":
        s = a.get("script") or ""
        if not (os.path.isabs(s) and os.path.isfile(s) and under(s, roots)):
            return {"error": "script must be an existing absolute path inside: " + ", ".join(roots)}
        s = os.path.realpath(s)
        return run([cfg.blender, "-b", "--factory-startup", "--python", s, "--"] + args, os.path.dirname(s), roots, timeout)
    if name == "godot_run":
        d = a.get("project") or ""
        if not (os.path.isabs(d) and os.path.isfile(os.path.join(d, "project.godot")) and under(d, roots)):
            return {"error": "project must be a Godot folder inside: " + ", ".join(roots)}
        d = os.path.realpath(d)
        return run([cfg.godot, "--headless", "--path", d] + args, d, roots, timeout)
    return {"error": "unknown tool " + name}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", action="append", default=[])
    ap.add_argument("--blender", default="/opt/homebrew/bin/blender")
    ap.add_argument("--godot", default="/Applications/Godot.app/Contents/MacOS/Godot")
    cfg = ap.parse_args()
    cfg.roots = [os.path.realpath(os.path.expanduser(r)) for r in cfg.root if r]
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            m = json.loads(line)
        except ValueError:
            continue
        mid, meth = m.get("id"), m.get("method")
        if mid is None:
            continue
        if meth == "initialize":
            res = {"protocolVersion": (m.get("params") or {}).get("protocolVersion", "2025-06-18"),
                   "capabilities": {"tools": {}}, "serverInfo": {"name": "office-render", "version": "1"}}
        elif meth == "tools/list":
            res = {"tools": TOOLS}
        elif meth == "tools/call":
            p = m.get("params") or {}
            r = call(p.get("name"), p.get("arguments") or {}, cfg)
            res = {"content": [{"type": "text", "text": json.dumps(r, indent=1)}], "isError": "error" in r or r.get("exit_code") not in (0, None)}
        elif meth == "ping":
            res = {}
        else:
            sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "no method"}}) + "\n")
            sys.stdout.flush()
            continue
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid, "result": res}) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
