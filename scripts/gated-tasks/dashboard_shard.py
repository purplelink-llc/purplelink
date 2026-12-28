#!/usr/bin/env python3
"""Split the dashboard's data bundle into small files and plan batched publishes (2026-12-14).

Installed next to dashboard_stage.py as ~/.purplelink/bin/dashboard_shard.py; dashboard_stage.py imports it.

Why: since 2026-12-14 the Artifact publish tool sends only files the publishing session has read in full. The page's
data/all.json (2.8 MB, 181 datasets) changes every night, so no single run could publish it. Now:

    shard ROOT   trim the bundle (the rules in TRIM below), write one file per dataset under data/s/ (long daily series
                 one file per month, so closed months never change again), list them in data/index.json, and rewrite
                 every other data/*.json with short lines. data/all.json and the untrimmed per-dataset copies are
                 removed from ROOT. Every line stays under LINE_MAX characters so a reader can read a file in full.
    plan ROOT STATE
                 compare ROOT with STATE (path -> sha256 of what was last published) and print the batches: data
                 batches of at most BATCH_BYTES each, then batches of changed page code and summary files under the
                 same cap (a bigger file goes alone), then one small final batch (data/index.json and index.html).
                 The final batch switches the page over, so it goes last.
    slot_code ROOT STATE LIVE_INDEX (called by prep)
                 give every changed js/css file its spare name, so nothing the live page loads is overwritten.

Nothing here deletes outside ROOT, and in ROOT only data/all.json and data/<dataset>.json.
"""
import datetime as dt
import hashlib
import json
import re
import sys
from pathlib import Path

LINE_MAX = 1500          # characters per line in every file this writes
BATCH_BYTES = 200_000    # one reader reads at most this much in full
MONTH_SPLIT_MIN = 12_000 # a dated series smaller than this stays one file
PART_MAX = 150_000       # an undated list bigger than this is cut into consecutive parts (order kept)
FILE_WARN = 400_000      # a single file cannot be split over readers; see oversize()
FINAL_FILES = ("data/index.json", "index.html")   # published last: together they switch the page to the new build
ID_RE = re.compile(r"^[a-z0-9_]+$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}")


# ---------------------------------------------------------------- trim (owner-approved 2026-12-14)

def _days_before(ref, days):
    return (dt.date.fromisoformat(ref[:10]) - dt.timedelta(days=days)).isoformat()


def trim(bundle):
    """Return a copy of the bundle with the four approved cuts. Datasets not named here pass through unchanged."""
    b = dict(bundle)
    ac = b.get("analysis_causal")
    if isinstance(ac, list) and ac:
        dates = [str(r.get("date") or "")[:10] for r in ac if isinstance(r, dict) and DATE_RE.match(str(r.get("date") or ""))]
        if dates:
            cut = _days_before(max(dates), 45)
            short = ("id", "date", "area", "what", "verdict", "group")
            out = []
            for r in ac:
                if not isinstance(r, dict) or r.get("verdict") != "Not measurable here":
                    out.append(r)                      # every readable / earlier-review row stays whole
                elif str(r.get("date") or "")[:10] >= cut:
                    out.append({k: r.get(k) for k in short})
            b["analysis_causal"] = out
    ps = b.get("pt_series")
    if isinstance(ps, list):
        b["pt_series"] = [r for r in ps if isinstance(r, dict) and r.get("split") == "oos"]  # the chart draws oos only
    sv = b.get("sg_videos")
    if isinstance(sv, list):
        by = {}
        for r in sv:
            by.setdefault(r.get("id") if isinstance(r, dict) else None, []).append(r)
        # each account's 10 most-viewed, plus every video from its last 8 days (the Video stats board names the best new
        # video of the week; 2026-12-14 the trim had dropped it and the board named a 0-view post instead)
        posted = [str((r or {}).get("posted") or "") for r in sv if isinstance(r, dict) and DATE_RE.match(str(r.get("posted") or ""))]
        recent = _days_before(max(posted), 8) if posted else None
        keep = []
        for k in by:
            top = sorted(by[k], key=lambda r: -((r or {}).get("views") or 0))
            keep += top[:10] + [r for r in top[10:] if recent and isinstance(r, dict) and str(r.get("posted") or "") >= recent]
        b["sg_videos"] = keep
    sp = b.get("social_posts")
    if isinstance(sp, list) and sp:
        dates = [str(r.get("date") or "") for r in sp if isinstance(r, dict) and DATE_RE.match(str(r.get("date") or ""))]
        if dates:
            cut = _days_before(max(dates), 30)
            b["social_posts"] = [r for r in sp if isinstance(r, dict) and str(r.get("date") or "")[:10] >= cut]
    return b


# ---------------------------------------------------------------- short-line JSON

def _c(v):
    return json.dumps(v, separators=(",", ":"), ensure_ascii=False)


def dumps_lines(v, ind=""):
    """Valid JSON, same parse as json.dumps(v), with no line longer than LINE_MAX unless one scalar is longer."""
    one = _c(v)
    if len(one) + len(ind) <= LINE_MAX or not isinstance(v, (list, dict)) or not v:
        return ind + one
    nxt = ind + " "
    if isinstance(v, list):
        return ind + "[\n" + ",\n".join(dumps_lines(x, nxt) for x in v) + "\n" + ind + "]"
    parts = []
    for k, x in v.items():
        head = nxt + _c(k) + ":"
        body = dumps_lines(x, nxt)
        parts.append(head + body[len(nxt):] if len(_c(x)) + len(head) <= LINE_MAX else head + "\n" + body)
    return ind + "{\n" + ",\n".join(parts) + "\n" + ind + "}"


def write_json_lines(path, v):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dumps_lines(v) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- shard

def _month_key(rows):
    """'date' or 'd' when every row is a dict with a YYYY-MM-DD value there and the rows are in date order."""
    for key in ("date", "d"):
        if not all(isinstance(r, dict) and DATE_RE.match(str(r.get(key) or "")) for r in rows):
            continue
        ds = [r[key][:10] for r in rows]
        if ds == sorted(ds) or ds == sorted(ds, reverse=True):
            return key
    return None


def shard(root):
    root = Path(root)
    data = root / "data"
    bundle = json.loads((data / "all.json").read_text(encoding="utf-8"))
    if not isinstance(bundle, dict):
        raise RuntimeError("data/all.json is not an object")
    bundle = trim(bundle)
    manifest, nfiles = {}, 0
    for i, v in bundle.items():
        if not ID_RE.match(i):
            raise RuntimeError(f"dataset id {i!r} is not a safe file name")
        key = _month_key(v) if isinstance(v, list) and len(v) > 1 and len(_c(v)) > MONTH_SPLIT_MIN else None
        if key:
            months, paths = {}, []
            for r in v:
                m = r[key][:7]
                if m not in months:
                    months[m] = []
                    paths.append(f"s/{i}/{m}.json")
                months[m].append(r)
            for m, rows in months.items():
                write_json_lines(data / "s" / i / f"{m}.json", rows)
            manifest[i] = paths
        elif isinstance(v, list) and len(_c(v)) > PART_MAX:
            parts, cur, size = [], [], 0
            for r in v:
                n = len(_c(r)) + 2
                if cur and size + n > PART_MAX:
                    parts.append(cur)
                    cur, size = [], 0
                cur.append(r)
                size += n
            parts.append(cur)
            manifest[i] = []
            for k, rows in enumerate(parts, 1):
                write_json_lines(data / "s" / i / f"part-{k:02d}.json", rows)
                manifest[i].append(f"s/{i}/part-{k:02d}.json")
        else:
            write_json_lines(data / "s" / f"{i}.json", v)
            manifest[i] = [f"s/{i}.json"]
        nfiles += len(manifest[i])
    # The summary files the fused rows read directly keep their names; only their line layout changes.
    for f in sorted(data.glob("*.json")):
        if f.name == "all.json" or f.stem in bundle:
            f.unlink()
        else:
            write_json_lines(f, json.loads(f.read_text(encoding="utf-8")))
    write_json_lines(data / "index.json", manifest)
    check(root, bundle)
    return {"datasets": len(manifest), "files": nfiles}


def load_shards(root):
    data = Path(root) / "data"
    manifest = json.loads((data / "index.json").read_text(encoding="utf-8"))
    out = {}
    for i, paths in manifest.items():
        parts = [json.loads((data / p).read_text(encoding="utf-8")) for p in paths]
        out[i] = parts[0] if len(parts) == 1 else [r for p in parts for r in p]
    return out


def check(root, want=None):
    """The shards, read back the way the page reads them, must equal the trimmed bundle; and no line is too long."""
    got = load_shards(root)
    if want is not None and _c(got) != _c(want):
        bad = [k for k in want if _c(got.get(k)) != _c(want[k])]
        raise RuntimeError("shards do not rebuild the trimmed bundle: " + ", ".join(bad[:10]))
    for f in (Path(root) / "data").rglob("*.json"):
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if len(line) > LINE_MAX and not line.lstrip().startswith('"'):
                raise RuntimeError(f"{f.relative_to(root)} line {n} is {len(line)} characters")
    return got


# ---------------------------------------------------------------- plan

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def build_files(root):
    root = Path(root)
    return {p.relative_to(root).as_posix(): sha(p) for p in sorted(root.rglob("*"))
            if p.is_file() and not any(part.startswith(".") for part in p.relative_to(root).parts)}


def oversize(root):
    """[(path, bytes)] of files that are growing towards what one reader can hold, largest first. Measured on
    2026-12-27: a reader's context is about 55K tokens plus 0.7 per byte, so 270 KB took 204K and 2.0 MB could not
    fit in 1M. The warning comes at 400 KB (about 335K tokens), long before a file stops being publishable."""
    root = Path(root)
    big = [(p.relative_to(root).as_posix(), p.stat().st_size) for p in root.rglob("*") if p.is_file()]
    return sorted((x for x in big if x[1] > FILE_WARN), key=lambda x: -x[1])


CODE_REF = re.compile(r'(?<=["\'])((?:js/)?[\w\-]+)(\.b)?(\.(?:js|css))(?=[?"\'])')


def slot_code(root, state, live_index):
    """Two names per code file (js/05.js and js/05.b.js). A file that changed is renamed in ROOT to the name the live
    page does not load, and ROOT/index.html is pointed at it; an unchanged file keeps its live name. Code can then go
    out over many batches, and a run can stop half way, while the live page keeps loading its own old files until
    index.html (final batch) switches everything at once. At most two copies of a file ever exist on the artifact.
    state: {path: sha256} of the last recorded publish; live_index: the text of its index.html ("" when unknown)."""
    root = Path(root)
    idx = root / "index.html"
    live = {m[1] + m[3]: m[0] for m in CODE_REF.finditer(live_index)}
    moved = {}

    def pick(m):
        base = m[1] + m[3]
        spare = m[1] + ".b" + m[3]
        if m[2] or not (root / base).is_file() and base not in moved:
            return m[0]                                    # not one of ours (or already a spare name)
        if base not in moved:
            cur = live.get(base)
            keep = cur and state.get(cur) == sha(root / base)
            name = cur if keep else (spare if cur == base else base)
            if name != base:
                (root / base).rename(root / name)
            moved[base] = name
        return moved[base]

    idx.write_text(CODE_REF.sub(pick, idx.read_text(encoding="utf-8")), encoding="utf-8")
    return moved


def plan(root, state):
    """Batches for one publish. state: {path: sha256} as last published (empty when unknown: everything is sent)."""
    root = Path(root)
    now = build_files(root)
    changed = [p for p, h in now.items() if state.get(p) != h or p == "index.html"]
    size_of = {p: (root / p).stat().st_size for p in changed}
    data_batches, cur, size = [], [], 0
    final, other = [], []
    for p in changed:
        if p.startswith("data/s/"):
            n = size_of[p]
            if cur and size + n > BATCH_BYTES:
                data_batches.append(cur)
                cur, size = [], 0
            cur.append(p)
            size += n
        elif p in FINAL_FILES:
            final.append(p)
        else:
            other.append(p)
    if cur:
        data_batches.append(cur)
    # Page code and summaries used to sit in the final batch whatever their size. On 2026-12-27 that was 2.0 MB, more
    # than one reader can hold ("Prompt is too long"), so they are packed under the same cap, biggest file first.
    packed = []   # [bytes, files]
    for p in sorted(other, key=lambda q: (-size_of[q], q)):
        slot = next((b for b in packed if b[0] + size_of[p] <= BATCH_BYTES), None)
        if slot is None:
            packed.append([size_of[p], [p]])
        else:
            slot[0] += size_of[p]
            slot[1].append(p)
    data_batches += [files for _, files in packed]
    # Files the new build no longer has. They are NOT removed: only the page's owner may delete a file, and the
    # app switches between accounts in the organization, so a final batch carrying a removal is refused for every
    # account but the owner's (2026-12-15: build 20261215T093603Z-nightly refused, HTTP 404). Nothing references a
    # dropped path any more, so leaving it costs only a little space; "stale" lists them for a by-hand cleanup.
    stale = sorted(p for p in state if p not in now and p.startswith("data/"))
    remove = []
    sizes = lambda ps: sum(size_of[p] for p in ps)
    return {"root": str(root),
            "dataBatches": [{"files": b, "bytes": sizes(b)} for b in data_batches],
            "final": {"files": final, "bytes": sizes(final), "remove": remove, "stale": stale},
            "totalBytes": sizes(changed)}


READ_CHUNK = 34_000      # bytes per Read call: about 22K tokens, under the Read tool's 25K-token cap per call


def reads(plan_doc, batch):
    """The exact Read calls for one batch: [{file_path, offset, limit}], every line of every file covered once.
    A reader issues them all in one message, so the batch costs one round of context instead of one per file."""
    root = Path(plan_doc["root"])
    pl = plan_doc["plan"]
    files = pl["final"]["files"] if batch == "final" else pl["dataBatches"][int(batch) - 1]["files"]
    out = []
    for f in files:
        lines = (root / f).read_bytes().split(b"\n")
        if lines and lines[-1] == b"":
            lines.pop()
        start, size = 1, 0
        for n, line in enumerate(lines, 1):
            size += len(line) + 1
            if size >= READ_CHUNK or n == len(lines):
                out.append({"file_path": str(root / f), "offset": start, "limit": n - start + 1})
                start, size = n + 1, 0
        if not lines:
            out.append({"file_path": str(root / f), "offset": 1, "limit": 1})
    return {"root": str(root), "buildId": plan_doc["buildId"], "files": files, "reads": out,
            "longLines": [f for f in files if any(len(l) > 1900 for l in (root / f).read_bytes().split(b"\n"))]}


def main(argv):
    if len(argv) >= 3 and argv[1] == "shard":
        print(json.dumps(shard(argv[2])))
        return 0
    if len(argv) >= 4 and argv[1] == "plan":
        state = json.loads(Path(argv[3]).read_text()) if Path(argv[3]).is_file() else {}
        print(json.dumps(plan(argv[2], state), indent=1))
        return 0
    if len(argv) >= 4 and argv[1] == "reads":
        print(json.dumps(reads(json.loads(Path(argv[2]).read_text()), argv[3])))
        return 0
    if len(argv) >= 3 and argv[1] == "check":
        check(argv[2])
        print("ok")
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
