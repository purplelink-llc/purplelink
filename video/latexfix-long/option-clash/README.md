# Option clash for package: recorded runs

Real pdfLaTeX runs (TeX Live 2026, 2026-12-13) behind `site/latex-errors/option-clash/`. Run each file from this folder with
`pdflatex -interaction=nonstopmode -output-directory=out <file>.tex` (create `out/` first). The `.log` files are kept out of git
because they hold local paths. TeX exits 1 on an error, which is expected.

| Cause on the page | Before | Result | After | Result |
|---|---|---|---|---|
| 1. Same package loaded twice, the second time with options | `u1-twice` | Option clash for package natbib, reported at l.4 | `f1-merged` | no error |
| 2. A package loads it first (mathtools loads amsmath) | `u2-mathtools-first` | Option clash for package amsmath, reported at l.4 | `f2-options-first`, `f2b-passoptions` | no error |
| 3. A template file loads it (`journaltemplate.sty` stands in for one) | `u3-template` | Option clash for package hyperref, reported at l.4 | `f3-hypersetup`, `f3b-passoptions`, `f3c-class-option` | no error (a "rerun to get outlines right" warning only) |

`u1-twice` was also run with `--file-line-error`: `./u1-twice.tex:4: LaTeX Error: Option clash for package natbib.`

Tried and dropped, no error in the log: `\usepackage{xcolor}` then `\usepackage[table]{xcolor}`, and `\usepackage{tikz}` then
`\usepackage[dvipsnames]{xcolor}`. Both compiled cleanly in TeX Live 2026, so they are not used as examples.
