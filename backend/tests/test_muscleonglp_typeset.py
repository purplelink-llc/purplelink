import shutil

import pytest

from muscleonglp import typeset

has_latexmk = pytest.mark.skipif(
    shutil.which("latexmk") is None,
    reason="latexmk not installed (run inside the Modal image)",
)


def test_escape_latex_handles_special_chars():
    assert typeset._escape_latex("100% & $5_guide") == r"100\% \& \$5\_guide"


def test_body_to_latex_converts_headings_and_preserves_body():
    text = "## Introduction\nSome text.\n\n## Protein Targets\nMore text."
    out = typeset._body_to_latex(text)
    assert r"\section*{Introduction}" in out
    assert r"\section*{Protein Targets}" in out
    assert "Some text." in out
    assert "More text." in out


@has_latexmk
def test_render_guide_pdf_produces_a_real_pdf(tmp_path):
    output_path = tmp_path / "guide.pdf"
    text = "## Introduction\nThis is a test guide with a 1.6 g/kg protein target."
    result = typeset.render_guide_pdf(text, output_path)
    assert result == output_path
    assert output_path.read_bytes()[:4] == b"%PDF"


@has_latexmk
def test_render_guide_pdf_raises_on_compile_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(
        typeset,
        "_TEX_TEMPLATE",
        "\\documentclass{article}\n\\begin{document}\n\\undefinedcommand\n%s\n\\end{document}\n",
    )
    output_path = tmp_path / "guide.pdf"
    with pytest.raises(RuntimeError):
        typeset.render_guide_pdf("## Intro\ntext", output_path)


def test_escape_latex_survives_what_pubmed_titles_contain():
    esc = typeset._escape_latex
    assert esc("Weight Los\u200bs\ufeff") == "Weight Loss"
    assert esc("β-cell") == r"$\beta$-cell"
    assert esc("10⁻³ and H₂O") == r"10\textsuperscript{-}³ and H\textsubscript{2}O"
    assert esc("Hjelmesæth, Şahin") == "Hjelmesæth, Sahin"
    assert esc("a\u2009b") == "a b"
    # Never dropped: losing this symbol would reverse the claim.
    assert esc("a≠b") == "a(not equal to)b"


def test_masthead_uses_the_current_brand():
    assert "MUSCLEONGLP" not in typeset._TEX_TEMPLATE


def test_markdown_bold_and_reference_punctuation():
    assert typeset._body_to_latex("**Older adults**") == r"\textbf{Older adults}"
    refs = typeset._references_to_latex([("p1", "A title.", "J. 2026", ""), ("p2", "Why?", "J", "")])
    assert "A title.\\ " in refs and "A title.." not in refs
    assert "Why?\\ " in refs
