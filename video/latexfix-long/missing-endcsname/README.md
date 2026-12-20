# Missing \endcsname inserted: recorded runs

Real pdfLaTeX runs (TeX Live 2026, 2026-12-14) behind `site/latex-errors/missing-endcsname/`. Run each file from this folder with
`pdflatex -interaction=nonstopmode -output-directory=out <file>.tex` (create `out/` first). The `.log` files are kept out of git
because they hold local paths. TeX exits 1 on an error, which is expected.

| Cause on the page | Before | Result | After | Result |
|---|---|---|---|---|
| 1. A formatting command inside a `\ref` key | `u1-ref-bold` | Missing \endcsname inserted at l.4, then Extra \else, Extra \endcsname, File ended, Emergency stop; no PDF | `f1-ref-plain` | no error (first run warns about undefined references, second run is clean) |
| 2. A symbol command in a label key | `u2-key-symbol` | Missing \endcsname inserted at the `\ref` (l.4), not at the `\label`; then File ended, Emergency stop; no PDF | `f2-key-plain` | no error (same two-pass note) |
| 3. A command inside a counter name | `u3-counter-bold` | Missing \endcsname inserted, then `No counter '\textbf {section}' defined`, both l.3; TeX recovers | `f3-counter-plain` | no error |

`u3-counter-bold` was also run with `--file-line-error`: `./u3-counter-bold.tex:3: Missing \endcsname inserted.`

Causes 1 and 2 end the run with "Emergency stop" and no PDF in TeX Live 2026. Cause 3 recovers and writes a PDF.

Tried and dropped, because they gave no error or a different one: `\cite{\textit{smith}}` (no error), a label and reference
written with `$x$` (no error), `\newcounter{my counter}` (no error), `\ref{\key}` where `\key` expands to `\relax x` (the same
error followed by a cascade, left out as a variant of cause 1), and `\begin{\textbf{center}}` (about a hundred errors, then TeX gave up).
