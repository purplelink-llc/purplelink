# Not in outer par mode: recorded runs

Real pdfLaTeX runs (TeX Live 2026, 2026-12-15) behind `site/latex-errors/not-in-outer-par-mode/`. Run each file from the repo root with
`pdflatex -interaction=nonstopmode -output-directory=video/latexfix-long/not-in-outer-par-mode/out <file>.tex` (create `out/` first).
The `.log` files are kept out of git because they hold local paths. TeX exits 1 on an error, which is expected.

| Cause on the page | Before | Result | After | Result |
|---|---|---|---|---|
| 1. A float inside a `\parbox` | `u3-figure-in-parbox` | Not in outer par mode at the closing brace (l.9), then Undefined control sequence (`\@xfloat ... \color@vbox`) and Missing number, treated as zero | `f3-figure-outside-parbox` | no error |
| 1. A float inside a table cell | `u2-table-in-tabular` | the same three errors, first at the first line of text in the float (l.5) | `f2-tabular-in-table` | no error |
| 2. A float inside another float | `u4-figure-in-figure` | one error, Not in outer par mode at l.6, just after the inner `\begin{figure}` | `f4-two-figures` | no error |
| 3. A starred float inside a minipage | `t9-figure-star-in-minipage` | the same three errors as cause 1, first at l.5 | `f9-figure-star-outside-minipage` | no error |
| Side by side parts, the usual reason for a box | | | `f5-minipages-inside-figure` | no error |

Every "After" file compiles with no error and no warning, on the first run.

Every error log ends with "You've lost some text. Try typing <return> to proceed." as TeX's help text for the first error.

Tried and left out, because they gave no "Not in outer par mode":

- `u1-figure-in-minipage`: a plain `figure` inside a `minipage` gave "Float(s) lost" at `\end{document}` and no other error. Mentioned in the page's FAQ.
- `t5-marginpar-in-minipage`: "Float(s) lost" only.
- `t10-marginpar-in-figure`: "Marginpar on page 1 moved", then "Float(s) lost".
- `t6-figure-in-center`, `t7-figure-in-itemize`: no error.
- `t8-figure-in-multicolumn`: three errors, the same as a table cell, so folded into cause 1.
