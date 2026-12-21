"""Wording Review Word output: tracked changes that accept to the rewrite and reject to the original, comments, and
no damage to fields, links, equations or symbols."""

import io
import os
import sys
import zipfile

from docx import Document
from docx.oxml.ns import qn

sys.path.insert(0, os.path.dirname(__file__))
import prose_fixture  # noqa: E402

from latextools import prose_docx as D  # noqa: E402

OBJ = D.OBJ


def _view(p, accept):
    """The paragraph's text as Word shows it after Accept All (accept=True) or Reject All (accept=False)."""
    out = []
    for el in p.iter():
        anc = el.getparent()
        in_ins = in_del = False
        while anc is not None and anc is not p:
            in_ins |= anc.tag == qn("w:ins")
            in_del |= anc.tag == qn("w:del")
            anc = anc.getparent()
        if accept and in_del or not accept and in_ins:
            continue
        if el.tag in (qn("w:t"), qn("w:delText")):
            out.append(el.text or "")
        elif el.tag == qn("w:sym"):
            out.append(OBJ)
        elif el.tag.endswith("}oMath"):
            out.append(OBJ)
    return "".join(out)


def _edit(paras, i, old, new, note="tell"):
    t = paras[i]["text"]
    s = t.index(old)
    return {"para": i, "start": s, "end": s + len(old), "new": new, "note": note}


SRC = prose_fixture.build()
PARAS = D.paragraphs(SRC)
EDITS = [
    _edit(PARAS, 1, "Phishing costs grew", "Phishing losses grew"),
    _edit(PARAS, 1, "It is important to note that attackers exploit trust, highlighting the importance of awareness.",
          "Attackers exploit trust."),
    _edit(PARAS, 2, "This study serves as a crucial foundation for later work", "This study is a foundation for later work"),
    _edit(PARAS, 2, "plays a pivotal role in training.", "matters in training."),
    _edit(PARAS, 3, "We collected 4,210 emails, which stands as a testament to the scale of the problem.",
          "We collected 4,210 emails."),
    _edit(PARAS, 4, "Results serve as a key step forward.", "Results are a step forward."),
]
INTENDED = {
    1: "Phishing losses grew to $2.9 billion in 2023 (FBI, 2024). Attackers exploit trust.",
    2: f"This study is a foundation for later work{OBJ}. The data are at our archive, and the loss {OBJ} matters in training.",
    3: "We collected 4,210 emails.",
    4: "Results are a step forward.",
}


def test_text_the_model_sees():
    assert PARAS[1]["text"].startswith("Phishing costs grew to $2.9 billion in 2023 (FBI, 2024). It is important")
    assert "ZOTERO" not in PARAS[1]["text"]
    assert PARAS[2]["text"].count(OBJ) == 2 and "our archive" in PARAS[2]["text"]
    assert all("cell is left alone" not in p["text"] for p in PARAS)


def test_tracked_changes_accept_to_the_rewrite_and_reject_to_the_original():
    out, stats = D.apply(SRC, EDITS, "track")
    assert stats == {"tracked": 6, "commented": 0, "skipped": 0}
    doc = Document(io.BytesIO(out))
    for i, p in enumerate(doc.paragraphs):
        assert _view(p._p, accept=False) == PARAS[i]["text"].replace(OBJ, OBJ), i
        assert _view(p._p, accept=True) == INTENDED.get(i, PARAS[i]["text"]), i
    x = zipfile.ZipFile(io.BytesIO(out)).read("word/document.xml").decode()
    assert "ZOTERO_ITEM" in x and 'w:fldCharType="end"' in x and "L=x+y" in x and "our archive" in x
    assert 'w:author="Wording Review"' in x
    assert "Coauthor" not in x
    # the bold run that held "It is important to note that" keeps its bold in the struck text
    assert x.count("<w:b/>") >= 1


def test_edit_that_would_split_a_citation_field_becomes_a_comment_and_leaves_text_untouched():
    ed = _edit(PARAS, 1, "2023 (FBI, 2024). It", "2023 (FBI 2024). It")
    out, stats = D.apply(SRC, [ed], "track")
    assert stats == {"tracked": 0, "commented": 1, "skipped": 0}
    doc = Document(io.BytesIO(out))
    p = doc.paragraphs[1]._p
    assert _view(p, True) == _view(p, False) == PARAS[1]["text"]
    assert p.find(qn("w:ins")) is None and p.find(qn("w:del")) is None
    c = zipfile.ZipFile(io.BytesIO(out)).read("word/comments.xml").decode()
    assert "Suggested: 2023 (FBI 2024). It" in c and "field, note or image" in c


def test_comment_mode_leaves_every_word_alone():
    out, stats = D.apply(SRC, EDITS, "comment")
    assert stats == {"tracked": 0, "commented": 6, "skipped": 0}
    doc = Document(io.BytesIO(out))
    for i, p in enumerate(doc.paragraphs):
        assert _view(p._p, True) == PARAS[i]["text"]
    z = zipfile.ZipFile(io.BytesIO(out))
    assert z.read("word/comments.xml").decode().count("<w:comment ") == 6
    assert "comments+xml" in z.read("[Content_Types].xml").decode()


def test_comment_ids_do_not_collide_on_a_second_pass():
    once, _ = D.apply(SRC, EDITS[:2], "comment")
    twice, _ = D.apply(once, EDITS[2:4], "comment")
    c = zipfile.ZipFile(io.BytesIO(twice)).read("word/comments.xml").decode()
    import re
    ids = re.findall(r'<w:comment [^>]*w:id="(\d+)"', c)
    assert len(ids) == 4 and len(set(ids)) == 4


def test_bad_offsets_are_skipped_not_applied():
    out, stats = D.apply(SRC, [{"para": 1, "start": 5, "end": 9999, "new": "x"},
                               {"para": 77, "start": 0, "end": 3, "new": "x"}], "track")
    assert stats == {"tracked": 0, "commented": 0, "skipped": 2}


def test_pending_revisions_are_counted():
    assert D.pending_revisions(SRC) == 0
    assert D.pending_revisions(prose_fixture.build(with_revision=True)) == 1


def test_comment_that_starts_inside_a_field_anchors_to_the_paragraph_not_lost():
    # A suggestion whose span starts inside a citation field cannot be split there; it used to be skipped silently.
    ed = _edit(PARAS, 1, "FBI, 2024). It is important", "FBI, 2024). Notably")
    for mode in ("comment",):
        out, stats = D.apply(SRC, [ed], mode)
        assert stats == {"tracked": 0, "commented": 1, "skipped": 0}, (mode, stats)
        doc = Document(io.BytesIO(out))
        p = doc.paragraphs[1]._p
        assert _view(p, True) == _view(p, False) == PARAS[1]["text"]
        z = zipfile.ZipFile(io.BytesIO(out))
        assert "Suggested: FBI, 2024). Notably" in z.read("word/comments.xml").decode()
        x = z.read("word/document.xml").decode()
        assert x.count("<w:commentRangeStart") == x.count("<w:commentRangeEnd") == x.count("<w:commentReference") == 1
