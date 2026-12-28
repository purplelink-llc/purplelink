"""Growing the office from the page: new workers, new floors, skills on a role.

Pure helpers: validation, the standard tool kit, floors and skills on disk, and the text of a new role file. office.py
does the locking, writes the file and swaps the new worker into the running office. Every create is page only (the
office page's Origin, plus the token), like Approve; the MCP server has no tool for it.
"""
import json
import os
import re
import time
import unicodedata
from pathlib import Path

import autopilot as ap

# A department painting a new floor borrows until it has its own. All share the STUDIO plan in office.js.
TEMPLATES = {"marketing": "Marketing floor", "video": "Video studio", "game": "Game studio", "lab": "Research lab",
             "back": "Back office"}
BREEDS = ("golden", "aussie", "basset", "beagle", "bernese", "bulldog", "collie", "corgi", "dachshund", "dalmatian",
          "husky", "jackrussell", "labrador", "poodle", "pug", "samoyed", "schnauzer", "shepherd")
OUTFITS = ("quarterzip", "turtleneck", "cableknit", "argyle", "blazer", "cardigan", "mustard", "blackturtle", "henley",
           "flannel", "hoodie", "tweed", "labcoat", "vest", "fleece", "apron", "safetyglasses", "lanyard", "denim")
# Ids that mean something else: the CEO, task origins, folders the office keeps in its home.
RESERVED = {"ben", "all", "project", "projects", "roles", "art-src", "digest", "office", "manager", "new", "none"}
MAX_SEEDS = 20

# Tool groups, so the page can offer six switches instead of seventy patterns. Order matters: first match wins.
GROUPS = [
    ("web", "Search the web", lambda p: p in ("WebSearch", "WebFetch")),
    ("github", "Read GitHub", lambda p: p.startswith("Bash(gh ")),
    ("git", "Branch and commit locally", lambda p: p.startswith("Bash(git ")),
    ("edit", "Edit files", lambda p: p in ("Edit", "Write", "NotebookEdit")
        or re.match(r"^Bash\((mkdir|touch|cp|mv|rm|ln):", p) is not None),
    ("run", "Run scripts and tests", lambda p: re.match(r"^Bash\((python3?|pytest|node|npm|npx|make|swift|xcodebuild|"
                                                       r"bash|sh|uv|pip3?):", p) is not None),
    ("read", "Read files", lambda p: True),
]
GROUP_LABEL = {k: v for k, v, _ in GROUPS}
PRESETS = {"reader": ("read", "web"), "editor": ("read", "web", "edit"),
           "builder": ("read", "web", "edit", "run", "git", "github")}
# The kit when grants.json holds nothing yet: what every worker could always do.
FALLBACK_KIT = ["Read", "Grep", "Glob", "WebSearch", "WebFetch", "Edit", "Write", "Bash(ls:*)", "Bash(git status:*)",
                "Bash(git diff:*)", "Bash(git log:*)"]

LINE = re.compile(r"^[^\x00-\x1f\x7f  |]*$")


def group_of(pattern):
    return next(k for k, _, f in GROUPS if f(pattern))


def kit(home):
    """The standard kit: kit.json in the office home when present, else the patterns every role was given in
    grants.json. Never-grantable patterns are dropped either way."""
    home = Path(home)
    pats = None
    try:
        pats = json.loads((home / "kit.json").read_text())
    except (OSError, ValueError):
        try:
            adds = [set(e.get("add") or []) for e in json.loads((home / "grants.json").read_text()).values()]
            if adds:
                common = set.intersection(*adds)
                first = next(e.get("add") for e in json.loads((home / "grants.json").read_text()).values())
                pats = [p for p in first if p in common]
        except (OSError, ValueError, StopIteration):
            pass
    if not pats:
        pats = FALLBACK_KIT
    out = []
    for p in pats:
        if isinstance(p, str) and ap.grant_check(p)[0] and p not in out:
            out.append(p)
    return out


def kit_groups(pats):
    groups = {k: [] for k, _, _ in GROUPS}
    for p in pats:
        groups[group_of(p)].append(p)
    return [{"id": k, "label": GROUP_LABEL[k], "patterns": v} for k, v in groups.items() if v]


def line(v, field, n, required=True):
    """One line of plain text: no newlines, control characters, '|' or '---' (each would reshape the frontmatter)."""
    v = str(v if v is not None else "").strip()
    if not v:
        if required:
            raise ValueError(f"{field} is empty")
        return ""
    if len(v) > n:
        raise ValueError(f"{field}: at most {n} characters")
    if not LINE.match(v) or "---" in v:
        raise ValueError(f"{field}: one plain line, no '|' or '---'")
    return v


def slug(name):
    s = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:24].strip("-")
    return s


def free_id(base, taken):
    if not re.match(r"^[a-z][a-z0-9-]{0,23}$", base or ""):
        raise ValueError("the name needs a letter a-z first")
    rid, n = base, 2
    while rid in taken or rid in RESERVED:
        rid = f"{base[:21]}-{n}"
        n += 1
    return rid


# ---------- floors ----------

def floors_path(home):
    return Path(home) / "floors.json"


def load_floors(home, builtin_ids):
    """Floors made on the page. A broken entry is skipped, never fatal: the daemon must start."""
    try:
        raw = json.loads(floors_path(home).read_text())
    except (OSError, ValueError):
        return []
    out, seen = [], set(builtin_ids)
    for f in raw if isinstance(raw, list) else []:
        if (isinstance(f, dict) and re.match(r"^[a-z][a-z0-9-]{0,23}$", str(f.get("id", "")))
                and f["id"] not in seen and f.get("art") in TEMPLATES and isinstance(f.get("name"), str)):
            out.append({"id": f["id"], "name": f["name"][:32], "art": f["art"]})
            seen.add(f["id"])
    return out


def check_floor(body, taken_ids, taken_names):
    name = line(body.get("name"), "name", 32)
    if name.lower() in taken_names:
        raise ValueError(f"there is already a floor called {name}")
    art = body.get("art") or "video"
    if art not in TEMPLATES:
        raise ValueError("unknown painting")
    rid = free_id(slug(name), taken_ids)
    return {"id": rid, "name": name, "art": art}


def save_floors(home, floors):
    write_json(floors_path(home), floors)


# ---------- skills ----------

def skill_dirs(repo):
    env = os.environ.get("OFFICE_SKILL_DIRS")
    if env:
        return [Path(p) for p in env.split(os.pathsep) if p]
    return [Path.home() / ".claude" / "skills", Path(repo) / ".claude" / "skills"]


def available_skills(repo):
    """Skill names on disk: every <dir>/<name>/SKILL.md. The page offers only these, and the server checks again."""
    names = set()
    for d in skill_dirs(repo):
        if d.is_dir():
            for p in d.glob("*/SKILL.md"):
                n = p.parent.name
                if re.match(r"^[a-z0-9][a-z0-9._-]{0,63}$", n):
                    names.add(n)
    return sorted(names)


def skills_path(home):
    return Path(home) / "skills.json"


def load_skills(home):
    try:
        d = json.loads(skills_path(home).read_text())
        return {k: [s for s in v if isinstance(s, str)] for k, v in d.items() if isinstance(v, list)}
    except (OSError, ValueError, AttributeError):
        return {}


def check_skills(names, available):
    names = [str(s).strip() for s in names or [] if str(s).strip()]
    bad = [s for s in names if s not in available]
    if bad:
        raise ValueError("no such skill: " + ", ".join(bad[:3]))
    if len(names) > 12:
        raise ValueError("at most 12 skills")
    return list(dict.fromkeys(names))


def skills_prompt(names):
    if not names:
        return ""
    return ("\nSkills: when one fits the task, load it with the Skill tool and follow it: " + ", ".join(names) + ".\n")


# ---------- workers ----------

def check_worker(body, ctx):
    """-> (role id, fields, tools, seeds, skills). ctx: roles, rooms {id: worker count}, desks, kit, skills, repo."""
    name = line(body.get("name"), "name", 24)
    if not re.match(r"^[A-Za-z][A-Za-z0-9 .'-]*$", name):
        raise ValueError("name: letters, digits, spaces, . ' and - only")
    if name.lower() in {r["name"].lower() for r in ctx["roles"].values()} | {"ben"}:
        raise ValueError(f"there is already a worker called {name}")
    title = line(body.get("title"), "job", 60)
    persona = line(body.get("persona"), "persona", 160, required=False)
    room = str(body.get("room") or "")
    if room not in ctx["rooms"]:
        raise ValueError("pick a floor")
    if ctx["rooms"][room] >= ctx["desks"]:
        raise ValueError("that floor has no free desk")
    breed = body.get("breed") or "golden"
    if breed not in BREEDS:
        raise ValueError("unknown breed")
    outfit = body.get("outfit") or "quarterzip"
    if outfit not in OUTFITS:
        raise ValueError("unknown outfit")
    brief = str(body.get("brief") or "").replace("\r\n", "\n").strip()
    if not brief:
        raise ValueError("say what it does")
    if len(brief) > 4000:
        raise ValueError("what it does: at most 4000 characters")
    if re.search(r"^\s*---\s*$", brief, re.M) or re.search(r"[\x00-\x08\x0b-\x1f\x7f]", brief):
        raise ValueError("what it does: no '---' lines or control characters")
    tools = body.get("tools")
    if tools is None:
        groups = PRESETS.get(body.get("preset") or "builder")
        if groups is None:
            raise ValueError("unknown preset")
        tools = [p for p in ctx["kit"] if group_of(p) in groups]
    tools = [str(t).strip() for t in tools]
    outside = [t for t in tools if t not in ctx["kit"]]
    if outside:
        raise ValueError("not in the standard kit: " + ", ".join(outside[:3]))
    for t in tools:
        if not ap.grant_check(t)[0]:
            raise ValueError(f"never grantable: {t}")
    if not tools:
        raise ValueError("pick at least one tool")
    seeds = [s.strip() for s in (body.get("seeds") or []) if isinstance(s, str) and s.strip()]
    if len(seeds) > MAX_SEEDS:
        raise ValueError(f"at most {MAX_SEEDS} backlog tasks")
    if any(len(s) > 500 for s in seeds):
        raise ValueError("a backlog task is over 500 characters")
    skills = check_skills(body.get("skills"), ctx["skills"])
    rid = free_id(slug(name), set(ctx["roles"]) | set(ctx.get("taken", ())))
    fields = {"id": rid, "name": name, "title": title, "room": room, "hue": sum(map(ord, rid)) * 37 % 360,
              "model": "sonnet", "breed": breed, "outfit": outfit, "persona": persona, "cwd": str(ctx["repo"]),
              "self_start": "off", "created": "page " + time.strftime("%Y-%m-%d")}
    return rid, fields, list(dict.fromkeys(tools)), seeds, skills


def role_text(fields, tools, brief):
    fm = [f"{k}: {v}" for k, v in fields.items() if v not in ("", None)]
    fm.append("tools: " + ", ".join(tools))
    return "---\n" + "\n".join(fm) + "\n---\n" + brief.strip() + "\n"


def write_json(path, data):
    path = Path(path)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(data, indent=1))
    tmp.replace(path)
