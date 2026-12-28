"""Equation Renderer: what people paste is unwrapped, and display mode is a tight box (2026-12-09 audit).

On the live renderer: E = mc^2 in display mode was 79 px of ink in a 741 px wide PNG (\\[...\\] takes the line width);
"$x^2+y^2$", "\\[ ... \\]", an align block and \\bm were refused with LaTeX errors. The documents built here were
checked on the live TeX image: the tight E = mc^2 is 106 px wide, and aligned and alignedat compile inside $...$.
"""
from latextools import core


def test_display_mode_is_a_tight_displaystyle_box():
    doc = core.equation_document("E = mc^2", "display")
    assert "$\\displaystyle E = mc^2$" in doc
    assert "\\[" not in doc
    assert "\\usepackage{bm}" in doc and "\\usepackage{mathtools}" in doc
    assert "$x$" in core.equation_document("x", "inline")


def test_pasted_delimiters_are_taken_off():
    for pasted in ("$x^2 + y^2$", "$$x^2 + y^2$$", "\\[ x^2 + y^2 \\]", "\\(x^2 + y^2\\)", "  $$ x^2 + y^2 $$  "):
        assert core.equation_body(pasted) == "x^2 + y^2", pasted


def test_two_inline_formulas_are_not_one_wrapped_expression():
    assert core.equation_body("$a$ and $b$") == "$a$ and $b$"


def test_equation_wrappers_lose_numbers_and_labels():
    src = "\\begin{equation}\\label{eq:sum} \\sum_{i=1}^n i = \\frac{n(n+1)}{2} \\tag{3}\\end{equation}"
    assert core.equation_body(src).strip() == "\\sum_{i=1}^n i = \\frac{n(n+1)}{2}"
    assert core.equation_body("\\[\\begin{equation*} a = b \\end{equation*}\\]") == "a = b"


def test_align_and_gather_become_their_inner_forms():
    body = core.equation_body("\\begin{align} a &= b + c \\label{x} \\\\ d &= e \\nonumber \\end{align}")
    assert body.startswith("\\begin{aligned}") and body.endswith("\\end{aligned}")
    assert "\\label" not in body and "\\nonumber" not in body
    assert core.equation_body("\\begin{gather*} a \\\\ b \\end{gather*}") == "\\begin{gathered}a \\\\ b\\end{gathered}"
    assert core.equation_body("\\begin{alignat}{2} x &= 1 &\\quad y &= 2 \\end{alignat}") == \
        "\\begin{alignedat}{2}x &= 1 &\\quad y &= 2\\end{alignedat}"
    assert core.equation_body("\\begin{eqnarray} a &=& b \\end{eqnarray}") == "\\begin{aligned}a &= b\\end{aligned}"


def test_blank_lines_are_closed_up_and_inner_environments_left_alone():
    assert core.equation_body("a = b\n\n\n+ c") == "a = b\n+ c"
    cases = "f(x) = \\begin{cases} 1 & x > 0 \\\\ 0 & \\text{otherwise} \\end{cases}"
    assert core.equation_body(cases) == cases
    pmatrix = "\\begin{pmatrix} 1 & 2 \\\\ 3 & 4 \\end{pmatrix}"
    assert core.equation_body(pmatrix) == pmatrix
