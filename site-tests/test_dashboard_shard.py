"""dashboard_shard: the shards must rebuild the trimmed bundle exactly, keep every line short, and plan only changes."""
import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("dashboard_shard", HERE.parent / "scripts/gated-tasks/dashboard_shard.py")
ds = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ds)


def _bundle():
    daily = [{"date": f"2026-{m:02d}-{d:02d}", "views": m * 100 + d, "note": "x" * 40} for m in (10, 11, 12) for d in (1, 15, 28)]
    return {
        "traffic_daily": sorted(daily * 20, key=lambda r: r["date"]),                                 # dated, in order, big enough to split by month
        "unordered": [{"date": "2026-12-01", "v": 1}, {"date": "2026-10-01", "v": 2}, {"date": "2026-11-01", "v": 3}] * 200,
        "scorecard": {"asOf": "2026-12-14", "tabs": {"a": {"rows": [{"t": "y" * 300}] * 20}}},
        "social_posts": [{"date": "2026-12-13", "item": "a"}, {"date": "2026-10-01", "item": "old"}],
        "sg_videos": [{"id": "A|YouTube", "views": v} for v in range(25)],
        "pt_series": [{"s": "x", "d": "2026-12-01", "split": "oos"}, {"s": "x", "d": "2026-12-01", "split": "is"}],
        "analysis_causal": [{"id": 1, "date": "2026-12-10", "verdict": "Not measurable here", "reason": "r" * 50},
                            {"id": 2, "date": "2026-09-01", "verdict": "Not measurable here", "reason": "r"},
                            {"id": 3, "date": "2026-09-01", "verdict": "No clear shift", "reason": "kept"}],
    }


def _build(tmp, bundle):
    (tmp / "data").mkdir(parents=True)
    (tmp / "data/all.json").write_text(json.dumps(bundle))
    (tmp / "data/fused_summary.json").write_text(json.dumps({"rows": {"r": "z" * 3000}}))
    (tmp / "data/traffic_daily.json").write_text("[]")
    (tmp / "index.html").write_text("<!doctype html><p>x</p>")
    return tmp


def test_shards_rebuild_trimmed_bundle(tmp_path):
    root = _build(tmp_path / "b", _bundle())
    ds.shard(root)
    got = ds.load_shards(root)
    assert got == ds.trim(_bundle())
    assert not (root / "data/all.json").exists() and not (root / "data/traffic_daily.json").exists()
    m = json.loads((root / "data/index.json").read_text())
    assert len(m["traffic_daily"]) == 3 and m["unordered"] == ["s/unordered.json"]
    assert json.loads((root / "data/fused_summary.json").read_text()) == {"rows": {"r": "z" * 3000}}


def test_big_undated_list_is_cut_in_order(tmp_path):
    big = {"pt_fills": [{"s": f"z{i % 7}", "v": "p" * 200} for i in range(1500)]}
    root = _build(tmp_path / "c", big)
    ds.shard(root)
    m = json.loads((root / "data/index.json").read_text())
    assert len(m["pt_fills"]) > 1 and all(p.startswith("s/pt_fills/part-") for p in m["pt_fills"])
    assert ds.load_shards(root) == big
    assert all((root / "data" / p).stat().st_size <= ds.PART_MAX + 5000 for p in m["pt_fills"])


def test_trim_rules():
    t = ds.trim(_bundle())
    assert [r["item"] for r in t["social_posts"]] == ["a"]
    assert len(t["sg_videos"]) == 10 and t["sg_videos"][0]["views"] == 24
    assert [r["split"] for r in t["pt_series"]] == ["oos"]
    assert [r["id"] for r in t["analysis_causal"]] == [1, 3] and "reason" not in t["analysis_causal"][0]


def test_lines_short_and_valid():
    v = {"k": [{"a": "q" * 900, "b": list(range(400))}] * 5, "s": "w" * 5000}
    text = ds.dumps_lines(v)
    assert json.loads(text) == v
    assert all(len(line) <= ds.LINE_MAX or line.lstrip().startswith('"') for line in text.splitlines())


def test_plan_sends_only_changes(tmp_path):
    a = _build(tmp_path / "a", _bundle())
    ds.shard(a)
    state = ds.build_files(a)
    b2 = _bundle()
    b2["traffic_daily"] = b2["traffic_daily"] + [{"date": "2026-12-30", "views": 1, "note": "n"}]
    b = _build(tmp_path / "b", b2)
    ds.shard(b)
    p = ds.plan(b, state)
    sent = [f for x in p["dataBatches"] for f in x["files"]]
    assert sent == ["data/s/traffic_daily/2026-12.json"]           # closed months did not change
    assert p["final"]["files"] == ["index.html"] and p["final"]["remove"] == []
    state["data/all.json"] = "old"
    assert ds.plan(b, state)["final"]["remove"] == []   # only the owner may delete, so dropped paths are listed
    assert ds.plan(b, state)["final"]["stale"] == ["data/all.json"]


def test_plan_caps_page_code_batches_and_keeps_the_switch_files_last(tmp_path):
    root = _build(tmp_path / "b", _bundle())
    ds.shard(root)
    (root / "js").mkdir()
    for name, size in {"big": 270_000, "a": 150_000, "b": 120_000, "c": 60_000, "d": 40_000}.items():
        (root / f"js/{name}.js").write_text("x" * size)
    p = ds.plan(root, {})
    assert sorted(p["final"]["files"]) == ["data/index.json", "index.html"]
    assert all(x["bytes"] <= ds.BATCH_BYTES or len(x["files"]) == 1 for x in p["dataBatches"])
    sent = [f for x in p["dataBatches"] for f in x["files"]] + p["final"]["files"]
    assert sorted(sent) == sorted(ds.build_files(root))   # every changed file exactly once


def _page(root, code):
    """A build with one stylesheet and scripts; code: {name: text}."""
    (root / "js").mkdir(parents=True)
    for name, text in code.items():
        (root / name).write_text(text)
    tags = [f'<link rel="stylesheet" href="{n}?v=1">' if n.endswith(".css") else f'<script src="{n}?v=1"></script>' for n in code]
    (root / "index.html").write_text('<script src="https://cdn.example/d3.min.js"></script>' + "".join(tags))
    return root


def _loads(site):
    """What a visitor's page runs: the content of every file the served index.html names, in order."""
    return [site[m[0]] for m in ds.CODE_REF.finditer(site["index.html"])]


def _files(root):
    return {p.relative_to(root).as_posix(): p.read_text() for p in root.rglob("*") if p.is_file()}


def test_changed_code_never_overwrites_a_file_the_live_page_loads(tmp_path):
    site, state, live, most = {}, {}, "", 0
    v = {"app.css": "css1", "js/01.js": "one1", "js/02.js": "two1"}
    edits = [{}, {"js/02.js": "two2"}, {}, {"js/02.js": "two3", "app.css": "css2"}, {"js/02.js": "two2"}, {"js/01.js": "one2", "js/02.js": "two4"}]
    for k, edit in enumerate(edits):
        v = {**v, **edit}
        for crash in (True, False):     # first a run that stops before the final batch, then one that finishes
            root = _page(tmp_path / f"{k}{crash}", v)
            ds.slot_code(root, state, live)
            p = ds.plan(root, state)
            before = _loads(site) if "index.html" in site else None
            files = _files(root)
            assert p["final"]["files"] == ["index.html"]
            sent = [f for b in p["dataBatches"] for f in b["files"]]
            assert len(sent) == (len(edit) if k else 3)          # only what changed is sent
            for f in sent:
                site[f] = files[f]
                assert before is None or _loads(site) == before  # visitors still get the old page, whole
            if not crash:
                site["index.html"] = files["index.html"]
                assert _loads(site) == list(v.values())          # and then the new one, whole
                state, live = ds.build_files(root), files["index.html"]
        most = max(most, len(site))
    assert most <= 1 + 2 * len(v)                                # never more than two copies of a file
    assert "https://cdn.example/d3.min.js" in site["index.html"]


def test_oversize_names_only_files_that_outgrow_a_reader(tmp_path):
    root = _page(tmp_path / "a", {"js/ok.js": "x" * 270_000, "js/big.js": "x" * 450_000})
    assert ds.oversize(root) == [("js/big.js", 450_000)]
