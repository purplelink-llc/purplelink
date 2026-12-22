"""LaTeX to Word, "Anonymize": no part of the .docx may still name the authors.

A .docx is a zip. The author block lived in document.xml, but the names were also in the file properties, the \\thanks
text in footnotes.xml, and the e-mail links in two .rels files, none of which show in the page body. These tests search
every part. All names are made up.
"""
import io
import os
import re
import shutil
import zipfile

import pytest

from latextools import runner

# In CI a missing pandoc must fail these tests, not skip them.
pytestmark = pytest.mark.skipif(shutil.which("pandoc") is None and not os.environ.get("CI"), reason="pandoc not installed")

SECRETS = ("secretname", "otherperson", "hidden university", "hidden foundation", "hidden.edu")

BODY = r"""\begin{abstract}An abstract.\end{abstract}
\section{Introduction}Body text\footnote{An ordinary note, see \href{https://example.org/kept}{this page}.} here.
\begin{table}\caption{T}\begin{tabular}{ll}a&b\\1&2\end{tabular}\end{table}
\section{Conclusion}Done.\footnote{Second ordinary note.} See \href{https://example.org/body}{the site}.
\end{document}"""

PAPERS = {
    "article": r"""\documentclass{article}\usepackage{hyperref}
\hypersetup{pdfauthor={Jane Secretname},pdfkeywords={Secretname}}
\title{A Study\thanks{Funded by the Hidden Foundation {(grant \emph{12})} to Secretname.}}
\author{Jane Secretname\thanks{Hidden University, \href{mailto:jane@hidden.edu}{jane@hidden.edu}} \and Bob Otherperson}
\begin{document}\maketitle
""",
    "footnote in the author block": r"""\documentclass{article}\title{A Study}
\author{Jane Secretname\footnote{Hidden University, \href{mailto:jane@hidden.edu}{jane@hidden.edu}}}
\begin{document}\maketitle
""",
    "footnote in the title": r"""\documentclass{article}
\title{A Study\footnote{Funded by the Hidden Foundation, \href{https://hidden.edu/grant}{grant 12}.}}
\author{Jane Secretname}\begin{document}\maketitle
""",
    "running heads": r"""\documentclass{llncs}\begin{document}\title{A Study}\titlerunning{A Study}
\authorrunning{J. Secretname}\author{Jane Secretname\orcidID{0000-0001-0000-0000}}\institute{Hidden University}
\maketitle\markboth{Secretname et al.}{A Study}
""",
    "authblk": r"""\documentclass{article}\usepackage{authblk}\title{A Study}
\author[1]{Jane Secretname\thanks{Corresponding: jane@hidden.edu}}\affil[1]{Hidden University}
\begin{document}\maketitle
""",
    "IEEEtran": r"""\documentclass{IEEEtran}\title{A Study}
\author{\IEEEauthorblockN{Jane Secretname}\IEEEauthorblockA{Hidden University\\jane@hidden.edu}
\thanks{J. Secretname is with Hidden University.}}
\begin{document}\maketitle
""",
    "acmart": r"""\documentclass{acmart}\begin{document}\title{A Study}\author{Jane Secretname}
\authornote{Corresponding author Secretname.}\email{jane@hidden.edu}
\affiliation{\institution{Hidden University}\city{X}\country{Y}}\maketitle
""",
    "elsarticle": r"""\documentclass{elsarticle}\begin{document}\begin{frontmatter}\title{A Study}
\author[a]{Jane Secretname\corref{c}}\ead{jane@hidden.edu}\cortext[c]{Corresponding Secretname}
\address[a]{Hidden University}\end{frontmatter}
""",
    "llncs": r"""\documentclass{llncs}\begin{document}\title{A Study}
\author{Jane Secretname\inst{1}}\institute{Hidden University \email{jane@hidden.edu}}\maketitle
""",
    "thanks after maketitle": r"""\documentclass{article}\title{A Study}\author{Jane Secretname}
\begin{document}\maketitle\thanks{Hidden University, jane@hidden.edu}
""",
}


def _parts(docx: bytes) -> dict:
    with zipfile.ZipFile(io.BytesIO(docx)) as z:
        assert z.testzip() is None
        return {n: z.read(n) for n in z.namelist()}


def _leaks(docx: bytes) -> list:
    """Every (part, secret) pair, looking at the raw XML and at the text with the tags removed."""
    found = []
    for name, raw in _parts(docx).items():
        xml = raw.decode("utf-8", "replace").lower()
        both = xml + "\n" + re.sub(r"<[^>]+>", "", xml)
        found += [(name, s) for s in SECRETS if s in both]
    return found


def _convert(tmp_path, tex, anonymize=True):
    res = runner.convert_to_manuscript(tmp_path, tex, anonymize=anonymize)
    assert res.ok, res.error
    return res.docx_bytes


@pytest.mark.parametrize("name", PAPERS)
def test_no_part_of_the_file_names_the_authors(tmp_path, name):
    docx = _convert(tmp_path, PAPERS[name] + BODY)
    assert _leaks(docx) == []


@pytest.mark.parametrize("name", PAPERS)
def test_the_rest_of_the_paper_is_untouched(tmp_path, name):
    from docx import Document
    docx = _convert(tmp_path, PAPERS[name] + BODY)
    parts = _parts(docx)
    notes = parts["word/footnotes.xml"].decode()
    body = parts["word/document.xml"].decode()
    assert "An ordinary note" in notes and "Second ordinary note." in notes
    # every footnote mark in the text still has its note, and every link its address
    ids = set(re.findall(r'<w:footnoteReference[^>]*w:id="(-?\d+)"', body))
    assert len(ids) == 2 and ids <= set(re.findall(r'<w:footnote [^>]*w:id="(-?\d+)"', notes))
    rels = parts["word/_rels/document.xml.rels"].decode()
    assert "https://example.org/body" in rels
    assert "https://example.org/kept" in parts["word/_rels/footnotes.xml.rels"].decode()
    for rid in re.findall(r'<w:hyperlink[^>]*r:id="([^"]+)"', body):
        assert f'Id="{rid}"' in rels
    doc = Document(io.BytesIO(docx))
    assert any("Done." in p.text for p in doc.paragraphs)
    assert doc.core_properties.title == "A Study"


def test_a_figure_does_not_carry_its_file_name(tmp_path):
    from PIL import Image
    (tmp_path / "secretname_lab").mkdir()
    Image.new("RGB", (4, 4)).save(tmp_path / "secretname_lab" / "fig.png")
    tex = PAPERS["llncs"] + r"\begin{figure}\includegraphics{secretname_lab/fig.png}\caption{A plot}\end{figure}" + BODY
    docx = _convert(tmp_path, tex)
    assert any(n.startswith("word/media/") for n in _parts(docx))
    assert _leaks(docx) == []


def test_without_the_option_the_authors_stay(tmp_path):
    docx = _convert(tmp_path, PAPERS["article"] + BODY, anonymize=False)
    parts = _parts(docx)
    assert "Jane Secretname" in parts["docProps/core.xml"].decode()
    assert "Jane Secretname" in re.sub(r"<[^>]+>", "", parts["word/document.xml"].decode())


def test_strip_thanks_handles_nested_and_unclosed_braces():
    from latextools.docx_anonymize import strip_thanks
    assert strip_thanks(r"A\thanks{x {y \} z} w} B\thanks [1] {q}C") == "A BC"
    assert strip_thanks(r"\thanksgiving{keep} \thanks{never closed") == r"\thanksgiving{keep} \thanks{never closed"
