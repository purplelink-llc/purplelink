"""Tests for scripts/backup/home-backup-cloud.sh on throwaway folders: fake snapshot, fake cloud folders, fake free space.

Nothing here touches the real SSD, iCloud, OneDrive or the Mac's disk. HB_DESTS makes the script skip the iCloud
release step, HB_PART_BYTES makes parts small, HB_DISK_FREE_KB (or a fake df) sets the free space.
"""
import os
import stat
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).with_name("home-backup-cloud.sh")
BIG_FREE_KB = str(100 * 1024 * 1024)          # 100 GB: the 10 GB floor never bites
PART = 1_000_000


def make_snapshot(tmp_path, date="2026-12-17"):
    root = tmp_path / "root"
    snap = root / date
    (snap / "Documents").mkdir(parents=True)
    (snap / "Downloads").mkdir()
    (snap / "Documents" / "big.bin").write_bytes(os.urandom(2_600_000))     # incompressible: stays over one part
    (snap / "Downloads" / "small.bin").write_bytes(os.urandom(100_000))     # under one part
    claude = tmp_path / "claude" / date / "dot-claude"
    claude.mkdir(parents=True)
    (claude / "notes.bin").write_bytes(os.urandom(1_700_000))
    return snap, tmp_path / "claude"


def run(tmp_path, snap, claude_root, dests, free_kb=BIG_FREE_KB, path_prefix=None, mode="full", not_uploaded="", env_extra=None):
    env = dict(os.environ, HB_STAGE=str(tmp_path / "stage"), HB_DESTS=":".join(str(d) for d in dests),
               HB_CLAUDE_ROOT=str(claude_root), HB_MODE=mode, HB_PART_BYTES=str(PART), HB_NOT_UPLOADED=not_uploaded,
               **{"HB_STAGE_FREE_MB": "99999", **(env_extra or {})})
    if "HB_MIN_FREE_GB" not in (env_extra or {}):
        env.pop("HB_MIN_FREE_GB", None)               # tests see the script's own default unless they set it
    if free_kb is not None:
        env["HB_DISK_FREE_KB"] = free_kb
    if path_prefix:
        env["PATH"] = f"{path_prefix}:{env['PATH']}"
    return subprocess.run(["bash", str(SCRIPT), str(snap)], env=env, capture_output=True, text=True, timeout=120)


def names(d):
    return sorted(p.name for p in Path(d).iterdir())


def test_big_archives_become_parts_and_join_back_to_the_same_files(tmp_path):
    snap, claude = make_snapshot(tmp_path)
    dest = tmp_path / "cloud dir"          # a space in the path, like "Mobile Documents"
    r = run(tmp_path, snap, claude, [dest])
    assert r.returncode == 0, r.stdout + r.stderr
    got = names(dest)
    ess = [n for n in got if n.startswith("home-full-essentials-2026-12-17.tar.gz")]
    assert len(ess) >= 3 and all(n.rsplit(".", 1)[1].startswith("p") for n in ess)      # .paaa .paab .paac
    assert "home-full-essentials-2026-12-17.tar.gz" not in got                         # no whole big archive beside it
    assert "home-full-bulk-2026-12-17.tar.gz" in got                                    # under one part: stays whole
    assert any(n.startswith("home-full-claude-2026-12-17.tar.gz.p") for n in got)
    out = tmp_path / "restore"
    out.mkdir()
    parts = sorted(str(dest / n) for n in ess)
    cat = subprocess.run(["cat"] + parts, capture_output=True, check=True).stdout
    subprocess.run(["tar", "-xzf", "-", "-C", str(out)], input=cat, check=True)
    assert (out / "Documents" / "big.bin").read_bytes() == (snap / "Documents" / "big.bin").read_bytes()
    assert (tmp_path / "root" / ".last-cloud-full").read_text().strip() == "2026-12-17"
    assert not list((tmp_path / "stage").glob("home-*"))                                 # staging is emptied


def test_guard_still_skips_when_even_one_part_would_cross_the_floor(tmp_path):
    snap, claude = make_snapshot(tmp_path)
    dest = tmp_path / "cloud"
    free = str(10 * 1024 * 1024 + 100)                    # floor plus 100 KB: no 1 MB part fits
    r = run(tmp_path, snap, claude, [dest], free_kb=free)
    assert r.returncode == 4, r.stdout + r.stderr
    assert "skipped home-full-essentials-2026-12-17.tar.gz" in r.stdout
    assert "Mac had 10240 MB free, file is 1 MB" in r.stdout
    assert "not confirmed" in r.stdout
    # nothing half-sent is left behind; the 100 KB bulk archive does fit in 100 KB of headroom, so it may be there
    assert [n for n in names(dest) if "essentials" in n or "claude" in n] == []


def test_headroom_for_one_part_is_enough_where_a_whole_archive_was_not(tmp_path):
    snap, claude = make_snapshot(tmp_path)
    dest = tmp_path / "cloud"
    free = str(10 * 1024 * 1024 + 2 * 1024)               # floor plus 2 MB: a 1 MB part fits, the 2.6 MB archive did not
    r = run(tmp_path, snap, claude, [dest], free_kb=free)
    assert r.returncode == 0, r.stdout + r.stderr
    assert any(n.startswith("home-full-essentials-2026-12-17.tar.gz.p") for n in names(dest))


def test_the_default_floor_is_10_gb_and_the_old_15_is_one_variable_away(tmp_path):
    # 2026-12-21: with the Mac 17-18 GiB free the 15 GB floor skipped every part; 10 GB lets 1 MiB-scale parts through.
    snap, claude = make_snapshot(tmp_path)
    free = str(12 * 1024 * 1024)                          # 12 GiB free: over a 10 GB floor, under a 15 GB one
    ok = run(tmp_path, snap, claude, [tmp_path / "new"], free_kb=free)
    assert ok.returncode == 0, ok.stdout + ok.stderr
    assert "skipped" not in ok.stdout
    snap2, claude2 = make_snapshot(tmp_path / "b")
    old = run(tmp_path / "b", snap2, claude2, [tmp_path / "b" / "old"], free_kb=free, env_extra={"HB_MIN_FREE_GB": "15"})
    assert old.returncode == 4, old.stdout + old.stderr
    assert "under 15 GB free" in old.stdout
    snap3, claude3 = make_snapshot(tmp_path / "c")
    low = run(tmp_path / "c", snap3, claude3, [tmp_path / "c" / "low"], free_kb=str(9 * 1024 * 1024))   # under 10 GB: still guarded
    assert low.returncode == 4, low.stdout + low.stderr
    assert "under 10 GB free" in low.stdout


def test_the_skip_line_reports_the_reading_the_guard_used(tmp_path):
    # free space can recover within seconds, so a second reading would explain nothing
    snap, claude = make_snapshot(tmp_path)
    fake = tmp_path / "fakebin"
    fake.mkdir()
    counter = tmp_path / "count"
    df = fake / "df"
    df.write_text(
        "#!/bin/bash\n"
        f"n=$(cat {counter} 2>/dev/null || echo 0); n=$((n+1)); echo $n > {counter}\n"
        "echo 'Filesystem 1K-blocks Used Available Capacity'\n"
        "if [ $n -eq 4 ]; then echo 'x 1 1 7340032 x'; else echo 'x 1 1 104857600 x'; fi\n"   # only the 4th file is short
    )
    df.chmod(df.stat().st_mode | stat.S_IXUSR)
    r = run(tmp_path, snap, claude, [tmp_path / "cloud"], free_kb=None, path_prefix=str(fake))
    skipped = [line for line in r.stdout.splitlines() if "cloud step: skipped" in line]
    assert len(skipped) == 1 and "Mac had 7168 MB free" in skipped[0], r.stdout + r.stderr


def test_a_set_that_cannot_be_finished_is_removed_again(tmp_path):
    snap, claude = make_snapshot(tmp_path)
    dest = tmp_path / "cloud"
    fake = tmp_path / "fakebin"
    fake.mkdir()
    counter = tmp_path / "count"
    df = fake / "df"
    df.write_text(
        "#!/bin/bash\n"
        f"n=$(cat {counter} 2>/dev/null || echo 0); n=$((n+1)); echo $n > {counter}\n"
        "echo 'Filesystem 1K-blocks Used Available Capacity'\n"
        "if [ $n -le 2 ]; then echo 'x 1 1 104857600 x'; else echo 'x 1 1 10485760 x'; fi\n"   # roomy twice, then at the floor
    )
    df.chmod(df.stat().st_mode | stat.S_IXUSR)
    r = run(tmp_path, snap, claude, [dest], free_kb=None, path_prefix=str(fake))
    assert r.returncode == 4, r.stdout + r.stderr
    assert "skipped" in r.stdout
    assert [n for n in names(dest) if n.startswith("home-full-essentials")] == []       # the two sent parts were taken back


def test_prune_understands_part_sets(tmp_path):
    snap, claude = make_snapshot(tmp_path)
    dest = tmp_path / "cloud"
    dest.mkdir()
    for n in ["home-full-essentials-2026-12-01.tar.gz.paaa", "home-full-essentials-2026-12-01.tar.gz.paab",
              "home-full-essentials-2026-12-08.tar.gz",
              "home-full-essentials-2026-12-14.tar.gz.paaa", "home-full-essentials-2026-12-14.tar.gz.paab",
              "home-full-bulk-2026-12-08.tar.gz", "home-delta-2026-12-10.tar.gz", "home-delta-2026-12-15.tar.gz"]:
        (dest / n).write_bytes(b"x")
    r = run(tmp_path, snap, claude, [dest])
    assert r.returncode == 0, r.stdout + r.stderr
    left = names(dest)
    assert not [n for n in left if "2026-12-01" in n or "2026-12-08" in n]               # two older fulls and the old bulk are gone
    assert "home-delta-2026-12-10.tar.gz" not in left                                    # a delta older than the oldest kept full
    assert "home-delta-2026-12-15.tar.gz" in left
    assert [n for n in left if n.startswith("home-full-essentials-2026-12-14")] == [
        "home-full-essentials-2026-12-14.tar.gz.paaa", "home-full-essentials-2026-12-14.tar.gz.paab"]
    assert any(n.startswith("home-full-essentials-2026-12-17") for n in left)


def test_a_failed_gzip_test_is_retried_once_and_logged(tmp_path):
    snap, claude = make_snapshot(tmp_path)
    dest = tmp_path / "cloud"
    fake = tmp_path / "fakebin"
    fake.mkdir()
    counter = tmp_path / "gzcount"
    gz = fake / "gzip"      # only the compressing call (-c) is faked; gzip -t stays the real one
    gz.write_text(
        "#!/bin/bash\n"
        'if [ "$1" = "-c" ]; then\n'
        f"  n=$(cat {counter} 2>/dev/null || echo 0); n=$((n+1)); echo $n > {counter}\n"
        "  if [ $n -eq 1 ]; then cat > /dev/null; echo 'not a gzip stream, as if the disk had filled'; exit 0; fi\n"
        "fi\n"
        'exec /usr/bin/gzip "$@"\n'
    )
    gz.chmod(gz.stat().st_mode | stat.S_IXUSR)
    r = run(tmp_path, snap, claude, [dest], path_prefix=str(fake))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "failed gzip test" in r.stdout and "MB free" in r.stdout        # the cause is logged with the staging disk's space
    assert "retrying home-full-essentials-2026-12-17.tar.gz once" in r.stdout
    assert any(n.startswith("home-full-essentials-2026-12-17.tar.gz.p") for n in names(dest))


def test_two_failures_in_a_row_still_stop_the_run(tmp_path):
    snap, claude = make_snapshot(tmp_path)
    dest = tmp_path / "cloud"
    fake = tmp_path / "fakebin"
    fake.mkdir()
    gz = fake / "gzip"
    gz.write_text(
        "#!/bin/bash\n"
        'if [ "$1" = "-c" ]; then cat > /dev/null; echo \'not a gzip stream\'; exit 0; fi\n'
        'exec /usr/bin/gzip "$@"\n'
    )
    gz.chmod(gz.stat().st_mode | stat.S_IXUSR)
    r = run(tmp_path, snap, claude, [dest], path_prefix=str(fake))
    assert r.returncode == 3, r.stdout + r.stderr                          # the key archive could not be built
    assert not dest.exists() or names(dest) == []


def test_delta_nights_still_send_one_whole_file(tmp_path):
    snap, claude = make_snapshot(tmp_path)
    prev = tmp_path / "root" / "2026-12-16"
    prev.mkdir()
    dest = tmp_path / "cloud"
    r = run(tmp_path, snap, claude, [dest], mode="delta")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "home-delta-2026-12-17.tar.gz" in names(dest) or any(
        n.startswith("home-delta-2026-12-17.tar.gz.p") for n in names(dest))


# --- upload confirmation (2026-12-17) ---------------------------------------------------------------------------------
TONIGHT = "home-full-essentials-2026-12-17.tar.gz"


def seed(dest, *names_):
    dest.mkdir(exist_ok=True)
    for n in names_:
        (dest / n).write_bytes(b"x")


def test_a_full_that_is_only_local_prunes_nothing_and_is_not_recorded(tmp_path):
    # 2026-12-06: tonight's full matched in size in the sync folder, never reached the cloud, and the older fulls went
    snap, claude = make_snapshot(tmp_path)
    dest = tmp_path / "cloud"
    seed(dest, "home-full-essentials-2026-12-01.tar.gz", "home-full-essentials-2026-12-08.tar.gz",
         "home-delta-2026-12-02.tar.gz")
    r = run(tmp_path, snap, claude, [dest], not_uploaded=TONIGHT)
    assert r.returncode == 4, r.stdout + r.stderr
    assert "not confirmed uploaded" in r.stdout
    left = names(dest)
    assert {"home-full-essentials-2026-12-01.tar.gz", "home-full-essentials-2026-12-08.tar.gz",
            "home-delta-2026-12-02.tar.gz"} <= set(left)
    assert any(n.startswith("home-full-essentials-2026-12-17") for n in left)          # left for the client to finish
    assert not (snap.parent / ".last-cloud-full").exists()


def test_an_older_full_that_never_uploaded_does_not_count_toward_the_two_kept(tmp_path):
    snap, claude = make_snapshot(tmp_path)
    dest = tmp_path / "cloud"
    seed(dest, "home-full-essentials-2026-12-01.tar.gz", "home-full-essentials-2026-12-08.tar.gz",
         "home-full-essentials-2026-12-14.tar.gz", "home-delta-2026-12-10.tar.gz")
    r = run(tmp_path, snap, claude, [dest], not_uploaded="home-full-essentials-2026-12-14.tar.gz")
    assert r.returncode == 0, r.stdout + r.stderr
    left = names(dest)
    assert "home-full-essentials-2026-12-08.tar.gz" in left        # kept: 12-14 is only local, so 12-08 is the second full
    assert "home-delta-2026-12-10.tar.gz" in left
    assert "home-full-essentials-2026-12-01.tar.gz" not in left
    assert (snap.parent / ".last-cloud-full").read_text().strip() == "2026-12-17"


def test_every_destination_waits_for_the_upload_before_pruning(tmp_path):
    snap, claude = make_snapshot(tmp_path)
    a, b = tmp_path / "icloud", tmp_path / "onedrive"
    for d in (a, b):
        seed(d, "home-full-essentials-2026-12-01.tar.gz", "home-full-essentials-2026-12-08.tar.gz")
    r = run(tmp_path, snap, claude, [a, b])
    assert r.returncode == 0, r.stdout + r.stderr
    assert "home-full-essentials-2026-12-01.tar.gz" not in names(a)
    assert "home-full-essentials-2026-12-01.tar.gz" not in names(b)
    r2 = run(tmp_path, snap, claude, [a, b], not_uploaded=TONIGHT)
    assert r2.returncode == 4
    assert "home-full-essentials-2026-12-08.tar.gz" in names(a) and "home-full-essentials-2026-12-08.tar.gz" in names(b)


# --- sending order, unbroken runs, no-prune (2026-12-25) ---------------------------------------------------------------
def test_essentials_go_first_so_a_short_disk_costs_the_bulk_archive(tmp_path):
    # 2026-12-23: seven bulk parts went up first, then the disk was short and the essentials were skipped
    snap, claude = make_snapshot(tmp_path)
    dest = tmp_path / "cloud"
    fake = tmp_path / "fakebin"
    fake.mkdir()
    counter = tmp_path / "count"
    df = fake / "df"
    df.write_text(
        "#!/bin/bash\n"
        f"n=$(cat {counter} 2>/dev/null || echo 0); n=$((n+1)); echo $n > {counter}\n"
        "echo 'Filesystem 1K-blocks Used Available Capacity'\n"
        "if [ $n -le 3 ]; then echo 'x 1 1 104857600 x'; else echo 'x 1 1 10485760 x'; fi\n"   # room for three files only
    )
    df.chmod(df.stat().st_mode | stat.S_IXUSR)
    r = run(tmp_path, snap, claude, [dest], free_kb=None, path_prefix=str(fake))
    assert r.returncode == 0, r.stdout + r.stderr
    assert len([n for n in names(dest) if "essentials" in n]) == 3
    assert [n for n in names(dest) if "bulk" in n or "claude" in n] == []


def auto(tmp_path, snap, claude, dests, **extra):
    """A run that picks full or delta itself, on a day that is not Sunday, with a recent full on record."""
    fake = tmp_path / "datebin"
    fake.mkdir(exist_ok=True)
    d = fake / "date"
    d.write_text('#!/bin/bash\ncase "$1" in +%u) echo 3 ;; -v-7d) echo 2026-12-10 ;; *) exec /bin/date "$@" ;; esac\n')
    d.chmod(d.stat().st_mode | stat.S_IXUSR)
    (snap.parent / ".last-cloud-full").write_text("2026-12-14\n")
    return run(tmp_path, snap, claude, dests, mode="", path_prefix=str(fake), **extra)


def test_a_missed_night_is_followed_by_a_full_not_a_delta_with_a_gap(tmp_path):
    snap, claude = make_snapshot(tmp_path)
    (snap.parent / "2026-12-16").mkdir()
    dest = tmp_path / "cloud"
    state = snap.parent / ".last-cloud-ok"
    state.write_text(f"2026-12-15\t{dest}\n")                # the 16th never reached the cloud
    r = auto(tmp_path, snap, claude, [dest])
    assert r.returncode == 0, r.stdout + r.stderr
    assert any(n.startswith("home-full-essentials-2026-12-17") for n in names(dest))
    assert state.read_text() == f"2026-12-17\t{dest}\n"


def test_an_unbroken_run_stays_a_delta_and_only_that_cloud_counts(tmp_path):
    snap, claude = make_snapshot(tmp_path)
    (snap.parent / "2026-12-16").mkdir()
    a, b = tmp_path / "icloud dir", tmp_path / "onedrive"
    state = snap.parent / ".last-cloud-ok"
    state.write_text(f"2026-12-16\t{a}\n")                   # b missed a night
    r = auto(tmp_path, snap, claude, [a, b])
    assert r.returncode == 0, r.stdout + r.stderr
    assert any(n.startswith("home-delta-2026-12-17") for n in names(a)) and not [n for n in names(a) if "full" in n]
    assert "missed an earlier night" in r.stdout
    assert state.read_text() == f"2026-12-17\t{a}\n"
    state.write_text(f"2026-12-16\t{a}\n")
    r = auto(tmp_path, snap, claude, [a, b], not_uploaded="home-delta-2026-12-17.tar.gz")
    assert r.returncode == 4                                  # whole nowhere: not a success


def test_no_prune_sends_and_deletes_nothing(tmp_path):
    snap, claude = make_snapshot(tmp_path)
    dest = tmp_path / "cloud"
    old = ["home-full-essentials-2026-11-01.tar.gz", "home-full-essentials-2026-11-08.tar.gz", "home-delta-2026-11-02.tar.gz"]
    seed(dest, *old)
    r = run(tmp_path, snap, claude, [dest], env_extra={"HB_NO_PRUNE": "1"})
    assert r.returncode == 0 and set(old) <= set(names(dest)), r.stdout + r.stderr


def test_a_second_run_leaves_the_first_ones_archives_alone(tmp_path):
    snap, claude = make_snapshot(tmp_path)
    dest = tmp_path / "cloud"
    stage = tmp_path / "stage"
    stage.mkdir()
    (stage / "home-full-bulk-2026-12-16.tar.gz").write_bytes(b"in use")
    lock = tmp_path / "stage.lock"
    lock.mkdir()
    other = subprocess.Popen(["bash", "-c", "sleep 60; : home-backup-cloud"])
    try:
        (lock / "pid").write_text(str(other.pid))
        r = run(tmp_path, snap, claude, [dest])
        assert r.returncode == 6 and "still uploading" in r.stdout, r.stdout + r.stderr
        assert names(stage) == ["home-full-bulk-2026-12-16.tar.gz"] and lock.exists()
    finally:
        other.kill()
        other.wait()
    r = run(tmp_path, snap, claude, [dest])                   # its owner is gone: taken over, and released at the end
    assert r.returncode == 0 and "taking over" in r.stdout, r.stdout + r.stderr
    assert not lock.exists()


def test_the_key_archive_waits_out_a_short_disk_spike(tmp_path):
    # 2026-12-25: swap took 40 GB for ten minutes and every archive was skipped in the same second
    snap, claude = make_snapshot(tmp_path)
    fake = tmp_path / "fakebin"
    fake.mkdir()
    counter = tmp_path / "count"
    df = fake / "df"
    df.write_text(
        "#!/bin/bash\n"
        f"n=$(cat {counter} 2>/dev/null || echo 0); n=$((n+1)); echo $n > {counter}\n"
        "echo 'Filesystem 1K-blocks Used Available Capacity'\n"
        "if [ $n -le 3 ]; then echo 'x 1 1 6291456 x'; else echo 'x 1 1 104857600 x'; fi\n"
    )
    df.chmod(df.stat().st_mode | stat.S_IXUSR)
    r = run(tmp_path, snap, claude, [tmp_path / "cloud"], free_kb=None, path_prefix=str(fake), env_extra={"HB_SPACE_WAIT_S": "20"})
    assert r.returncode == 0 and r.stdout.count("waiting for free space") == 1, r.stdout + r.stderr
    assert "skipped" not in r.stdout and len([n for n in names(tmp_path / "cloud") if "essentials" in n]) == 3
    counter.unlink()
    r = run(tmp_path, snap, claude, [tmp_path / "never"], free_kb=str(6 * 1024 * 1024), env_extra={"HB_SPACE_WAIT_S": "2"})
    assert r.returncode == 4 and "skipped home-full-essentials" in r.stdout      # the wait ends and the floor holds
    assert "Mac had 6144 MB free" in r.stdout


def test_every_cloud_frees_the_local_copy_but_only_after_the_upload_is_confirmed(tmp_path):
    # 2026-12-26: OneDrive kept 19 GB of a finished full on the Mac's disk
    snap, claude = make_snapshot(tmp_path)
    a, b, log = tmp_path / "icloud", tmp_path / "onedrive", tmp_path / "freed"
    seed(b, "home-full-essentials-2026-12-14.tar.gz")
    r = run(tmp_path, snap, claude, [a, b], not_uploaded="home-full-bulk-2026-12-17.tar.gz", env_extra={"HB_EVICT_LOG": str(log)})
    assert r.returncode == 0, r.stdout + r.stderr
    freed = log.read_text().splitlines()
    for d in (a, b):
        sent = [str(d / n) for n in names(d) if "2026-12-17" in n]
        assert sorted(x for x in freed if x.startswith(str(d))) == sorted(x for x in sent if "bulk" not in x)
    assert not [x for x in freed if "12-14" in x]              # only what this run sent


def test_a_copy_that_cannot_be_freed_is_still_a_good_backup(tmp_path):
    snap, claude = make_snapshot(tmp_path)
    r = run(tmp_path, snap, claude, [tmp_path / "cloud"], env_extra={"HB_EVICT_RC": "1"})
    assert r.returncode == 0 and "evict failed" in r.stdout, r.stdout + r.stderr
    assert (snap.parent / ".last-cloud-full").read_text().strip() == "2026-12-17"


def test_a_full_needs_room_on_the_staging_drive(tmp_path):
    snap, claude = make_snapshot(tmp_path)
    r = run(tmp_path, snap, claude, [tmp_path / "cloud"], env_extra={"HB_STAGE_FREE_MB": "20000"})
    assert r.returncode == 7 and "full archive skipped" in r.stdout, r.stdout + r.stderr
    assert not (tmp_path / "cloud").exists() and not (tmp_path / "root" / ".last-cloud-full").exists()


@pytest.mark.parametrize("mode", ["full", "delta"])
def test_app_store_and_modal_keys_are_never_uploaded(tmp_path, mode):
    # a delta packs from a file list, not from the folder, so both paths are checked
    snap, claude = make_snapshot(tmp_path)
    keys = (".appstoreconnect/private_keys/AuthKey_X.p8", ".appstoreconnect/note.txt", ".modal.toml",
            "Developer/app/AuthKey_Y.p8", "Downloads/AuthKey_Z.p8")
    for f in keys + (".zshenv", "Developer/app/main.swift"):
        (snap / f).parent.mkdir(parents=True, exist_ok=True)
        (snap / f).write_text("x")
    (claude / "2026-12-17" / "dot-claude" / "AuthKey_C.p8").write_text("x")
    dest = tmp_path / "cloud"
    r = run(tmp_path, snap, claude, [dest], mode=mode)
    assert r.returncode == 0, r.stdout + r.stderr
    sets = {}
    for n in names(dest):
        sets.setdefault(n.split(".tar.gz")[0], []).append(dest / n)
    listed = []
    for parts in sets.values():
        data = b"".join(p.read_bytes() for p in sorted(parts))
        listed += subprocess.run(["tar", "-tzf", "-"], input=data, capture_output=True, check=True).stdout.decode().split()
    assert any(n.endswith(".zshenv") for n in listed) and any(n.endswith("Developer/app/main.swift") for n in listed)
    assert [n for n in listed if n.endswith((".p8", ".modal.toml")) or ".appstoreconnect" in n] == []


def fake_bin(tmp_path, **scripts):
    fake = tmp_path / "fakebin"
    fake.mkdir(exist_ok=True)
    for name, body in scripts.items():
        f = fake / name
        f.write_text("#!/bin/bash\n" + body)
        f.chmod(f.stat().st_mode | stat.S_IXUSR)
    return str(fake)


# cp into the cloud folder fails HB_TEST_FAILS times, then works; every other cp is untouched
FLAKY_CP = ('case "$2" in */cloud/*.part)\n'
            '  n=$(cat "$HB_TEST_COUNT" 2>/dev/null || echo 0); echo $((n + 1)) > "$HB_TEST_COUNT"\n'
            '  [ "$n" -lt "$HB_TEST_FAILS" ] && exit 1 ;;\n'
            'esac\nexec /bin/cp "$@"\n')


@pytest.mark.parametrize("fails,ok", [(2, True), (99, False)])
def test_a_refused_copy_is_retried_before_the_set_is_given_up(tmp_path, fails, ok):
    snap, claude = make_snapshot(tmp_path)
    dest = tmp_path / "cloud"
    r = run(tmp_path, snap, claude, [dest], path_prefix=fake_bin(tmp_path, cp=FLAKY_CP),
            env_extra={"HB_COPY_WAIT_S": "0", "HB_TEST_FAILS": str(fails), "HB_TEST_COUNT": str(tmp_path / "count")})
    assert "failed (try 1 of 4)" in r.stdout
    assert (r.returncode == 0) is ok, r.stdout + r.stderr
    assert any("essentials" in n for n in names(dest)) is ok
    assert not [n for n in names(dest) if n.endswith(".part")]
    assert ("could not be copied" in r.stdout) is not ok


@pytest.mark.parametrize("total,expected", [("2400", True), ("0", False)])
def test_freeing_is_tried_again_until_the_run_budget_is_spent(tmp_path, total, expected):
    snap, claude = make_snapshot(tmp_path)
    slept = tmp_path / "slept"
    log = tmp_path / "evict.log"
    r = run(tmp_path, snap, claude, [tmp_path / "cloud"],
            path_prefix=fake_bin(tmp_path, sleep=f'echo "$1" >> "{slept}"\n'),
            env_extra={"HB_EVICT_RC": "1", "HB_EVICT_LOG": str(log), "HB_EVICT_WAIT_S": "20", "HB_EVICT_TOTAL_S": total})
    assert r.returncode == 0, r.stdout + r.stderr
    tried = log.read_text().splitlines()
    assert (len(tried) == 3 * len(set(tried))) is expected      # first try plus one per 10 s of the 20 s wait
    assert slept.exists() is expected


def test_hb_only_sends_to_one_cloud_and_leaves_the_others_state_alone(tmp_path):
    snap, claude = make_snapshot(tmp_path)
    a, b = tmp_path / "icloud dir", tmp_path / "onedrive"
    state = snap.parent / ".last-cloud-ok"
    state.write_text(f"2026-12-16\t{a}\n")
    (snap.parent / ".last-cloud-full").write_text("2026-12-10\n")
    r = run(tmp_path, snap, claude, [a, b], env_extra={"HB_ONLY": "onedrive"})
    assert r.returncode == 0, r.stdout + r.stderr
    assert not a.exists() or names(a) == []
    assert any("essentials" in n for n in names(b))
    assert sorted(state.read_text().splitlines()) == sorted([f"2026-12-16\t{a}", f"2026-12-17\t{b}"])
    assert (snap.parent / ".last-cloud-full").read_text().strip() == "2026-12-10"     # the weekly full stays due
