"""Build a Word document with the parts real manuscripts have: a Zotero-style field citation, a symbol, a
hyperlink, an OMML equation, a bold run boundary inside a sentence and a table. Used by test_prose_docx.py."""

import copy
import io

from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from docx.opc.constants import RELATIONSHIP_TYPE as RT

W = nsdecls("w")
M = 'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"'
R = nsdecls("r")


def _run(text, bold=False):
    rpr = "<w:rPr><w:b/></w:rPr>" if bold else ""
    return f'<w:r {W}>{rpr}<w:t xml:space="preserve">{text}</w:t></w:r>'


def build(with_revision=False) -> bytes:
    d = Document()
    d.add_heading("Introduction", 1)
    p1 = d.add_paragraph()
    for x in [
        _run("Phishing costs grew to $2.9 billion in 2023 "),
        f'<w:r {W}><w:fldChar w:fldCharType="begin"/></w:r>',
        f'<w:r {W}><w:instrText xml:space="preserve"> ADDIN ZOTERO_ITEM CSL_CITATION {{"citationID":"a1"}} </w:instrText></w:r>',
        f'<w:r {W}><w:fldChar w:fldCharType="separate"/></w:r>',
        _run("(FBI, 2024)"),
        f'<w:r {W}><w:fldChar w:fldCharType="end"/></w:r>',
        _run(". "),
        _run("It is important to note that", bold=True),
        _run(" attackers exploit trust, highlighting the importance of awareness."),
    ]:
        p1._p.append(parse_xml(x))
    rid = d.part.relate_to("https://example.org/archive", RT.HYPERLINK, is_external=True)
    p2 = d.add_paragraph()
    for x in [
        _run("This study serves as a crucial foundation for later work"),
        f'<w:r {W}><w:sym w:font="Symbol" w:char="F061"/></w:r>',
        _run(". The data are at "),
        f'<w:hyperlink {W} {R} r:id="{rid}"><w:r><w:t>our archive</w:t></w:r></w:hyperlink>',
        _run(", and the loss "),
        f'<m:oMath {M}><m:r><m:t>L=x+y</m:t></m:r></m:oMath>',
        _run(" plays a pivotal role in training."),
    ]:
        p2._p.append(parse_xml(x))
    p3 = d.add_paragraph("We collected 4,210 emails, which stands as a testament to the scale of the problem.")
    if with_revision:
        ins = parse_xml(f'<w:ins {W} w:id="900" w:author="Coauthor" w:date="2026-01-01T00:00:00Z">'
                        f'<w:r><w:t xml:space="preserve"> Coauthor text.</w:t></w:r></w:ins>')
        p3._p.append(ins)
    t = d.add_table(rows=1, cols=2)
    t.cell(0, 0).text = "It is worth noting that this cell is left alone."
    d.add_paragraph("Results serve as a key step forward.")
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()
