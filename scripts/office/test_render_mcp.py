"""Tests for render_mcp.py, the office render tool. A fake blender stands in for the real one."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


def rpc(roots, *calls, blender="/bin/false"):
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}]
    msgs += [{"jsonrpc": "2.0", "id": 10 + i, "method": "tools/call", "params": {"name": n, "arguments": a}}
             for i, (n, a) in enumerate(calls)]
    args = [x for r in roots for x in ("--root", r)]
    r = subprocess.run([sys.executable, str(HERE / "render_mcp.py"), *args, "--blender", blender],
                       input="".join(json.dumps(m) + "\n" for m in msgs), capture_output=True, text=True, timeout=60)
    return {m["id"]: m for m in map(json.loads, r.stdout.splitlines())}


class RenderTool(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.root = self.tmp / "nova"
        self.root.mkdir()
        self.script = self.root / "scene.py"
        self.script.write_text("# scene\n")

    def test_lists_its_two_tools(self):
        out = rpc([str(self.root)])
        self.assertEqual([t["name"] for t in out[2]["result"]["tools"]], ["blender_run", "godot_run"])
        self.assertEqual(out[1]["result"]["serverInfo"]["name"], "office-render")

    def test_refuses_scripts_outside_its_roots(self):
        outside = self.tmp / "x.py"
        outside.write_text("")
        link = self.root / "link.py"
        link.symlink_to(outside)                      # a symlink out of the root is refused too
        out = rpc([str(self.root)], ("blender_run", {"script": str(outside)}), ("blender_run", {"script": str(link)}),
                  ("blender_run", {"script": "scene.py"}), ("godot_run", {"project": str(self.root)}))
        for i in (10, 11, 12, 13):
            self.assertTrue(out[i]["result"]["isError"], out[i])
            self.assertIn("error", json.loads(out[i]["result"]["content"][0]["text"]))

    @unittest.skipUnless(sys.platform == "darwin" and os.path.exists("/usr/bin/sandbox-exec"), "macOS seatbelt")
    def test_runs_in_the_seatbelt_and_reports_new_files(self):
        fake = self.tmp / "blender"
        fake.write_text("#!/bin/sh\nset -u\necho rendered > \"$(dirname \"$4\")/out.png\"\n"
                        "echo leak > \"$HOME/.render-mcp-escape-test\" 2>/dev/null && echo ESCAPED\n"
                        "/usr/bin/curl -s -m 3 https://example.com >/dev/null 2>&1 && echo NETWORK\necho done\n")
        fake.chmod(0o755)
        out = rpc([str(self.root)], ("blender_run", {"script": str(self.script), "timeout": 30}), blender=str(fake))
        r = json.loads(out[10]["result"]["content"][0]["text"])
        self.assertEqual(r["exit_code"], 0, r)
        self.assertEqual([Path(f).name for f in r["files"]], ["out.png"])
        self.assertIn("done", r["output_tail"])
        self.assertNotIn("ESCAPED", r["output_tail"])
        self.assertNotIn("NETWORK", r["output_tail"])
        self.assertFalse(Path(os.path.expanduser("~/.render-mcp-escape-test")).exists())


if __name__ == "__main__":
    unittest.main()
