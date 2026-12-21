"""lwyl_gate: a clean sourced Short passes; each rule has a case that must fail."""
import copy, datetime as dt, importlib.util, sys
from pathlib import Path

spec = importlib.util.spec_from_file_location("lwyl_gate", Path(__file__).resolve().parents[1] / "scripts" / "lwyl_gate.py")
g = importlib.util.module_from_spec(spec); sys.modules["lwyl_gate"] = g; spec.loader.exec_module(g)
TODAY = dt.date(2026, 12, 6)
URL = "https://liftwhileyoulose.com/learn/muscle-after-stopping-ozempic/"
BASE = {
    "slug": "after-the-shot", "kind": "lwyl-short", "title": "What the trial found after people stopped the shot",
    "description": "Education, not medical advice.\nSource: the STEP 1 extension.\n#glp1 #strengthtraining",
    "meta": {"cards": [{"big": "2/3 came back", "sub": "of lost weight, in one big trial"}]},
    "scenes": [
        {"narration": "Stopped the shot? In one big trial, two thirds of the weight came back."},
        {"narration": "People lost seventeen percent of their weight. A year after stopping, they were down only five point six."},
        {"narration": "Ask your prescriber. This is education, not medical advice."}],
    "facts": [
        {"type": "sourced", "spoken": "two thirds", "url": URL, "fetched": "2026-12-05", "quote": "about two-thirds of lost weight regained"},
        {"type": "sourced", "spoken": "seventeen percent", "url": URL, "fetched": "2026-12-05", "quote": "17.3"},
        {"type": "sourced", "spoken": "five point six", "url": URL, "fetched": "2026-12-05", "quote": "5.6"}]}


def run(mut=None, ledger=()):
    sb = copy.deepcopy(BASE)
    if mut: mut(sb)
    return g.check(sb, set(ledger), TODAY)


def test_clean_passes():
    assert run() == ([], [])


def test_uncovered_number_fails():
    bad, _ = run(lambda s: s["facts"].pop(2)); assert any("five" in b for b in bad)


def test_stale_page_fails():
    bad, _ = run(lambda s: s["facts"][0].update(fetched="2026-11-20")); assert any("re-read" in b for b in bad)


def test_missing_source_fails():
    bad, _ = run(lambda s: s["facts"][0].pop("url")); assert any("https url" in b for b in bad)


def test_banned_wording_fails():
    for w in ("Take a 5 mg dose", "melt fat fast", "use code SAVE", "game-changer"):
        bad, _ = run(lambda s, w=w: s["scenes"][1].update(narration=s["scenes"][1]["narration"] + " " + w)); assert bad, w


def test_drug_name_in_title_fails():
    bad, _ = run(lambda s: s.update(title="Semaglutide: what happens")); assert any("drug name" in b for b in bad)


def test_disclaimer_required():
    bad, _ = run(lambda s: s["scenes"][-1].update(narration="Ask your prescriber.")); assert any("not medical advice" in b for b in bad)


def test_illustration_needs_review_and_peptide_needs_review():
    def ill(s):
        s["scenes"][0]["narration"] += " Do five chair stands."
        s["facts"].append({"type": "illustration", "spoken": "five chair stands"})
    bad, rev = run(ill); assert not bad and rev
    bad, rev = run(lambda s: s["scenes"][0].update(narration="Peptides are everywhere. Two thirds came back.")); assert not bad and any("peptide" in r for r in rev)


def test_ledger_blocks_repeat():
    bad, _ = run(ledger=["after-the-shot"]); assert any("already published" in b for b in bad)
