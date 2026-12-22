"""Paper Review reads what it says it reads (2026-12-21): every reference is looked up, the text after the reference
list (appendices, tables) reaches the reviewers, and the report names anything that was not read. Real multi-page PDFs
go through the real extractor and pipeline; only the outside calls (model, CrossRef, page rendering) are stubbed."""
import asyncio
import json

import pytest

from latextools import citation_audit as ca
from latextools import papercheck as pc

FILL = "The treatment group was compared with the control group on each of the outcome measures we took"
COVERAGE = "## What this review did not read"


def make_pdf(lines, per=58):
    pages = [lines[i:i + per] for i in range(0, len(lines), per)]
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages)))
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", f"<< /Type /Pages /Count {len(pages)} /Kids [{kids}] >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for i, page in enumerate(pages):
        text = " ".join("(%s) Tj T*" % l.replace("\\", "").replace("(", "\\(").replace(")", "\\)") for l in page)
        s = f"BT /F1 9 Tf 12 TL 50 750 Td {text} ET"
        objs += [f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {5 + 2 * i} 0 R "
                 "/Resources << /Font << /F1 3 0 R >> >> >>", f"<< /Length {len(s)} >>\nstream\n{s}\nendstream"]
    out, offsets = b"%PDF-1.4\n", []
    for n, obj in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n{obj}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    return out + f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()


def ref(i):
    return f"[{i}] Smith, J. A study of thing number {i} in firms. Journal of Things, 2015. doi:10.1234/thing.{i}"


def paper(n_body, n_refs, after=()):
    lines = ["A Long Study Of Many Things In Organizations", "Abstract", "We study many things.", "1 Introduction"]
    lines += [f"MIDMARKER our regression omitted the control variable {i}" if i == int(n_body * .72) else FILL
              for i in range(n_body)]
    return make_pdf(lines + ["References"] + [ref(i) for i in range(1, n_refs + 1)] + list(after))


APPENDIX = ["Appendix A. Survey instrument", "APPXMARKER the scale had an alpha of 0.31"] + [FILL] * 5


@pytest.fixture
def review(monkeypatch):
    """Run a PDF through the pipeline. Returns (result, panel prompts, synthesis prompt, references looked up)."""
    def run(pdf, status=lambda i: "verified", tier="standard", findings="[]"):
        panel, synthesis, looked = [], [], []

        async def message(client, *, system, user_content, on_truncated=None, **k):
            if system == pc.L4_SYSTEM:
                synthesis.append(str(user_content[0]["text"]))
                return "# Manuscript Review\nbody"
            panel.append("".join(b.get("text", "") for b in user_content) if isinstance(user_content, list)
                         else str(user_content))
            return findings

        async def look(client, r):
            looked.append(r.doi)
            return {"raw": r.raw, "doi": r.doi, "status": status(int(r.doi.rsplit(".", 1)[1])), "method": "doi"}

        async def yes(*a, **k):
            return True

        async def audit(*a, **k):
            return ca._empty_audit()

        monkeypatch.setattr(pc, "_anthropic_message", message)
        monkeypatch.setattr(pc, "_prewarm_cache", yes)
        monkeypatch.setattr(pc, "render_pages_as_images", lambda b, max_pages=0: [b"x"])
        monkeypatch.setattr(pc, "_crossref_lookup", look)
        monkeypatch.setattr(ca, "run_citation_audit", audit)
        result = asyncio.run(pc.run_review_pipeline(pdf, "general", tier=tier))
        return result, panel, "\n".join(synthesis), looked
    return run


# ------------------------------------------------------------------------------------------------ end to end

def test_a_short_paper_is_read_whole_and_gets_no_coverage_section(review):
    result, panel, synthesis, looked = review(paper(400, 40))
    assert result["status"] == "done" and len(looked) == 40
    assert "MIDMARKER" in synthesis and COVERAGE not in result["result_md"]


def test_every_reference_is_looked_up(review):
    result, _, _, looked = review(paper(300, 150))
    assert len(set(looked)) == 150
    assert COVERAGE not in result["result_md"]


@pytest.mark.parametrize("tier", ["standard", "deep"])
def test_the_appendix_reaches_every_reviewer_and_the_synthesis(review, tier):
    result, panel, synthesis, looked = review(paper(300, 30, APPENDIX), tier=tier)
    reviewers = [p for p in panel if "<manuscript_body>" in p]
    assert len(reviewers) >= len(pc.PERSONA_PROMPTS)
    assert all("APPXMARKER" in p for p in reviewers) and "APPXMARKER" in synthesis
    assert len(looked) == 30 and COVERAGE not in result["result_md"]


def test_a_quote_from_the_appendix_counts_as_found(review):
    finding = json.dumps([{"title": "Low reliability", "severity": "major",
                           "claim_quoted": "the scale had an alpha of 0.31", "evidence": "Appendix A"}])
    _, _, synthesis, _ = review(paper(300, 30, APPENDIX), findings=finding)
    assert '"quote_found":true' in synthesis and '"quote_found":false' not in synthesis


def test_a_paper_past_every_limit_says_what_was_not_read(review, monkeypatch):
    monkeypatch.setattr(pc, "REVIEW_MAX_REFERENCES", 80, raising=False)
    monkeypatch.setattr(pc, "REVIEW_MAX_APPENDIX_CHARS", 3_000, raising=False)
    monkeypatch.setattr(pc, "REVIEW_MAX_BODY_CHARS", 80_000, raising=False)
    result, _, _, looked = review(paper(1900, 100, APPENDIX + [FILL] * 60))
    section = result["result_md"].split(COVERAGE)[1]
    assert len(looked) == 80 and "20 of 100 references" in section
    assert "characters from the middle" in section
    assert "after the reference list" in section
    assert "first 30 of" in section


def test_bad_references_late_in_a_long_list_all_reach_the_report(review):
    result, _, synthesis, _ = review(paper(300, 300), status=lambda i: "dead_doi" if i > 60 else "verified")
    seen = synthesis + result["result_md"]
    assert [i for i in range(61, 301) if f"thing number {i} in" not in seen] == []
    # The synthesis model is given whole, parseable JSON, never a string cut in half.
    block = synthesis.split("<layer_2_citations>")[1].split("</layer_2_citations>")[0]
    assert json.loads(block[block.index("{"):block.rindex("}") + 1])["checked"] == 300


def test_references_with_no_answer_in_time_are_reported_as_not_checked(review, monkeypatch):
    monkeypatch.setattr(pc, "REVIEW_REFERENCE_SECONDS", 0.3, raising=False)

    async def slow(client, r):
        await asyncio.sleep(0 if int(r.doi.rsplit(".", 1)[1]) <= 10 else 30)
        return {"raw": r.raw, "doi": r.doi, "status": "verified", "method": "doi"}
    pdf = paper(300, 40)
    real = pc.run_layer_2_citations

    async def with_slow(client, refs, **k):
        monkeypatch.setattr(pc, "_crossref_lookup", slow)
        return await asyncio.wait_for(real(client, refs, **k), 5)
    monkeypatch.setattr(pc, "run_layer_2_citations", with_slow)
    result, *_ = review(pdf)
    assert result["status"] == "done"
    assert "30 of 40 references" in result["result_md"].split(COVERAGE)[1]
    assert result["l2_summary"]["checked"] == 10 and result["l2_summary"]["issues"] == 0


def test_a_page_whose_text_cannot_be_extracted_is_named(review, monkeypatch):
    real = pc._extract_page_text

    def broken(page):
        if page.page_number == 3:
            raise ValueError("bad page")
        return real(page)
    monkeypatch.setattr(pc, "_extract_page_text", broken)
    result, *_ = review(paper(300, 10))
    assert "page 3" in result["result_md"].split(COVERAGE)[1]


# ------------------------------------------------------------------------------------------------ other callers

def test_other_products_keep_their_limits():
    s = pc.extract_paper(paper(1200, 100, APPENDIX))
    assert len(s.references) == pc.MAX_REFERENCES_TO_REVIEW == 60 and s.n_references_total >= 100
    assert len(s.body) <= pc.MAX_BODY_CHARS and "APPXMARKER" not in s.body


# ------------------------------------------------------------------------------------------------ where the list ends

REFS = "\n".join(ref(i) for i in range(1, 9))
AY = "\n".join(f"Smith, J., and Jones, K. (20{i:02d}). A study of thing {i} in firms and what they do with it. "
               f"Journal of Things, {i}(2), 10-20." for i in range(1, 12))
PROSE = "\n".join([FILL + "."] * 12)


@pytest.mark.parametrize("heading", [
    "Appendix", "APPENDIX A", "Appendix A. Survey instrument", "Appendices", "Appendix B: Proofs of Theorem 2",
    "Online Appendix", "Supplementary Material", "Supporting Information", "Table 1. Descriptive statistics",
    "Figure 2", "About the Authors", "Acknowledgements",
])
@pytest.mark.parametrize("refs", [REFS, AY], ids=["numbered", "author-year"])
def test_text_after_the_list_is_split_off(refs, heading):
    head, tail = pc._split_back_matter(f"{refs}\n{heading}\n{PROSE}")
    assert head.strip() == refs and tail.startswith(heading)


def test_a_lettered_appendix_is_split_off():
    head, tail = pc._split_back_matter(f"{AY}\nA Proofs\n{PROSE}\nB Additional experiments\n{PROSE}")
    assert head.strip() == AY and tail.startswith("A Proofs")


@pytest.mark.parametrize("line", [
    "A Survey of Adversarial Examples in Text", "Appendix to the minutes of the annual meeting, 1987.",
    "Supplementary material available at the journal site.", "Table 1 of the census, Government Printing Office, 1990.",
])
def test_a_wrapped_reference_line_is_not_the_end_of_the_list(line):
    blob = f"{AY}\nZhang, W. (2020).\n{line}\nACM Transactions, 11(3), 1-41.\n{AY}\nB Tree indexes. (2001). Things."
    assert pc._split_back_matter(blob) == (blob, "")


def test_a_lettered_heading_is_not_confused_with_author_initials():
    refs = "\n".join(["Y. Bisk, A. Holtzman, and J. Thomason. Experience grounds language, 2020.",
                      "A. Turing. Computing machinery and intelligence. 1950.",
                      "B. Zoph and Q. Le. Neural architecture search, 2017."] * 3)
    head, tail = pc._split_back_matter(f"{refs}\nA ADDITIONAL ANALYSIS\n{PROSE}\nB TEST DETAILS\n{PROSE}")
    assert head == refs and tail.startswith("A ADDITIONAL")


# ------------------------------------------------------------------------------------------------ entries in the list

@pytest.mark.parametrize("label", ["[ABC+{y:02d}]", "[Bai et al., 20{y:02d}]"])
def test_labelled_entries_are_split_one_by_one(label):
    refs = [f"{label.format(y=i)} Smith, J., Jones, K., Brown, T., and\nKaplan, J. (20{i:02d}). A study of thing {i}\n"
            f"in firms. Journal of Things, 20{i:02d}." for i in range(1, 21)]
    assert len(pc._split_references("\n".join(refs))) == 20


def test_one_entry_with_a_hundred_authors_does_not_end_the_list():
    def entry(i, authors):
        return f"{authors}. A long study of thing\nnumber {i} in firms and what they do\nwith it. Journal of Things, 2020."
    crowd = ",\n".join(f"Firstname Lastname{chr(97 + i % 26)}" for i in range(120))
    refs = "\n".join(entry(i, crowd if i == 4 else "Jane Smith and Kim Jones") for i in range(1, 31))
    assert len(pc._split_references(refs)) == 30
