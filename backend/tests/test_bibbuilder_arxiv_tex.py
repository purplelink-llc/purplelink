"""Bib Builder arXiv entries (2026-12-09 audit): titles were written raw, so "Q&A" stopped LaTeX and "90%" turned the
rest of the title into a comment. Math in $...$ must stay as the authors typed it."""
from latextools.bibbuilder import arxiv_tex, format_arxiv_bib


def test_specials_outside_math_are_escaped_and_math_is_kept():
    assert arxiv_tex("Q&A Systems: 90% Accuracy with $\\alpha$-nets") == "Q\\&A Systems: 90\\% Accuracy with $\\alpha$-nets"
    assert arxiv_tex("Under_score and #1 and $O(n_i^2)$ time") == "Under\\_score and \\#1 and $O(n_i^2)$ time"
    assert arxiv_tex("Already escaped Q\\&A and 5\\%") == "Already escaped Q\\&A and 5\\%"
    assert arxiv_tex("Costs \\$5 & $x_1$") == "Costs \\$5 \\& $x_1$"


def test_feed_title_with_ampersand_and_percent():
    feed = ('<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom"><entry>'
            "<title>Q&amp;A at 90% with $\\alpha_1$</title><author><name>Ada Lovelace</name></author>"
            "<published>2024-01-02T00:00:00Z</published></entry></feed>")
    assert "  title         = {{Q\\&A at 90\\% with $\\alpha_1$}}," in format_arxiv_bib("2401.00001", feed)
