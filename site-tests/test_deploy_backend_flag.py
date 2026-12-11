"""scripts/deploy.sh --backend: Modal only (app.py plus both MCP apps), never Netlify, and only from a clean tree whose
HEAD contains origin/main. Every test runs the real script inside a throwaway git repo with stub `modal` and `netlify`
commands that record their calls, so nothing is ever deployed."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "deploy.sh"
APPS = ["app.py", "citation_mcp_app.py", "compile_mcp_app.py"]


def git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True,
                          env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.test",
                               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.test"}).stdout.strip()


@pytest.fixture
def env(tmp_path):
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    repo = tmp_path / "repo"
    subprocess.run(["git", "clone", "-q", str(origin), str(repo)], check=True, capture_output=True)
    (repo / "scripts").mkdir()
    shutil.copy(SCRIPT, repo / "scripts" / "deploy.sh")
    (repo / "backend").mkdir()
    for f in APPS:
        (repo / "backend" / f).write_text("# app\n")
    git(repo, "checkout", "-q", "-b", "main")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "first commit subject")
    git(repo, "push", "-q", "-u", "origin", "main")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "calls.log"
    for name in ("modal", "netlify"):
        stub = bin_dir / name
        stub.write_text(f'#!/bin/sh\necho "{name} $PWD $@" >> "{log}"\n')
        stub.chmod(0o755)
    return repo, bin_dir, log, tmp_path


def run(repo, bin_dir, *args):
    e = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"}
    e.pop("MODAL_CMD", None)
    return subprocess.run(["bash", "scripts/deploy.sh", *args], cwd=repo, env=e, capture_output=True, text=True)


def calls(log):
    return log.read_text().splitlines() if log.exists() else []


def test_dry_run_prints_three_modal_commands_and_runs_nothing(env):
    repo, bin_dir, log, _ = env
    r = run(repo, bin_dir, "--backend", "--dry-run")
    assert r.returncode == 0, r.stderr
    for f in APPS:
        assert f"deploy {f}" in r.stdout
    assert "netlify deploy" not in r.stdout
    assert calls(log) == []


def test_real_run_deploys_exactly_the_three_apps_and_never_netlify(env):
    repo, bin_dir, log, _ = env
    r = run(repo, bin_dir, "--backend")
    assert r.returncode == 0, r.stderr
    got = calls(log)
    assert [c.split()[-1] for c in got] == ["app.py", "citation_mcp_app.py", "compile_mcp_app.py"]
    assert all(c.startswith("modal ") and c.split()[1].endswith("/backend") and " deploy " in c for c in got)
    assert not any(c.startswith("netlify") for c in got)
    sha = git(repo, "rev-parse", "--short", "HEAD")
    assert sha in r.stdout and "first commit subject" in r.stdout
    for app in ("purplelink-latextools", "purplelink-citation-mcp", "purplelink-latex-mcp"):
        assert app in r.stdout
    assert not (repo / "site" / "sitemap.xml").exists()      # the frontend steps never ran


def test_refuses_when_head_does_not_contain_origin_main(env):
    repo, bin_dir, log, tmp = env
    other = tmp / "other"
    subprocess.run(["git", "clone", "-q", str(tmp / "origin.git"), str(other)], check=True, capture_output=True)
    (other / "x.txt").write_text("x")
    git(other, "add", "x.txt")
    git(other, "commit", "-q", "-m", "newer on origin")
    git(other, "push", "-q", "origin", "main")
    r = run(repo, bin_dir, "--backend")
    assert r.returncode == 2 and "does not contain origin/main" in r.stderr
    assert calls(log) == []
    assert run(repo, bin_dir, "--backend", "--dry-run").returncode == 2     # a dry run checks the same things


def test_refuses_when_a_tracked_file_is_modified(env):
    repo, bin_dir, log, _ = env
    (repo / "backend" / "app.py").write_text("# edited\n")
    r = run(repo, bin_dir, "--backend")
    assert r.returncode == 2 and "tree is not clean" in r.stderr and "backend/app.py" in r.stderr
    assert calls(log) == []


def test_refuses_when_backend_has_an_untracked_file_but_ignores_one_elsewhere(env):
    repo, bin_dir, log, _ = env
    (repo / "notes.txt").write_text("not under backend\n")
    assert run(repo, bin_dir, "--backend", "--dry-run").returncode == 0
    (repo / "backend" / "scratch.py").write_text("x = 1\n")
    r = run(repo, bin_dir, "--backend")
    assert r.returncode == 2 and "backend/scratch.py" in r.stderr
    assert calls(log) == []


def test_refuses_when_origin_cannot_be_fetched(env):
    repo, bin_dir, log, _ = env
    git(repo, "remote", "set-url", "origin", str(repo / "nowhere.git"))
    r = run(repo, bin_dir, "--backend")
    assert r.returncode == 2 and "could not fetch" in r.stderr
    assert calls(log) == []


def test_a_failing_app_stops_the_run_and_the_later_apps_are_not_deployed(env):
    repo, bin_dir, log, _ = env
    (bin_dir / "modal").write_text(f'#!/bin/sh\necho "modal $@" >> "{log}"\n[ "$2" = citation_mcp_app.py ] && exit 1\nexit 0\n')
    r = run(repo, bin_dir, "--backend")
    assert r.returncode != 0
    assert [c.split()[-1] for c in calls(log)] == ["app.py", "citation_mcp_app.py"]
    assert "Deployed" not in r.stdout


def test_the_frontend_path_still_has_its_guards_and_never_calls_modal(env):
    repo, bin_dir, log, _ = env
    r = run(repo, bin_dir, "--dry-run")                      # no --backend: the frontend plan, unchanged
    assert "modal" not in r.stdout.lower()
    assert "netlify deploy --prod" in r.stdout
    assert calls(log) == [] or not any(c.startswith("modal") for c in calls(log))
