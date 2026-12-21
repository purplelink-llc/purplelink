"""Tests for scripts/backup/home-backup.sh, run against a throwaway fake home and snapshot root (never the real ones).

The script still checks that /Volumes/Extreme SSD is mounted and has 20 GB free, so these skip when it is not.
"""
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).with_name("home-backup.sh")
SESSIONS = "Library/Application Support/Claude/claude-code-sessions"

pytestmark = pytest.mark.skipif(
    not Path("/Volumes/Extreme SSD").is_dir() or shutil.disk_usage("/Volumes/Extreme SSD").free < 21_000_000_000,
    reason="needs the SSD mounted with 20 GB free (the script checks it)",
)


def make_home(tmp_path):
    home = tmp_path / "home"
    (home / SESSIONS / "acct").mkdir(parents=True)
    (home / SESSIONS / "acct" / "x.json").write_text("s1")
    (home / "bin").mkdir()
    (home / "bin" / "t").write_text("b")
    (home / ".gitconfig").write_text("a")
    return home


def run(tmp_path, home, path_prefix=None):
    env = dict(os.environ, HOME=str(home), HOME_BACKUP_ROOT=str(tmp_path / "root"))
    if path_prefix:
        env["PATH"] = f"{path_prefix}:{env['PATH']}"
    return subprocess.run(["bash", str(SCRIPT)], env=env, capture_output=True, text=True, timeout=120)


def snapshots(tmp_path):
    return sorted(p.name for p in (tmp_path / "root").glob("20*"))


def test_two_nights_copy_sessions_without_link_dest(tmp_path):
    home = make_home(tmp_path)
    first = run(tmp_path, home)
    assert first.returncode == 0, first.stdout + first.stderr
    snap = tmp_path / "root" / snapshots(tmp_path)[0]
    assert (snap / SESSIONS / "acct" / "x.json").read_text() == "s1"
    # second run, same day: the existing snapshot is rewritten, sessions still arrive
    (home / SESSIONS / "acct" / "x.json").write_text("s2-longer")  # different size, so rsync's quick check sees it
    second = run(tmp_path, home)
    assert second.returncode == 0, second.stdout + second.stderr
    assert (snap / SESSIONS / "acct" / "x.json").read_text() == "s2-longer"
    assert (snap / "bin" / "t").read_text() == "b"


def test_sessions_are_not_hard_linked_to_older_snapshots(tmp_path):
    home = make_home(tmp_path)
    old = tmp_path / "root" / "2026-01-01"
    (old / SESSIONS / "acct").mkdir(parents=True)
    (old / SESSIONS / "acct" / "x.json").write_text("s1")
    (old / "bin").mkdir()
    (old / "bin" / "t").write_text("b")
    r = run(tmp_path, home)
    assert r.returncode == 0, r.stdout + r.stderr
    new = tmp_path / "root" / [s for s in snapshots(tmp_path) if s != "2026-01-01"][0]
    sessions_new = (new / SESSIONS / "acct" / "x.json").stat()
    sessions_old = (old / SESSIONS / "acct" / "x.json").stat()
    assert sessions_new.st_ino != sessions_old.st_ino  # copied, not linked
    assert (new / "bin" / "t").stat().st_ino == (old / "bin" / "t").stat().st_ino  # everything else still linked


def test_cross_device_error_fails_the_snapshot(tmp_path):
    home = make_home(tmp_path)
    fake = tmp_path / "fakebin"
    fake.mkdir()
    rsync = fake / "rsync"
    rsync.write_text(
        "#!/bin/bash\n"
        "echo \"rsync(1): error: hard link '/x/old/f': Cross-device link\" >&2\n"
        "exit 23\n"
    )
    rsync.chmod(rsync.stat().st_mode | stat.S_IXUSR)
    r = run(tmp_path, home, path_prefix=str(fake))
    assert r.returncode == 6, r.stdout + r.stderr
    assert "Cross-device link" in r.stdout + r.stderr
    assert any(p.name.startswith("INCOMPLETE-") for p in (tmp_path / "root").iterdir())
