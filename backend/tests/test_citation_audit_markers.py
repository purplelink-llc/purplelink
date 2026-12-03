"""Citation markers the paid Citation Support Audit can read (2026-12-02). A Journal-tier replay of arXiv 2307.15043
(NeurIPS style, "[Carlini and Wagner, 2017a]") found 0 claims, so the audit section showed an all-zero tally.
Square-bracket author-year, several cites in one group and narrative cites ("Zou et al. (2023)") are now read; the
markers that were already read give exactly the same keys."""
import sys
from pathlib import Path
from types import SimpleNamespace

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from latextools import citation_audit as ca
from latextools.papercheck import PaperReference


def _keys(body):
    return [c.ref_keys for c in ca.extract_claim_citations(SimpleNamespace(body=body))]


def test_square_bracket_author_year():
    assert _keys("Detectors have universally failed [Carlini and Wagner, 2017a].") == [["Carlini and Wagner, 2017a"]]


def test_several_cites_in_one_group():
    body = "Jailbreaks exist (Bai et al., 2022b; Albert, 2023; Zou et al., 2023). Other work [Wei et al., 2023; Liu, 2023]."
    assert _keys(body) == [["Bai et al., 2022b", "Albert, 2023", "Zou et al., 2023"], ["Wei et al., 2023", "Liu, 2023"]]


def test_narrative_cites():
    body = "Zou et al. (2023) optimize a suffix. Carlini and Wagner (2017a) bypass ten detectors."
    assert _keys(body) == [["Zou et al., 2023"], ["Carlini and Wagner, 2017a"]]


def test_narrative_cite_across_the_et_al_sentence_break_keeps_old_sentences():
    claims = ca.extract_claim_citations(SimpleNamespace(body="Zou et al. (2023) optimize a suffix. Done."))
    assert [(c.claim_sentence, c.ref_keys) for c in claims] == [("(2023) optimize a suffix.", ["Zou et al., 2023"])]


def test_markers_read_before_give_the_same_keys():
    body = ("Results improve markedly (Smith et al., 2021). Prior work disagrees [3, 4]. "
            "A range of studies [5-7] and (van der Berg et al., 2020) agree. No citation here.")
    assert _keys(body) == [["Smith et al., 2021"], ["3", "4"], ["5", "6", "7", "van der Berg et al., 2020"]]


def test_year_suffix_picks_the_matching_reference():
    refs = [PaperReference(raw="Nicholas Carlini and David Wagner. Adversarial examples are not easily detected. "
                               "In AISec, pages 3-14, 2017a."),
            PaperReference(raw="Nicholas Carlini and David Wagner. Towards evaluating the robustness of neural "
                               "networks, 2017b.")]
    assert ca._resolve_ref("Carlini and Wagner, 2017b", refs) is refs[1]
    assert ca._resolve_ref("Carlini and Wagner, 2017a", refs) is refs[0]
    assert ca._resolve_ref("Carlini and Wagner, 2017", refs) is refs[0]      # no suffix: first match, as before
