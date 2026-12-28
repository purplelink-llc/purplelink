# Missing { inserted: recorded runs

Real pdfLaTeX runs (TeX Live 2026, 2026-12-14) behind `site/latex-errors/missing-brace-inserted/`. Run each file from this folder
with `pdflatex -interaction=nonstopmode -output-directory=out <file>.tex` (create `out/` first). The `.log` files are kept out of
git because they hold local paths. TeX exits 1 on an error, which is expected.

| Cause on the page | Before | Result | After | Result |
|---|---|---|---|---|
| 1. A superscript or subscript with nothing after it | `u1-empty-superscript` | Missing { inserted, then Missing } inserted, both at l.3 | `f1-exponent-given` | no error |
| 1b. The same with a macro that expands to nothing | `u2-empty-macro` | same two errors, l.4 | `f2-macro-has-value` | no error |
| 2. A math command with no argument at the end of a formula | `u3-sqrt-no-argument` | same two errors, l.3 | `f3-sqrt-argument` | no error |
| 3. A box command without braces (`\hbox to 5cm Hello`) | `u4-hbox-no-brace` | Missing { inserted at l.3, then Missing } inserted at l.4 (`\end{document}`) | `f4-hbox-braces` | no error |

`u1-empty-superscript` was also run with `--file-line-error`: `./u1-empty-superscript.tex:3: Missing { inserted.`

In all four runs TeX carried on and wrote a PDF.

Tried and dropped, because they print other errors: `\frac{1}` (Missing } inserted, then Too many }'s), `\parbox text`
(Missing number, treated as zero), `\begin{tabular}` with no column spec (Illegal character in array arg), `\textsuperscript` with no
argument (Paragraph ended before \textsuperscript was complete), and `\def\greet Hello` (Emergency stop). A `\newcommand{\foo}[1]`
with no body gave no error.
