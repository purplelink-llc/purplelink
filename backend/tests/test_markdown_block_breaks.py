"""Markdown to PDF/Word: a list or heading written right under a paragraph line starts a new block (2026-12-09).

Pandoc's Markdown needs a blank line before a list or heading. Text from ChatGPT, GitHub and most editors does not
have one, so "Here is the plan:" followed by "1. Collect" came out as one run-on paragraph.
"""
import shutil
import subprocess

import pytest

from latextools.core import markdown_block_breaks as mbb

needs_pandoc = pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc not installed")


def test_list_and_heading_after_a_paragraph_get_a_blank_line():
    md = "Here is the plan:\n1. Collect\n2. Clean\n**Key points:**\n- Fast\n- Cheap\nSome text\n## Results\nDone."
    assert mbb(md) == ("Here is the plan:\n\n1. Collect\n2. Clean\n**Key points:**\n- Fast\n- Cheap\nSome text\n\n"
                       "## Results\nDone.")


def test_tight_lists_stay_tight_and_nested_items_are_left_alone():
    md = "Intro:\n- a\n  - a1\n  continued\n- b\n\nNext:\n* x\n* y"
    assert mbb(md) == "Intro:\n\n- a\n  - a1\n  continued\n- b\n\nNext:\n\n* x\n* y"


def test_wrapped_prose_and_code_and_math_are_unchanged():
    for md in [
        "The study ran from 2019 to\n2024. We found that costs rose.",   # an ordered marker not at 1
        "Text\n```\nnot a list:\n- a\n# not a heading\n```\nAfter.",
        "Text\n~~~python\n# comment\n~~~",
        "Display:\n$$\na\n- b\n$$",
        "Already fine:\n\n- a\n- b",
        "# Title\n## Subtitle\nBody.",
        "#hashtag is not a heading\nnext",
    ]:
        assert mbb(md) == md, md


def test_empty_and_crlf():
    assert mbb("") == ""
    assert mbb("Plan:\r\n1. a\r\n") == "Plan:\r\n\n1. a\r\n"


@needs_pandoc
def test_pandoc_now_reads_the_list_and_heading():
    md = "Here is the plan:\n1. Collect the data\n2. Clean it\n\nSome text\n## Results\nSee more."
    html = subprocess.run(["pandoc", "-f", "markdown", "-t", "html"], input=mbb(md), capture_output=True,
                          text=True, check=True).stdout
    assert "<ol" in html and "<li>Collect the data</li>" in html and "<h2" in html
    before = subprocess.run(["pandoc", "-f", "markdown", "-t", "html"], input=md, capture_output=True,
                            text=True, check=True).stdout
    assert "<ol" not in before   # the bug this fixes


def test_yaml_front_matter_is_left_alone():
    for close in ("---", "..."):
        md = f"---\ntitle: Notes\ntags:\n- a\n- b\n{close}\nIntro:\n- x"
        assert mbb(md) == f"---\ntitle: Notes\ntags:\n- a\n- b\n{close}\nIntro:\n\n- x"


ALIGN = "\\begin{align}\na &= b\n+ 3x \\\\\n\\end{align}"


def test_raw_latex_environments_are_byte_identical():
    for md in [
        ALIGN,
        "Text\n" + ALIGN + "\nAfter",
        "\\begin{itemize}\n\\begin{itemize}\nSteps:\n- a\n\\end{itemize}\n# not split\n\\end{itemize}",
        "\\begin{equation}x = 1\\end{equation}",
    ]:
        assert mbb(md) == md


def test_list_after_a_closed_environment_still_gets_its_break():
    md = "\\begin{equation}\nx\n\\end{equation}\nSteps:\n1. a"
    assert mbb(md) == "\\begin{equation}\nx\n\\end{equation}\nSteps:\n\n1. a"


@needs_pandoc
def test_align_survives_pandoc_to_latex():
    md = "Text\n" + ALIGN + "\nAfter"
    out = subprocess.run(["pandoc", "-f", "markdown", "-t", "latex"], input=mbb(md), capture_output=True,
                         text=True, timeout=60).stdout
    assert ALIGN in out
