"""Tests for scripts/backup/claude-backup.sh against a fake home and snapshot folder (never the real ones).

The script still checks that /Volumes/Extreme SSD is mounted, so these skip when it is not.
"""
import os
import stat
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).with_name("claude-backup.sh")

pytestmark = pytest.mark.skipif(not Path("/Volumes/Extreme SSD").is_dir(), reason="the script needs the SSD mounted")


def setup(tmp_path, fake_rsync=None):
    home = tmp_path / "home"
    (home / ".claude" / "sessions").mkdir(parents=True)
    (home / ".claude" / "settings.json").write_text("{}")
    (home / ".claude.json").write_text("{}")
    env = dict(os.environ, HOME=str(home), CLAUDE_BACKUP_DEST=str(tmp_path / "dest"))
    if fake_rsync is not None:
        fake = tmp_path / "fakebin"
        fake.mkdir()
        r = fake / "rsync"
        r.write_text("#!/bin/bash\n" + fake_rsync)
        r.chmod(r.stat().st_mode | stat.S_IXUSR)
        env["PATH"] = f"{fake}:{env['PATH']}"
    return env


def run(env):
    return subprocess.run(["bash", str(SCRIPT)], env=env, capture_output=True, text=True, timeout=120)


def test_plain_run_copies_and_succeeds(tmp_path):
    env = setup(tmp_path)
    r = run(env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "backup ok" in r.stdout
    snap = next((tmp_path / "dest").glob("20*"))
    assert (snap / "dot-claude" / "settings.json").read_text() == "{}"
    assert (snap / "claude.json").exists()


def test_exit_23_from_vanished_files_is_not_a_failure(tmp_path):
    env = setup(
        tmp_path,
        "echo 'rsync(1): error: /h/.claude/sessions/9.json: open (2) in /: No such file or directory' >&2\n"
        "echo 'rsync(1): error: /h/.claude/sessions/9.key: open (2) in /: No such file or directory' >&2\n"
        "exit 23\n",
    )
    r = run(env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "treated as 24" in r.stdout
    assert "backup ok" in r.stdout


def test_exit_23_with_another_error_still_fails(tmp_path):
    env = setup(
        tmp_path,
        "echo 'rsync(1): error: /h/.claude/sessions/9.json: open (2) in /: No such file or directory' >&2\n"
        "echo 'rsync(1): error: /h/.claude/a.json: open (13) in /: Permission denied' >&2\n"
        "exit 23\n",
    )
    r = run(env)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "rsync failed (exit 23)" in r.stdout
    assert "backup ok" not in r.stdout


def test_other_exit_codes_still_fail(tmp_path):
    env = setup(tmp_path, "echo 'rsync(1): error: disk full' >&2\nexit 11\n")
    r = run(env)
    assert r.returncode == 1
    assert "rsync failed (exit 11)" in r.stdout
