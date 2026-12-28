"""Paper Review: a layer that fails is named in the report, a failed deep-pass reviewer keeps its first-pass findings,
an unreadable figure-scan reply is a failed scan, and non-English reference headings are found (2026-12-11 baseline
against the pipeline with a stubbed model client). A review where every layer ran is returned unchanged."""
import asyncio
import json

import pytest

from latextools import papercheck as pc


# ---------------------------------------------------------------------------- degradation_notes

OK_L1 = {"status": "ok", "findings": []}
OK_L2 = {"checked": 3, "verified": 2, "issues": [{"status": "not_found"}], "retractions": []}


def test_nothing_failed_means_no_section():
    assert pc.degradation_notes(l1=OK_L1, l2=OK_L2) == ""
    # an ordinary unverified reference (not a service failure) is not a degraded layer
    assert pc.degradation_notes(l1=OK_L1, l2={"checked": 1, "issues": [{"status": "weak_match"}]}) == ""


def test_each_failed_part_is_named():
    out = pc.degradation_notes(
        l1={"status": "error"},
        l2={"checked": 10, "issues": [{"status": "network_error"}, {"status": "crossref_unavailable"}, {"status": "dead_doi"}]},
        anonymity_failed=True, compliance_failed=True, annotation_failed=True,
    )
    assert out.startswith("## Parts of this review that could not be completed")
    assert "figure and table scan did not run" in out
    assert "2 of 10 references could not be looked up" in out
    assert "anonymity check could not be completed" in out
    assert "journal compliance check could not be completed" in out
    assert "annotated PDF could not be produced" in out


def test_skipped_scan_is_named():
    assert "no pages could be rendered" in pc.degradation_notes(l1={"status": "skipped"}, l2=OK_L2)


# ---------------------------------------------------------------------------- pipeline

OK_PANEL = [{"persona": k, "findings": [], "status": "ok"} for k in pc.PERSONA_PROMPTS]


def _structure():
    return pc.PaperStructure(title="T", abstract="A", body="Body text of the paper. " * 40, page_count=3,
                             references=[pc.PaperReference(raw="Ref one 2020.", title="Ref one", year="2020")],
                             n_references_total=1)


@pytest.fixture
def pipeline(monkeypatch):
    """run_review_pipeline with every model-backed layer replaced; returns a function taking per-layer overrides."""
    import latextools.citation_audit as ca
    import latextools.pdf_annotate as pa
    import latextools.journals as jn

    def run(l1=None, l2=None, annotate_raises=False, anonymity_raises=False, compliance_raises=False, **kw):
        monkeypatch.setattr(pc, "extract_paper", lambda pdf, **k: _structure())

        async def _l1(client, pdf, domain): return l1 or dict(OK_L1)
        async def _l2(client, refs, **k): return l2 or {"checked": 1, "verified": 1, "issues": [], "retractions": []}
        async def _audit(client, structure): return {"audited": 0, "skipped": 0, "by_verdict": {}, "findings": []}
        async def _l3(client, structure, a, b, c): return {"panel": OK_PANEL, "merged_findings": [], "n_findings": 0, "n_high_consensus": 0}
        async def _l4(client, structure, a, b, c, **k): return {"status": "ok", "markdown": "# Review\n\nBODY\n"}
        async def _anon(client, structure):
            if anonymity_raises: raise RuntimeError("down")
            return {"leaks": []}
        monkeypatch.setattr(pc, "run_layer_1_vision", _l1)
        monkeypatch.setattr(pc, "run_layer_2_citations", _l2)
        monkeypatch.setattr(ca, "run_citation_audit", _audit)
        monkeypatch.setattr(pc, "run_layer_3_personas", _l3)
        monkeypatch.setattr(pc, "run_layer_4_rectify", _l4)
        monkeypatch.setattr(pc, "render_pages_as_images", lambda *a, **k: [])
        import latextools.paperreview_extras as pe
        monkeypatch.setattr(pe, "run_anonymity_check", _anon)
        monkeypatch.setattr(jn, "check_compliance",
                            (lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x"))) if compliance_raises else (lambda *a, **k: {"ok": True}))
        monkeypatch.setattr(pa, "annotate_pdf",
                            (lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x"))) if annotate_raises else (lambda *a, **k: b"%PDF-1.4 x"))
        return asyncio.run(pc.run_review_pipeline(b"%PDF", "general", **kw))
    return run


def test_a_review_where_everything_ran_is_unchanged(pipeline):
    final = pipeline(anonymity_check=True, journal_pack={"name": "J"})
    assert final["status"] == "done"
    assert final["result_md"] == "# Review\n\nBODY\n"
    assert final["layer_status"]["l2"] == "ok" and final["layer_status"]["annotation"] == "ok"


def test_failed_layers_are_named_in_the_delivered_report(pipeline):
    final = pipeline(l1={"status": "error", "findings": []}, annotate_raises=True, anonymity_raises=True,
                     compliance_raises=True, anonymity_check=True, journal_pack={"name": "J"})
    md = final["result_md"]
    assert md.startswith("# Review\n\nBODY\n")
    for part in ("figure and table scan did not run", "anonymity check could not be completed",
                 "journal compliance check could not be completed", "annotated PDF could not be produced"):
        assert part in md
    assert final["status"] == "done"          # the report is still delivered; the customer is told what is missing


def test_an_anonymity_check_that_reports_error_is_not_read_as_clean(pipeline, monkeypatch):
    import latextools.paperreview_extras as pe
    seen = {}

    async def failed(client, structure): return {"status": "error", "leaks": []}
    async def l4(client, structure, a, b, c, **k):
        seen["anonymity"] = k.get("anonymity")
        return {"status": "ok", "markdown": "# Review\n"}
    final = pipeline(anonymity_check=True)           # sets up the stubs, then override the two that matter
    monkeypatch.setattr(pe, "run_anonymity_check", failed)
    monkeypatch.setattr(pc, "run_layer_4_rectify", l4)
    final = asyncio.run(pc.run_review_pipeline(b"%PDF", "general", anonymity_check=True))
    assert seen["anonymity"] is None
    assert "anonymity check could not be completed" in final["result_md"]


def test_a_clean_anonymity_result_is_passed_on_unchanged(pipeline, monkeypatch):
    import latextools.paperreview_extras as pe
    seen = {}

    async def clean(client, structure): return {"status": "ok", "leaks": [], "n_total": 0}
    async def l4(client, structure, a, b, c, **k):
        seen["anonymity"] = k.get("anonymity")
        return {"status": "ok", "markdown": "# Review\n"}
    pipeline(anonymity_check=True)
    monkeypatch.setattr(pe, "run_anonymity_check", clean)
    monkeypatch.setattr(pc, "run_layer_4_rectify", l4)
    final = asyncio.run(pc.run_review_pipeline(b"%PDF", "general", anonymity_check=True))
    assert seen["anonymity"] == {"status": "ok", "leaks": [], "n_total": 0}
    assert final["result_md"] == "# Review\n"


def test_reference_service_outage_is_named_and_layer_marked_degraded(pipeline):
    l2 = {"checked": 4, "verified": 0, "issues": [{"status": "network_error"}] * 4, "retractions": []}
    final = pipeline(l2=l2)
    assert "4 of 4 references could not be looked up" in final["result_md"]
    assert final["layer_status"]["l2"] == "degraded"


# ---------------------------------------------------------------------------- figure scan reply

def _l1(monkeypatch, reply):
    async def msg(client, **kw): return reply
    monkeypatch.setattr(pc, "_anthropic_message", msg)
    monkeypatch.setattr(pc, "render_pages_as_images", lambda *a, **k: [b"png"])
    return asyncio.run(pc.run_layer_1_vision(None, b"%PDF", "general"))


def test_unreadable_figure_scan_reply_is_a_failed_scan(monkeypatch):
    assert _l1(monkeypatch, "I could not analyse this.")["status"] == "error"


def test_empty_array_is_a_clean_scan(monkeypatch):
    assert _l1(monkeypatch, "[]") == {"status": "ok", "findings": []}


def test_a_cut_off_reply_keeps_its_complete_findings(monkeypatch):
    one = {"page": 1, "type": "presentation", "severity": "minor", "where": "Figure 1", "observation": "x", "recommendation": "y"}
    cut = "[" + json.dumps(one) + ', {"page": 2, "type": "presen'
    out = _l1(monkeypatch, cut)
    assert out["status"] == "ok" and len(out["findings"]) == 1


# ---------------------------------------------------------------------------- deep pass

def _first_pass():
    panel = [{"persona": k, "findings": [{"issue": f"first pass finding from {k}", "persona": k}], "status": "ok"}
             for k in pc.PERSONA_PROMPTS]
    return {"panel": panel}


def test_failed_deep_pass_keeps_the_first_pass_findings(monkeypatch):
    failing = next(iter(pc.PERSONA_PROMPTS))

    async def deep2(client, key, prompt, structure, l1, l2, others, domain):
        if key == failing:
            return {"persona": key, "findings": [], "status": "error"}
        return {"persona": key, "findings": [{"issue": f"second pass {key}", "persona": key}], "status": "ok"}
    monkeypatch.setattr(pc, "_run_one_persona_deep", deep2)
    out = asyncio.run(pc.run_layer_3_deep_pass(None, _structure(), {}, {}, _first_pass(), "general"))
    by = {e["persona"]: e for e in out["panel"]}
    assert by[failing]["findings"][0]["issue"] == f"first pass finding from {failing}"
    assert by[failing]["status"] == "ok" and by[failing]["note"] == "deep_pass_failed"
    other = [k for k in pc.PERSONA_PROMPTS if k != failing][0]
    assert by[other]["findings"][0]["issue"] == f"second pass {other}"       # a working second pass still replaces


def _failed_deep_pass(monkeypatch, first_status):
    async def deep(client, key, prompt, structure, l1, l2, others, domain):
        return {"persona": key, "findings": [], "status": "error"}
    monkeypatch.setattr(pc, "_run_one_persona_deep", deep)
    first = {"panel": [{"persona": k, "findings": [], "status": first_status} for k in pc.PERSONA_PROMPTS]}
    return asyncio.run(pc.run_layer_3_deep_pass(None, _structure(), {}, {}, first, "general"))


def test_failed_deep_pass_keeps_a_first_pass_that_found_nothing(monkeypatch):
    # That reviewer did read the paper, so it counts as an answer (2026-12-21).
    out = _failed_deep_pass(monkeypatch, "ok")
    assert all(e["status"] == "ok" and e["note"] == "deep_pass_failed" for e in out["panel"])


def test_a_reviewer_that_failed_both_passes_stays_failed(monkeypatch):
    out = _failed_deep_pass(monkeypatch, "error")
    assert all(e["status"] == "error" for e in out["panel"])


# ---------------------------------------------------------------------------- reference headings

@pytest.mark.parametrize("heading", ["References", "Bibliography", "Literatur", "Literaturverzeichnis", "Références",
                                     "Bibliographie", "Referencias", "Bibliografía", "Bibliografia", "Referências",
                                     "Riferimenti", "Literatuur", "参考文献", "7 Literatur", "Literatur:"])
def test_reference_headings_in_several_languages_are_found(heading):
    assert pc._bibliography_heading_split(heading) is not None


@pytest.mark.parametrize("line", ["The literature on this topic is large.", "Literature review", "Results", "9 References 32",
                                  "Literaturübersicht und Hypothesen"])
def test_body_lines_are_still_not_headings(line):
    assert pc._bibliography_heading_split(line) is None


def _panel(answered):
    return [{"persona": k, "findings": [], "status": "ok" if i < answered else "error"}
            for i, k in enumerate(pc.PERSONA_PROMPTS)]


@pytest.mark.parametrize("answered,status", [(7, "done"), (6, "done"), (4, "done"), (3, "error"), (0, "error")])
def test_a_review_needs_most_of_its_panel(pipeline, monkeypatch, answered, status):
    pipeline()

    async def _l3(client, structure, a, b, c):
        return {"panel": _panel(answered), "merged_findings": [], "n_findings": 0, "n_high_consensus": 0}
    monkeypatch.setattr(pc, "run_layer_3_personas", _l3)
    final = asyncio.run(pc.run_review_pipeline(b"%PDF", "general"))
    assert final["status"] == status
    if status == "error":
        assert final["error"] == "review_incomplete" and not final["result_md"]
    else:
        assert ("of the 7 reviewers did not return findings" in final["result_md"]) is (answered < 7)


@pytest.mark.parametrize("l4", [{"status": "ok", "markdown": ""}, {"status": "ok", "markdown": " \n"},
                                {"status": "error", "markdown": ""}])
def test_an_empty_synthesis_is_not_a_review(pipeline, monkeypatch, l4):
    pipeline()

    async def _l4(*a, **k): return dict(l4)
    monkeypatch.setattr(pc, "run_layer_4_rectify", _l4)
    final = asyncio.run(pc.run_review_pipeline(b"%PDF", "general"))
    assert final["status"] == "error" and final["error"] == "review_incomplete" and not final["result_md"]
