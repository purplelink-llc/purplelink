# Missing number, treated as zero: recorded runs

Real pdfLaTeX runs (TeX Live 2026, 2026-12-14) behind `site/latex-errors/missing-number/`. Run each file from this folder with
`pdflatex -interaction=nonstopmode -output-directory=out <file>.tex` (create `out/` first). The `.log` files are kept out of git
because they hold local paths. TeX exits 1 on an error, which is expected.

| Cause on the page | Before | Result | After | Result |
|---|---|---|---|---|
| 1. A `[` after a line break read as an optional length | `u1-bracket-after-linebreak` | Missing number at l.4, then Illegal unit of measure (pt inserted) | `f1-relax`, `f1b-braced` | no error |
| 2. A length macro that is empty | `u2-empty-length` | Missing number at l.6, then Illegal unit of measure (pt inserted) | `f2-length-given` | no error |
| 3. Text where a counter needs a number | `u3-counter-text` | Missing number at l.3 (one error) | `f3-counter-number` | no error |

`u3-counter-text` was also run with `--file-line-error`: `./u3-counter-text.tex:3: Missing number, treated as zero.`

In all three runs TeX carried on and wrote a PDF.
