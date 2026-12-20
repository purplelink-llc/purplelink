"""Role editing from the page: view, diff, save, history, revert. Private roles only (~/.purplelink/office/roles).

What the page may change: a role's brief and a short list of presentation fields. Everything else in the file is
policy (tools, cwd, shifts, queue jobs, pr_branches, room, unblock, id...) and is carried over byte for byte from the
file on disk; a save that would alter it is refused. The DENY list lives in office.py and is not in any role file, so
no edit here can touch it. Every save first copies the old file into roles-history/<id>/ (outside the roles folder,
so the daemon never loads a history copy as a role), and a revert is itself a save with its own snapshot.
"""
import difflib
import hashlib
import re
import time
from pathlib import Path

import routing

ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")
EDITABLE = ("name", "title", "persona", "hue", "breed", "outfit")
LOCKED_NOTE = ("tools", "cwd", "shifts", "queue_jobs", "pr_branches", "room", "unblock", "id", "model", "self_start", "partners")
KEEP = 50                      # history copies kept per role
BRIEF_MAX = 30000
FIELD_MAX = 300
CHECKS = {
    "name": re.compile(r"[^\n:]{1,40}"), "title": re.compile(r"[^\n]{1,100}"), "persona": re.compile(r"[^\n]{0,300}"),
    "hue": re.compile(r"\d{1,3}"), "breed": re.compile(r"[a-z]{3,20}"), "outfit": re.compile(r"[a-z]{3,20}"),
}


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def child(folder, name):
    """The entry of `folder` called exactly `name`, found by listing the folder. No path is built from the caller's
    text, so nothing the caller sends can point outside the folder."""
    try:
        return next((p for p in Path(folder).iterdir() if p.name == name), None)
    except OSError:
        return None


def role_path(home, rid):
    """The private role file for an id, or None. Names are validated, then the resolved path is checked."""
    if not ID.fullmatch(rid or ""):
        return None
    d = (Path(home) / "roles").resolve()
    p = child(d, f"{rid}.md")
    if p is None or p.is_symlink() or not p.is_file():
        return None
    return p


def split(text):
    if not text.startswith("---"):
        raise ValueError("the role file has no frontmatter")
    _, fm, body = text.split("---", 2)
    return fm, body


def fields_of(fm):
    out = {}
    for line in fm.strip().splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            out[k.strip()] = v.strip()
    return out


def view(home, rid, role=None):
    p = role_path(home, rid)
    if not p:
        return None
    text = p.read_text()
    fm, body = split(text)
    f = fields_of(fm)
    return {"id": rid, "hash": sha(text), "editable": {k: f.get(k, "") for k in EDITABLE},
            "locked": {k: f.get(k, "") for k in LOCKED_NOTE if k in f}, "brief": body.strip(),
            "mtime": p.stat().st_mtime, "history": history(home, rid)}


def build(text, changes, brief):
    """The new file text: policy lines untouched, editable lines replaced, the brief replaced."""
    fm, body = split(text)
    changes = {k: str(v).strip() for k, v in (changes or {}).items()}
    for k, v in changes.items():
        if k not in EDITABLE:
            raise ValueError(f"'{k}' cannot be changed from the page")
        if k == "hue" and v.isdigit() and not 0 <= int(v) <= 360:
            raise ValueError("hue is 0 to 360")
        if len(v) > FIELD_MAX or not CHECKS[k].fullmatch(v):
            raise ValueError(f"'{k}' is not valid")
    if brief is None:
        new_body = body
    else:
        brief = str(brief).replace("\r\n", "\n").strip()
        if not brief or len(brief) > BRIEF_MAX:
            raise ValueError(f"the brief must be 1 to {BRIEF_MAX} characters")
        new_body = "\n\n" + brief + "\n"
    lines, seen = [], set()
    for line in fm.split("\n"):
        k = line.split(":", 1)[0].strip() if ":" in line else None
        if k in changes:
            lines.append(f"{k}: {changes[k]}")
            seen.add(k)
        else:
            lines.append(line)
    extra = [f"{k}: {v}" for k, v in changes.items() if k not in seen and v != ""]
    if extra:
        while lines and not lines[-1].strip():
            lines.pop()
        lines += extra + [""]
    return "---" + "\n".join(lines) + "---" + new_body


def check_locked(old, new):
    """Policy lines must be identical in both texts; the only lines allowed to differ are the editable keys."""
    fo, fn = fields_of(split(old)[0]), fields_of(split(new)[0])
    for k in set(fo) | set(fn):
        if k not in EDITABLE and fo.get(k) != fn.get(k):
            raise ValueError(f"'{k}' is set by the system and cannot be changed here")


def check_never(old, new):
    """The brief's 'never ...' sentences and draft-only limits feed the routing never-list. An edit may add rules but
    not drop one: that stays a hand edit of the file."""
    lost = routing.derive_never(split(old)[1]) - routing.derive_never(split(new)[1])
    if lost:
        raise ValueError("this edit would remove a 'never' rule (" + ", ".join(sorted(lost))
                         + "). Those limits can only be loosened by editing the role file by hand")


def diff(old, new, label="role"):
    return "".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True), f"{label} (now)",
                                        f"{label} (after)", n=1))


def preview(home, rid, base, changes, brief):
    p = role_path(home, rid)
    if not p:
        raise KeyError("no private role with that id")
    old = p.read_text()
    if base and base != sha(old):
        raise ValueError("the role changed since you opened it; reload it")
    new = build(old, changes, brief)
    check_locked(old, new)
    check_never(old, new)
    return {"diff": diff(old, new, rid), "changed": new != old, "hash": sha(old)}


def history_dir(home, rid, create=False):
    base = Path(home) / "roles-history"
    if create:
        base.mkdir(parents=True, exist_ok=True)
    if not ID.fullmatch(rid or ""):
        return None
    d = child(base, rid)
    rp = role_path(home, rid) if create else None
    if d is None and rp is not None:
        (base / rp.stem).mkdir(exist_ok=True)     # rp.stem comes from a directory listing, not from the caller
        d = child(base, rid)
    return d if d is not None and d.is_dir() and not d.is_symlink() else None


def history(home, rid):
    d = history_dir(home, rid)
    if d is None:
        return []
    out = []
    for f in sorted(d.glob("*.md"), reverse=True)[:KEEP]:
        out.append({"id": f.stem, "t": f.stat().st_mtime, "bytes": f.stat().st_size})
    return out


def _snapshot(home, rid, text):
    d = history_dir(home, rid, create=True)
    if d is None:
        raise ValueError("no history folder for that role")
    name = f"{time.strftime('%Y%m%d-%H%M%S')}-{sha(text)[:8]}"
    (d / f"{name}.md").write_text(text)
    for old in sorted(d.glob("*.md"), reverse=True)[KEEP:]:
        old.unlink(missing_ok=True)
    return name


def _write(p, text):
    tmp = p.with_name("." + p.name + ".tmp")
    tmp.write_text(text)
    tmp.replace(p)


def save(home, rid, base, changes, brief, parse):
    """Apply a save. `parse` is office.parse_role, used to prove the file still reads back as a role."""
    p = role_path(home, rid)
    if not p:
        raise KeyError("no private role with that id")
    old = p.read_text()
    if not base or base != sha(old):
        raise ValueError("the role changed since you opened it; reload it")
    new = build(old, changes, brief)
    check_locked(old, new)
    check_never(old, new)
    if new == old:
        return {"ok": True, "changed": False, "hash": sha(old)}
    probe = p.with_name("." + p.name + ".probe")
    probe.write_text(new)
    try:
        parse(probe)
    finally:
        probe.unlink(missing_ok=True)
    snap = _snapshot(home, rid, old)
    _write(p, new)
    return {"ok": True, "changed": True, "hash": sha(new), "snapshot": snap}


def revert(home, rid, version, base, parse):
    p = role_path(home, rid)
    if not p or not re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{8}", version or ""):
        raise KeyError("no such role or version")
    hd = history_dir(home, rid)
    src = child(hd, f"{version}.md") if hd is not None else None
    if src is None or not src.is_file() or src.is_symlink():
        raise KeyError("no such version")
    old, new = p.read_text(), src.read_text()
    if not base or base != sha(old):
        raise ValueError("the role changed since you opened it; reload it")
    check_locked(old, new)       # a history copy can never bring back different policy lines
    check_never(old, new)
    probe = p.with_name("." + p.name + ".probe")
    probe.write_text(new)
    try:
        parse(probe)
    finally:
        probe.unlink(missing_ok=True)
    _snapshot(home, rid, old)
    _write(p, new)
    return {"ok": True, "changed": new != old, "hash": sha(new)}


def version_text(home, rid, version):
    if not ID.fullmatch(rid or "") or not re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{8}", version or ""):
        return None
    hd = history_dir(home, rid)
    f = child(hd, f"{version}.md") if hd is not None else None
    return f.read_text() if f is not None and f.is_file() and not f.is_symlink() else None
