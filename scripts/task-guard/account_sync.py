#!/usr/bin/env python3
"""Keep the Claude app's per-account session folders identical (Ben 2026-12-07:
"I want each account to see the exact same tasks ... two accounts doing the same work").

The app (since its 2026-12-04 update) refuses symlinked folders under its storage root by
design, so the three account folders are real folders and this job mirrors them:
for every file (scheduled tasks, session records, deletion markers, archive index,
backlog/, waiting-input/), the newest copy wins and is copied to the other folders,
atomically and with its mtime kept. Only one account is active in the app at a time, so
the active folder always holds the newest files and is never written to by this job
unless another folder truly has something newer.

Safety: a newer scheduled-tasks.json that has lost tasks whose ~/.claude/scheduled-tasks
folder still exists is NOT spread; guard.py then raises the alert. Partial JSON (a file
mid-write) is skipped until the next run.

Symlinked account folder (2026-12-14: the app could not save its task list for five hours,
ENOTDIR, and every task looked like it had not run): a folder that is a symlink is replaced
by a real folder holding a copy of what it pointed at (mtimes kept, the target itself is
never touched or removed) and the repair is logged once; the mirroring then carries on in
the same run. A dangling symlink becomes an empty real folder that the mirroring fills.
Only the folder and its account parent are repaired; a path that is missing or a plain
file is still skipped.

Run by launchd com.benampel.claude-account-sync (WatchPaths on the folders + every 60 s).
Usage: account_sync.py [--dry-run] [--root DIR --tasks-dir DIR]  (root/tasks-dir for tests)
"""
import json, os, shutil, sys, tempfile
from datetime import datetime

HOME = os.path.expanduser("~")
ROOT = os.path.join(HOME, "Library", "Application Support", "Claude", "claude-code-sessions")
FOLDERS = [
    "f9de93e9-cffe-4c93-ae77-2c54ba1c930c/45b4b56d-d386-44b2-ab5d-c298f885a20c",
    "6c100b1c-1ba7-4751-b022-8ce4e36d20fe/45b4b56d-d386-44b2-ab5d-c298f885a20c",
    "b416d96d-ef9b-49ff-9688-0a06ec03cd06/05fc186f-febd-4b7a-9175-a7ad02a7be1a",
]
TASKS_DIR = os.path.join(HOME, ".claude", "scheduled-tasks")
LOG = os.path.join(HOME, ".purplelink", "task-guard", "account-sync.log")
SKIP_SUFFIX = (".tmp", ".swp")
TRASH = os.path.join(HOME, ".purplelink", "task-guard", "sync-trash")


_last = None


def log(msg):
    global _last
    try:
        prev = open(LOG).read().splitlines()[-30:]
    except FileNotFoundError:
        prev = []
    if msg.startswith("BLOCKED") and any(l.endswith(msg) for l in prev):
        return
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    with open(LOG, "a") as f:
        f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n")


def files_under(d):
    out = {}
    for base, dirs, names in os.walk(d):
        dirs[:] = [x for x in dirs if not x.startswith(".")]
        for n in names:
            if n.startswith(".") or n.endswith(SKIP_SUFFIX) or ".bak" in n:
                continue
            p = os.path.join(base, n)
            if os.path.islink(p):
                continue
            out[os.path.relpath(p, d)] = os.stat(p).st_mtime_ns
    return out


def valid_json(path):
    if not path.endswith((".json", ".idx")):
        return True
    try:
        with open(path) as f:
            json.load(f)
        return True
    except Exception:
        return False


def task_ids(path):
    try:
        return {t["id"] for t in json.load(open(path)).get("scheduledTasks", [])}
    except Exception:
        return None


def lost_tasks(newer, older, tasks_dir):
    a, b = task_ids(newer), task_ids(older)
    if a is None or b is None:
        return set()
    return {t for t in b - a if os.path.exists(os.path.join(tasks_dir, t, "SKILL.md"))}


def copy_atomic(src, dst):
    os.makedirs(os.path.dirname(dst), mode=0o700, exist_ok=True)
    st = os.stat(src)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(dst), prefix=".sync-", suffix=".tmp")
    os.close(fd)
    try:
        shutil.copyfile(src, tmp)
        os.chmod(tmp, 0o600)
        os.utime(tmp, ns=(st.st_atime_ns, st.st_mtime_ns))
        os.replace(tmp, dst)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def repair_symlink(path, root, dry=False):
    """Replace the symlink `path` (inside `root`) with a real folder holding a copy of what it pointed at.
    The target is only read. os.unlink on a symlink removes the link, never the target."""
    if not os.path.islink(path):
        return False
    real = os.path.realpath(path)
    rel = os.path.relpath(path, root)
    if dry:
        print(f"would repair symlinked folder {rel} (-> {real})")
        return True
    tmp = path + ".repair-tmp"
    if tmp.endswith(".repair-tmp") and os.path.isdir(tmp) and not os.path.islink(tmp):
        shutil.rmtree(tmp)      # left over from an interrupted repair
    if os.path.isdir(real):
        shutil.copytree(real, tmp, symlinks=False)   # copy2: mtimes kept, so "newest wins" still holds
        n = sum(len(f) for _, _, f in os.walk(tmp))
        how = f"copied {n} files from {real}"
    else:
        os.makedirs(tmp, mode=0o700)
        how = f"the link was dangling ({real}), started an empty folder"
    os.unlink(path)
    os.rename(tmp, path)
    log(f"repaired symlinked account folder {rel}: {how}")
    return True


def run(root, tasks_dir, dry=False):
    dirs = [os.path.join(root, f) for f in FOLDERS]
    for d in dirs:
        for p in (os.path.dirname(d), d):
            if os.path.islink(p):
                try:
                    repair_symlink(p, root, dry=dry)
                except OSError as ex:
                    log(f"skip run: could not repair symlinked folder {p}: {ex}")
                    return 2
        if (os.path.islink(d) and dry) or not os.path.isdir(d):
            if not dry:
                log(f"skip run: {d} is not a real folder")
            return 2
    listing = [files_under(d) for d in dirs]
    names = set().union(*listing)
    copied = blocked = 0
    # The app deletes a session by removing local_<id>.json and writing deleted_<id>.
    # Mirror that: never copy a tombstoned session file, and set leftover copies aside.
    dead = {n[len("deleted_"):] for n in names if n.startswith("deleted_")}
    for rel in sorted(names):
        if rel.startswith("local_") and rel.endswith(".json") and rel[len("local_"):-len(".json")] in dead:
            for i, d in enumerate(dirs):
                if rel in listing[i]:
                    if dry:
                        print(f"would set aside deleted session {rel} in {FOLDERS[i][:8]}")
                    else:
                        os.makedirs(TRASH, exist_ok=True)
                        shutil.move(os.path.join(d, rel), os.path.join(TRASH, f"{FOLDERS[i][:8]}-{rel}"))
                        log(f"set aside deleted session {rel} from {FOLDERS[i][:8]}")
            continue
        best = max(range(len(dirs)), key=lambda i: listing[i].get(rel, -1))
        src = os.path.join(dirs[best], rel)
        if not valid_json(src):
            continue
        for i, d in enumerate(dirs):
            if i == best or listing[i].get(rel, -1) >= listing[best][rel]:
                continue
            dst = os.path.join(d, rel)
            if rel == "scheduled-tasks.json" and os.path.exists(dst):
                lost = lost_tasks(src, dst, tasks_dir)
                if lost:
                    blocked += 1
                    log(f"BLOCKED spreading {FOLDERS[best][:8]} task list to {FOLDERS[i][:8]}: it lacks {sorted(lost)}")
                    continue
            if dry:
                print(f"would copy {rel}: {FOLDERS[best][:8]} -> {FOLDERS[i][:8]}")
            else:
                copy_atomic(src, dst)
            copied += 1
    if copied:
        log(f"synced {copied} file copies, blocked {blocked}{' (dry run)' if dry else ''}")
    return 1 if blocked else 0


if __name__ == "__main__":
    a = sys.argv[1:]
    root = a[a.index("--root") + 1] if "--root" in a else ROOT
    tdir = a[a.index("--tasks-dir") + 1] if "--tasks-dir" in a else TASKS_DIR
    sys.exit(run(root, tdir, dry="--dry-run" in a))
