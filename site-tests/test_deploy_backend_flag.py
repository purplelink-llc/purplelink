"""scripts/deploy.sh --backend: Modal only (app.py plus both MCP apps), never Netlify, and only from a clean tree whose
HEAD contains origin/main. Every test runs the real script inside a throwaway git repo with stub `modal` and `netlify`
commands that record their calls, so nothing is ever deployed."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "deploy.sh"
APPS = ["app.py", "citation_mcp_app.py", "compile_mcp_app.py"]
GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.test",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.test"}


def git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True,
                          env={**os.environ, **GIT_ENV}).stdout.strip()


class DeployBackendFlag(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        origin = self.tmp / "origin.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
        self.repo = self.tmp / "repo"
        subprocess.run(["git", "clone", "-q", str(origin), str(self.repo)], check=True, capture_output=True)
        (self.repo / "scripts").mkdir()
        shutil.copy(SCRIPT, self.repo / "scripts" / "deploy.sh")
        (self.repo / "backend").mkdir()
        for f in APPS:
            (self.repo / "backend" / f).write_text("# app\n")
        git(self.repo, "checkout", "-q", "-b", "main")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "first commit subject")
        git(self.repo, "push", "-q", "-u", "origin", "main")
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.log = self.tmp / "calls.log"
        for name in ("modal", "netlify"):
            stub = self.bin / name
            stub.write_text(f'#!/bin/sh\necho "{name} $PWD $@" >> "{self.log}"\n')
            stub.chmod(0o755)

    def run_deploy(self, *args):
        env = {**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}"}
        env.pop("MODAL_CMD", None)
        return subprocess.run(["bash", "scripts/deploy.sh", *args], cwd=self.repo, env=env, capture_output=True, text=True)

    def calls(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def test_dry_run_prints_three_modal_commands_and_runs_nothing(self):
        r = self.run_deploy("--backend", "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        for f in APPS:
            self.assertIn(f"deploy {f}", r.stdout)
        self.assertNotIn("netlify deploy", r.stdout)
        self.assertEqual(self.calls(), [])

    def test_real_run_deploys_exactly_the_three_apps_and_never_netlify(self):
        r = self.run_deploy("--backend")
        self.assertEqual(r.returncode, 0, r.stderr)
        got = self.calls()
        self.assertEqual([c.split()[-1] for c in got], APPS)
        for c in got:
            self.assertTrue(c.startswith("modal ") and c.split()[1].endswith("/backend") and " deploy " in c, c)
        self.assertFalse(any(c.startswith("netlify") for c in got))
        sha = git(self.repo, "rev-parse", "--short", "HEAD")
        self.assertIn(sha, r.stdout)
        self.assertIn("first commit subject", r.stdout)
        for app in ("purplelink-latextools", "purplelink-citation-mcp", "purplelink-latex-mcp"):
            self.assertIn(app, r.stdout)
        self.assertFalse((self.repo / "site" / "sitemap.xml").exists())   # the frontend steps never ran

    def test_refuses_when_head_does_not_contain_origin_main(self):
        other = self.tmp / "other"
        subprocess.run(["git", "clone", "-q", str(self.tmp / "origin.git"), str(other)], check=True, capture_output=True)
        (other / "x.txt").write_text("x")
        git(other, "add", "x.txt")
        git(other, "commit", "-q", "-m", "newer on origin")
        git(other, "push", "-q", "origin", "main")
        r = self.run_deploy("--backend")
        self.assertEqual(r.returncode, 2)
        self.assertIn("does not contain origin/main", r.stderr)
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.run_deploy("--backend", "--dry-run").returncode, 2)   # a dry run checks the same things

    def test_refuses_when_a_tracked_file_is_modified(self):
        (self.repo / "backend" / "app.py").write_text("# edited\n")
        r = self.run_deploy("--backend")
        self.assertEqual(r.returncode, 2)
        self.assertIn("tree is not clean", r.stderr)
        self.assertIn("backend/app.py", r.stderr)
        self.assertEqual(self.calls(), [])

    def test_refuses_an_untracked_backend_file_but_ignores_one_elsewhere(self):
        (self.repo / "notes.txt").write_text("not under backend\n")
        self.assertEqual(self.run_deploy("--backend", "--dry-run").returncode, 0)
        (self.repo / "backend" / "scratch.py").write_text("x = 1\n")
        r = self.run_deploy("--backend")
        self.assertEqual(r.returncode, 2)
        self.assertIn("backend/scratch.py", r.stderr)
        self.assertEqual(self.calls(), [])

    def test_refuses_when_origin_cannot_be_fetched(self):
        git(self.repo, "remote", "set-url", "origin", str(self.repo / "nowhere.git"))
        r = self.run_deploy("--backend")
        self.assertEqual(r.returncode, 2)
        self.assertIn("could not fetch", r.stderr)
        self.assertEqual(self.calls(), [])

    def test_a_failing_app_stops_the_run_and_later_apps_are_not_deployed(self):
        (self.bin / "modal").write_text(
            f'#!/bin/sh\necho "modal $@" >> "{self.log}"\n[ "$2" = citation_mcp_app.py ] && exit 1\nexit 0\n')
        r = self.run_deploy("--backend")
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual([c.split()[-1] for c in self.calls()], ["app.py", "citation_mcp_app.py"])
        self.assertNotIn("Deployed", r.stdout)

    def test_the_frontend_plan_is_unchanged_and_never_mentions_modal(self):
        r = self.run_deploy("--dry-run")          # no --backend
        self.assertNotIn("modal", r.stdout.lower())
        self.assertIn("netlify deploy --prod", r.stdout)
        self.assertFalse(any(c.startswith("modal") for c in self.calls()))


if __name__ == "__main__":
    unittest.main()
