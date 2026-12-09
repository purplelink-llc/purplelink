"""Compile failures that the free LaTeX tools used to report as "Something went wrong. Please try again."

The logs below are cut from real runs on the production TeX Live image (Modal, 2026-12-09) of three realistic
documents: fontspec compiled with pdfLaTeX, a \\textbf{ left open, and minted (which needs shell escape). Before the
fix, parse_latex_log returned [] for the first two and a message cut off at 79 characters for the third.
"""
from latextools import compile_explain as ce
from latextools import core

FONTSPEC_ON_PDFLATEX_LOG = r"""Package: fontspec 2022/01/15 v2.8a Font selection for XeLaTeX and LuaLaTeX


/usr/share/texlive/texmf-dist/tex/latex/fontspec/fontspec.sty:45: Fatal Package
 fontspec Error: The fontspec package requires either XeTeX or
(fontspec)                      LuaTeX.
(fontspec)
(fontspec)                      You must change your typesetting engine to,
(fontspec)                      e.g., "xelatex" or "lualatex" instead of
(fontspec)                      "latex" or "pdflatex".

Type <return> to continue.
 ...

l.45 \msg_fatal:nn {fontspec} {cannot-use-pdftex}

Here is how much of TeX's memory you used:
 500 strings out of 477975

/usr/share/texlive/texmf-dist/tex/latex/fontspec/fontspec.sty:45:  ==> Fatal er
ror occurred, no output PDF file produced!
"""

UNCLOSED_BRACE_LOG = r"""LaTeX Warning: Citation `smith2020' on page 1 undefined on input line 12.

)
Runaway argument?
{unclosed \begin {itemize}\item a \par \end {document}
! File ended while scanning use of \textbf .
<inserted text>
                \par
<*> main.tex

Here is how much of TeX's memory you used:
 8772 strings out of 477975

!  ==> Fatal error occurred, no output PDF file produced!
"""

MINTED_LOG = r"""runsystem(if not exist _minted-main mkdir _minted-main)...disabled.



./main.tex:3: Package minted Error: You must invoke LaTeX with the -shell-escap
e flag.

See the minted package documentation for explanation.
Type  H <return>  for immediate help.
 ...

l.3 \usepackage
               {amsmath}
./main.tex:3:  ==> Fatal error occurred, no output PDF file produced!
"""


def test_error_raised_inside_a_package_is_reported():
    errs = core.parse_latex_log(FONTSPEC_ON_PDFLATEX_LOG)
    assert len(errs) == 1
    assert errs[0]["file"] == "fontspec.sty" and errs[0]["line"] == 0
    assert "requires either XeTeX or" in errs[0]["message"]
    assert errs[0]["message"].startswith("Fatal Package fontspec Error")   # the wrapped line is joined back


def test_bang_only_error_is_reported_instead_of_an_empty_list():
    errs = core.parse_latex_log(UNCLOSED_BRACE_LOG)
    assert [e["message"] for e in errs] == [r"File ended while scanning use of \textbf ."]
    assert errs[0]["file"] == "main.tex"


def test_message_wrapped_at_79_characters_is_joined():
    errs = core.parse_latex_log(MINTED_LOG)
    assert errs == [{"file": "./main.tex", "line": 3,
                     "message": "Package minted Error: You must invoke LaTeX with the -shell-escape flag."}]


def test_wrapped_fatal_noise_is_still_dropped():
    # "==> Fatal er" + "ror occurred" used to survive as a message of its own once the real error was found.
    msgs = [e["message"] for e in core.parse_latex_log(FONTSPEC_ON_PDFLATEX_LOG + MINTED_LOG)]
    assert not any("Fatal er" in m and "Package" not in m for m in msgs)


def test_log_with_only_warnings_still_has_no_errors():
    assert core.parse_latex_log("LaTeX Warning: Citation `a' on page 1 undefined on input line 3.\n") == []


def test_each_new_failure_gets_a_hint():
    for log, kind_word in [(FONTSPEC_ON_PDFLATEX_LOG, "XeLaTeX"), (UNCLOSED_BRACE_LOG, r"\textbf"),
                           (MINTED_LOG, "listings")]:
        errs = ce.with_hints(core.parse_latex_log(log), utm="?utm_source=tool-latex-to-pdf")
        assert errs and kind_word in errs[0]["hint"], (log[:40], errs)


def test_unicode_error_as_parsed_from_the_log_gets_the_xelatex_hint():
    # The parsed message ends at the code point; "not set up for use with LaTeX" is on the next log line.
    errs = ce.with_hints([{"file": "./main.tex", "line": 19, "message": "LaTeX Error: Unicode character ≤ (U+2264)"}])
    assert "xelatex" in errs[0]["hint"].lower()


def test_hints_keep_the_message_and_retag_the_guide_link():
    errs = ce.with_hints([{"file": "./main.tex", "line": 12, "message": "Undefined control sequence."}],
                         utm="?utm_source=tool-latex-diff")
    assert errs[0]["message"] == "Undefined control sequence."
    assert errs[0]["learn_more"] == "https://purplelink.llc/latex-errors/undefined-control-sequence/?utm_source=tool-latex-diff"
    assert "hint" in errs[0]


def test_unknown_errors_and_missing_files_pass_through_unchanged():
    plain = {"file": "./main.tex", "line": 2, "message": "Something nobody has seen"}
    missing = {"file": "main.tex", "line": 1, "message": core._missing_file_message("sn-jnl.cls")}
    assert ce.with_hints([plain, missing]) == [plain, missing]
