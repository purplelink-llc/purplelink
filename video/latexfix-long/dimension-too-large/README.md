# Dimension too large: recorded runs

Real pdfLaTeX runs (TeX Live 2026, 2026-12-16) behind `site/latex-errors/dimension-too-large/`. Run each file from this folder with
`pdflatex -interaction=nonstopmode -output-directory=out <file>.tex` (create `out/` first).
The `.log` files are kept out of git because they hold local paths. TeX exits 1 on an error, which is expected.

| Cause on the page | Before | Result | After | Result |
|---|---|---|---|---|
| 1. A length bigger than TeX allows | `u1-hspace-too-big` | one error at the `\hspace` line (l.3), then an overfull box about 16096pt wide | `f1-hspace-within-limit` | no error, one overfull box warning (9711pt) |
| 2. A scale factor that makes a box huge | `u3-scalebox` | three errors, all in `\Gscale@box`, at the `\scalebox` line (l.4), then overfull warnings | `f3-scalebox-smaller` | no error |
| 3. A drawing coordinate | `u4-tikz-coordinate` | four errors, at the `\draw` line (l.5) and the `\end{tikzpicture}` line (l.6) | `f4-tikz-coordinate` | no error |

Every error run gives "I can't work with sizes bigger than about 19 feet. Continue and I'll use the largest value I can." as the help text, and still writes a PDF.

Where the limit is: `t9-just-under` (`\hspace{16383pt}`) gives no error, and `t10-just-over` (`\hspace{16384pt}`) gives the error.

More runs of cause 1, same error: `t5-rule-width` (`\rule{600cm}{1pt}`), `t6-vspace` (`\vspace{1000cm}`), `t7-negative`
(`\hspace{-20000pt}`) and `t12-parindent` (`\setlength{\parindent}{20000pt}`).

More runs of cause 3: `t8-picture-put`. With `\unitlength` 1pt, `\put(20000,0){A}` in a `picture` gives one error and the context line
`<recently read> \unitlength`.

A different error that looks similar: `u2-calc-multiply` (`\setlength{\wide}{\textwidth*100}` with the `calc` package) gives
"Arithmetic overflow", not "Dimension too large". `f2-calc-smaller` (`\textwidth*10`) compiles with no error.

Left out: `t11-includegraphics-width`. The picture `example-image` is not installed here, so the run mixes in a File not found error.
