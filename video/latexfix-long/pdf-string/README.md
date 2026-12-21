# Token not allowed in a PDF string: recorded runs

Real pdfLaTeX runs (TeX Live 2026, 2026-12-16) behind `site/latex-errors/hyperref-token-not-allowed/`. Run each file from this folder with
`pdflatex -interaction=batchmode -output-directory=out <file>.tex` (create `out/` first) and read the `.log` file. Every file loads `hyperref`.
The `.log` files are kept out of git because they hold local paths. This message is a hyperref warning, so most runs exit 0 and write a PDF.

| Cause on the page | Before | Result | After | Result |
|---|---|---|---|---|
| 1. Math in a heading | `u1-math-in-section` | three warnings, on the `\section` line: removing `math shift`, `\alpha`, `math shift`; PDF written | `f1-texorpdfstring` | no warning |
| 2. A citation in a heading | `t7-cite-in-section` | one warning: removing `\@ifnextchar`; PDF written | `f7-cite-texorpdfstring` | no token warning (an undefined-citation warning only, as `x` has no entry) |
| 2. A footnote in a heading | `u2-footnote-in-section` | the same warning, then 100 errors "Use of \@xfootnote doesn't match its definition", then "Fatal error occurred, no output PDF file produced!" | `f2-footnote-after` | no warning |
| 3. Math in the PDF title | `u4-pdftitle-math` | three warnings, on the `\hypersetup` line; PDF written | `f4-pdftitle-plain` | no warning |

Same warning in the table of contents: `t11-toc-math` (a `\tableofcontents` with the math heading) gives the same three warnings and writes a PDF.

Tried, partly helpful: `t9-disable-commands` defines `\alpha` for PDF strings with `\pdfstringdefDisableCommands`. The `\alpha` warning went away and the two
`math shift` warnings stayed.

Tried and left out, because they gave no token warning: `t5-textbf-in-section` (`\textbf`), `t6-texttt-in-section` (`\texttt`),
`t8-latex-logo` (`\LaTeX`), `t10-href-in-section` (`\href`), and `u3-macro-in-title` (a `\newcommand{\R}{\ensuremath{\mathbb{R}}}` used in a heading).
`f3-macro-texorpdfstring` is the matching fixed file for that macro and compiles with no warning. (An earlier version of these two files
used `\mathbb` outside math, which was my mistake and gave "\mathbb allowed only in math mode"; it was fixed before this run.)

The "Rerun to get outlines right" warning from `rerunfilecheck` appears in many first runs and is not part of this message.
