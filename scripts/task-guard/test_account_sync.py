"""Tests for account_sync.py: mirroring and the symlink repair, on throwaway folders only."""
import importlib.util
import os
import time
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location("account_sync", Path(__file__).with_name("account_sync.py"))


@pytest.fixture
def sync(tmp_path, monkeypatch):
    m = importlib.util.module_from_spec(SPEC)
    SPEC.loader.exec_module(m)
    monkeypatch.setattr(m, "LOG", str(tmp_path / "logs" / "account-sync.log"))
    monkeypatch.setattr(m, "TRASH", str(tmp_path / "trash"))
    m.root = tmp_path / "root"
    m.tasks = tmp_path / "tasks"
    m.tasks.mkdir()
    for f in m.FOLDERS:
        (m.root / f).mkdir(parents=True)
    return m


def put(path, text, mtime=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    if mtime:
        os.utime(path, (mtime, mtime))


def log_lines(m):
    p = Path(m.LOG)
    return p.read_text().splitlines() if p.exists() else []


def test_newest_copy_wins(sync):
    a, b, c = (sync.root / f for f in sync.FOLDERS)
    now = time.time()
    put(a / "scheduled-tasks.json", '{"scheduledTasks": []}', now - 100)
    put(b / "scheduled-tasks.json", '{"scheduledTasks": [], "x": 1}', now)
    assert sync.run(str(sync.root), str(sync.tasks)) == 0
    for d in (a, b, c):
        assert '"x": 1' in (d / "scheduled-tasks.json").read_text()


def test_symlinked_account_folder_is_repaired_and_reported_once(sync):
    a, b, c = (sync.root / f for f in sync.FOLDERS)
    put(a / "scheduled-tasks.json", '{"scheduledTasks": []}')
    put(a / "backlog" / "tasks.json", "{}")
    put(b / "scheduled-tasks.json", '{"scheduledTasks": []}')
    # the second account folder was replaced by a link to the first, as on 2026-12-14
    for child in b.iterdir():
        if child.is_dir():
            import shutil
            shutil.rmtree(child)
        else:
            child.unlink()
    b.rmdir()
    b.symlink_to(a)
    assert b.is_symlink()
    assert sync.run(str(sync.root), str(sync.tasks)) == 0
    assert not b.is_symlink() and b.is_dir()
    assert (b / "backlog" / "tasks.json").read_text() == "{}"
    assert (a / "backlog" / "tasks.json").exists()                 # the target is untouched
    assert not (b.parent / (b.name + ".repair-tmp")).exists()
    # a second run (the next minute) does not report it again
    assert sync.run(str(sync.root), str(sync.tasks)) == 0
    repaired = [l for l in log_lines(sync) if "repaired symlinked account folder" in l]
    assert len(repaired) == 1
    assert "skip run" not in "".join(log_lines(sync))


def test_mtimes_survive_the_repair_so_newest_still_wins(sync):
    a, b, c = (sync.root / f for f in sync.FOLDERS)
    old = time.time() - 5000
    put(a / "session.json", "{}", old)
    b.rmdir()
    b.symlink_to(a)
    sync.run(str(sync.root), str(sync.tasks))
    assert abs((b / "session.json").stat().st_mtime - old) < 2


def test_dangling_symlink_becomes_an_empty_real_folder_then_fills(sync):
    a, b, c = (sync.root / f for f in sync.FOLDERS)
    put(a / "scheduled-tasks.json", '{"scheduledTasks": []}')
    b.rmdir()
    b.symlink_to(sync.root / "nowhere")
    assert sync.run(str(sync.root), str(sync.tasks)) == 0
    assert b.is_dir() and not b.is_symlink()
    assert (b / "scheduled-tasks.json").exists()
    assert any("dangling" in l for l in log_lines(sync))


def test_missing_folder_is_still_skipped(sync):
    a, b, c = (sync.root / f for f in sync.FOLDERS)
    b.rmdir()
    assert sync.run(str(sync.root), str(sync.tasks)) == 2
    assert any("skip run" in l for l in log_lines(sync))


def test_dry_run_changes_nothing(sync, capsys):
    a, b, c = (sync.root / f for f in sync.FOLDERS)
    b.rmdir()
    b.symlink_to(a)
    sync.run(str(sync.root), str(sync.tasks), dry=True)
    assert b.is_symlink()
    assert "would repair symlinked folder" in capsys.readouterr().out
    assert log_lines(sync) == []


def test_malformed_task_list_is_not_spread(sync):
    """2026-12-18: {"scheduledTasks":[{}]} parsed as JSON, so it used to overwrite every good copy."""
    a, b, c = (sync.root / f for f in sync.FOLDERS)
    (sync.tasks / "x").mkdir()
    (sync.tasks / "x" / "SKILL.md").write_text("s")
    old = time.time() - 3600
    for d in (b, c):
        put(d / "scheduled-tasks.json", '{"scheduledTasks":[{"id":"x"}]}', old)
    put(a / "scheduled-tasks.json", '{"scheduledTasks":[{}]}')
    assert sync.run(str(sync.root), str(sync.tasks)) == 1
    for d in (b, c):
        assert '"x"' in (d / "scheduled-tasks.json").read_text()
    assert any("malformed" in l for l in log_lines(sync))


def test_write_after_scan_is_not_overwritten(sync, monkeypatch):
    a, b, _ = (sync.root / f for f in sync.FOLDERS)
    put(a / "local_s1.json", '{"v":1}')
    put(b / "local_s1.json", '{"v":0}', time.time() - 3600)
    real = sync.files_under

    def scan_then_app_writes(d):
        out = real(d)
        if d == str(b):
            time.sleep(0.01)
            (b / "local_s1.json").write_text('{"v":2}')
        return out

    monkeypatch.setattr(sync, "files_under", scan_then_app_writes)
    sync.run(str(sync.root), str(sync.tasks))
    assert (b / "local_s1.json").read_text() == '{"v":2}'


def test_repair_stopped_between_unlink_and_rename_is_finished(sync):
    b = sync.root / sync.FOLDERS[1]
    put(b / "local_s1.json", "{}")
    b.rename(str(b) + ".repair-tmp")
    sync.run(str(sync.root), str(sync.tasks))
    assert (b / "local_s1.json").exists() and not os.path.exists(str(b) + ".repair-tmp")
