"""Wrapper around the owner's outreach_guard.py (outside the repo, never edited here). It is called as a command, as
the Mail hook and the lab sender call it. Missing guard means fail closed: nothing passes."""
import csv
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from . import config


class GuardError(RuntimeError):
    pass


def _run(args):
    g = config.guard_path()
    if not g.is_file():
        raise GuardError(f"outreach guard not found at {g}; set RF_GUARD_PATH")
    return subprocess.run([sys.executable, "-I", str(g)] + [str(a) for a in args], capture_output=True, text=True, timeout=120)


def check_rows(rows: list) -> dict:
    """rows: dicts with name, email, notes, institution. Returns {index: (status, reason)} for BLOCKED and REVIEW rows.
    Anything the guard says that cannot be read as its summary line raises, so a broken guard blocks everything."""
    if not rows:
        return {}
    with tempfile.TemporaryDirectory() as td:
        f = Path(td) / "rows.csv"
        with open(f, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=["name", "email", "notes", "institution"])
            w.writeheader()
            for r in rows:
                w.writerow({k: r.get(k, "") for k in w.fieldnames})
        p = _run(["rows", f])
    out = p.stdout.strip().splitlines()
    summ = next((l for l in reversed(out) if l.startswith("checked ")), "")
    m = re.match(r"checked (\d+), blocked (\d+), review (\d+), pass (\d+)", summ)
    if not m or int(m.group(1)) != len(rows):
        raise GuardError("guard rows output not understood: " + (p.stdout + p.stderr)[:200])
    res = {}
    for line in out:
        mm = re.match(r"(BLOCKED|REVIEW) (.*?) <(.*?)>: (.*)", line)
        if mm:
            for i, r in enumerate(rows):
                if r["name"] == mm.group(2) and (r.get("email") or "") == mm.group(3) and i not in res:
                    res[i] = (mm.group(1), mm.group(4))
                    break
    if len(res) != int(m.group(2)) + int(m.group(3)):
        raise GuardError("guard flagged rows that could not be matched back")
    return res


def lint(text: str, follow_up: bool = False) -> list:
    """The guard's copy lint on text whose two allowed links were already masked. Returns problem strings."""
    with tempfile.TemporaryDirectory() as td:
        f = Path(td) / "draft.txt"
        f.write_text(text, encoding="utf-8")
        p = _run(["lint", f, "--follow-up" if follow_up else "--first-touch"])
    probs = [l[5:] for l in p.stdout.splitlines() if l.startswith("LINT ")]
    if p.returncode not in (0, 1):
        raise GuardError("guard lint failed to run: " + (p.stdout + p.stderr)[:200])
    if p.returncode == 1 and not probs:
        raise GuardError("guard lint exited 1 without a reason")
    return probs
