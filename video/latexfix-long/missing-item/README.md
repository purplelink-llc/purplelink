# Something's wrong--perhaps a missing \item: recorded runs

Real pdfLaTeX runs (TeX Live 2026, 2026-12-16) behind `site/latex-errors/missing-item/`. Run each file from the repo root with
`pdflatex -interaction=nonstopmode -output-directory=video/latexfix-long/missing-item/out <file>.tex` (create `out/` first).
The `.log` files are kept out of git because they hold local paths. TeX exits 1 on an error, which is expected.

| Cause on the page | Before | Result | After | Result |
|---|---|---|---|---|
| 1. Text before the first `\item` | `u1-text-before-item` | one error, reported at the first `\item` (l.5) | `f1-item-before-text` | no error |
| 2. A list with text and no `\item` at all | `u3-enumerate-text-only` | one error, reported at `\end{enumerate}` (l.6) | `f3-enumerate-items` | no error |
| 3. An empty list, items commented out | `u2-items-commented-out` | one error, reported at `\end{itemize}` (l.7) | `f2-list-removed` | no error |

Every error run gives exactly one error, with the help text "Try typing <return> to proceed." and a PDF is written.
Every "After" file compiles with no error and no warning.

Same error, folded into the causes above: `t7-description-text` (a `description` list with text and no `\item`, reported at `\end{description}`)
and `t8-nested-empty` (an empty `itemize` nested inside a list, reported at the inner `\end{itemize}`).

Tried and left out, because they gave no error:

- `u4-command-before-item`: `\centering` before the first `\item`.
- `t5-item-in-braces`: `{\item First point.}` inside the list.
- `t6-section-in-list`: a `\section` between items.
- `t9-par-before-item`: a blank line before the first `\item`.
- `t10-label-before-item`: a `\label` before the first `\item` (only the usual "Label(s) may have changed" warning on a first run).
- `t11-itemsep-before-item`: `\setlength{\itemsep}{0pt}` before the first `\item`.
