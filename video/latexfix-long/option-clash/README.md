# Option clash for package: sources for the recorded runs

Sources for `site/latex-errors/option-clash/` (not yet written). **The runs are not recorded yet**: pdfLaTeX was refused
in the worker's shell on 2026-12-13, so no log has been captured and nothing on this branch quotes one.

Run each file from this folder with `pdflatex -interaction=nonstopmode -output-directory=out <file>.tex`. TeX exits 1 on
an error, which is expected. Keep the `.log` files out of git (they hold local paths).

| Cause | Before | Expected | After |
|---|---|---|---|
| 1. Same package loaded twice, the second time with options | `u1-twice` | Option clash for package xcolor | `f1-merged` |
| 2. A package loads it first (tikz loads xcolor) | `u2-tikz-first` | Option clash for package xcolor | `f2-options-first`, `f2b-passoptions` |
| 3. A template file loads it (`journaltemplate.sty` stands in for one) | `u3-template` | Option clash for package hyperref | `f3-hypersetup`, `f3b-passoptions` |

"Expected" is a prediction to check against the log, not a result.
