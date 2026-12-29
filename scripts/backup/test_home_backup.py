"""Tests for scripts/backup/home-backup.sh, run against a throwaway fake home and snapshot root (never the real ones).

The script still checks that /Volumes/Archive HDD is mounted and has 20 GB free, so these skip when it is not.
"""
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).with_name("home-backup.sh")
SESSIONS = "Library/Application Support/Claude/claude-code-sessions"
PACKED = SESSIONS + "/claude-code-sessions.tar.xz"

pytestmark = pytest.mark.skipif(
    not Path("/Volumes/Archive HDD").is_dir() or shutil.disk_usage("/Volumes/Archive HDD").free < 21_000_000_000,
    reason="needs the HDD mounted with 20 GB free (the script checks it)",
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
    env = dict(os.environ, HOME=str(home), HOME_BACKUP_ROOT=str(tmp_path / "root"),
               HB_DESTS=str(tmp_path / "cloud"), HB_STAGE=str(tmp_path / "stage"), HB_CLAUDE_ROOT=str(tmp_path / "none"),
               HB_STAGE_FREE_MB="99999", HB_DISK_FREE_KB="99999999")       # never the real clouds or staging folder
    if path_prefix:
        env["PATH"] = f"{path_prefix}:{env['PATH']}"
    return subprocess.run(["bash", str(SCRIPT)], env=env, capture_output=True, text=True, timeout=120)


def snapshots(tmp_path):
    return sorted(p.name for p in (tmp_path / "root").glob("20*"))


def unpack(snap, tmp_path, name):
    out = tmp_path / name
    out.mkdir()
    subprocess.run(["tar", "-xJf", str(snap / PACKED), "-C", str(out)], check=True)
    return out


def test_sessions_are_packed_and_unpack_to_the_same_files(tmp_path):
    home = make_home(tmp_path)
    odd = home / SESSIONS / "acct" / "name with space \u00e9.json"
    odd.write_text("odd")
    first = run(tmp_path, home)
    assert first.returncode == 0, first.stdout + first.stderr
    snap = tmp_path / "root" / snapshots(tmp_path)[0]
    assert [p.name for p in (snap / SESSIONS).iterdir()] == ["claude-code-sessions.tar.xz"]     # no loose copies
    out = unpack(snap, tmp_path, "o1")
    assert (out / "acct" / "x.json").read_text() == "s1" and (out / "acct" / odd.name).read_text() == "odd"
    assert (tmp_path / "root" / ".last-good-count").read_text().strip() == "4"       # 2 plain files + 2 packed ones
    (home / SESSIONS / "acct" / "x.json").write_text("s2")                           # a rerun the same day repacks
    assert run(tmp_path, home).returncode == 0
    assert (unpack(snap, tmp_path, "o2") / "acct" / "x.json").read_text() == "s2"
    assert (snap / "bin" / "t").read_text() == "b"


def test_other_files_are_still_hard_linked(tmp_path):
    home = make_home(tmp_path)
    old = tmp_path / "root" / "2026-01-01"
    (old / "bin").mkdir(parents=True)
    shutil.copy2(home / "bin" / "t", old / "bin" / "t")
    r = run(tmp_path, home)
    assert r.returncode == 0, r.stdout + r.stderr
    new = tmp_path / "root" / [s for s in snapshots(tmp_path) if s != "2026-01-01"][0]
    assert (new / "bin" / "t").stat().st_ino == (old / "bin" / "t").stat().st_ino


def test_sessions_lost_from_the_archive_trip_the_count_check(tmp_path):
    home = make_home(tmp_path)
    for i in range(20):
        (home / SESSIONS / "acct" / f"{i}.json").write_text("s")
    assert run(tmp_path, home).returncode == 0
    for i in range(20):
        (home / SESSIONS / "acct" / f"{i}.json").unlink()
    r = run(tmp_path, home)
    assert r.returncode == 5, r.stdout + r.stderr


def test_a_broken_archive_fails_the_snapshot(tmp_path):
    home = make_home(tmp_path)
    fake = tmp_path / "fakebin"
    fake.mkdir()
    (fake / "tar").write_text('#!/bin/bash\ncase "$1" in -cJf) echo cut-off > "$2"; exit 1 ;; esac\nexec /usr/bin/tar "$@"\n')
    (fake / "tar").chmod(0o755)
    r = run(tmp_path, home, path_prefix=str(fake))
    assert r.returncode == 7, r.stdout + r.stderr
    assert any(p.name.startswith("INCOMPLETE-") for p in (tmp_path / "root").iterdir())


def test_rebuildable_folders_are_left_out(tmp_path):
    home = make_home(tmp_path)
    for d in ("bin/DerivedData", ".tiktok_pipeline/ms-playwright", ".local/share/claude/versions"):
        (home / d).mkdir(parents=True)
        (home / d / "big").write_text("x")
    (home / ".local/share/claude/keep.json").write_text("k")
    (home / ".tiktok_pipeline/keep.json").write_text("k")
    assert run(tmp_path, home).returncode == 0
    snap = tmp_path / "root" / snapshots(tmp_path)[0]
    assert not list(snap.rglob("big"))
    assert (snap / ".local/share/claude/keep.json").exists() and (snap / ".tiktok_pipeline/keep.json").exists()


UID = "9991C2A1-0B38-42F9-AC8A-1032C245774C"


def test_only_app_test_settings_files_are_left_out(tmp_path):
    home = make_home(tmp_path)
    prefs = home / "Library/Preferences"
    (prefs / "ByHost").mkdir(parents=True)
    for n in (f"mtx-codefp-{UID}.plist", "com.apple.dock.plist", f"ByHost/com.apple.x.{UID}.plist"):
        (prefs / n).write_text("x")
    assert run(tmp_path, home).returncode == 0
    got = tmp_path / "root" / snapshots(tmp_path)[0] / "Library/Preferences"
    assert sorted(str(p.relative_to(got)) for p in got.rglob("*.plist")) == \
        [f"ByHost/com.apple.x.{UID}.plist", "com.apple.dock.plist"]


def test_a_stopped_rsync_continues_once(tmp_path):
    home = make_home(tmp_path)
    fake = tmp_path / "fakebin"
    fake.mkdir()
    flag = tmp_path / "flag"
    (fake / "rsync").write_text(f'#!/bin/bash\n[ -e "{flag}" ] || {{ touch "{flag}"; exit 20; }}\nexec /usr/bin/rsync "$@"\n')
    (fake / "rsync").chmod(0o755)
    r = run(tmp_path, home, path_prefix=str(fake))
    assert r.returncode == 0 and "continuing once" in r.stdout, r.stdout + r.stderr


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


def test_keys_and_developer_are_in_the_local_snapshot(tmp_path):
    home = make_home(tmp_path)
    kept = (".zshenv", ".modal.toml", ".appstoreconnect/private_keys/AuthKey_X.p8", "Developer/app/main.swift",
            "bin/tool/.venv/lib", "bin/tool/.build/out")
    dropped = ("Developer/app/.build/out", "Developer/app/.venv/lib")
    for f in kept + dropped:
        (home / f).parent.mkdir(parents=True, exist_ok=True)
        (home / f).write_text("x")
    r = run(tmp_path, home)
    assert r.returncode == 0, r.stdout + r.stderr
    snap = tmp_path / "root" / snapshots(tmp_path)[0]
    assert [f for f in kept if not (snap / f).is_file()] == []
    assert [f for f in dropped if (snap / f).exists()] == []
