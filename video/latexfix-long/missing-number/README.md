# Missing number, treated as zero: the checked runs

Real pdfLaTeX runs (TeX Live 2026, `pdflatex -interaction=nonstopmode`, 2026-12-15) of the three causes on
`site/latex-errors/missing-number/`, to decide whether a long video is worth building. The full `.log` files are not in
git because they hold local paths; rerun `pdflatex -interaction=nonstopmode <file>.tex` to regenerate one.

| Case | Cause on the page | Failing run | Fixed run |
|---|---|---|---|
| c1 / f1a, f1b | bracket after a line break | `! Missing number, treated as zero.` at l.4 (`<to be read again> S`), then `! Illegal unit of measure (pt inserted).` | `\\ \relax`: clean; `{[}...{]}`: clean |
| c2 / f2 | empty length (`\vspace{\gapsize}` with an empty macro) | both errors at l.5 (`<to be read again> \relax`) | `\gapsize` set to `12pt`: clean |
| c3 / f3 | text where a counter needs a number (`\setcounter{section}{two}`) | one error only, at l.3 (`<to be read again> t`) | `{2}`: clean |

Every claim on the page reproduced: the logs match the page's excerpt, causes 1 and 2 give the follow-up "Illegal unit"
error and cause 3 does not, and a PDF is written in all three failing runs. Nothing on the page needed correcting.

Not built. A long video here would have three causes, about 1:50 against 2:30 for the others. No storyboards,
`data.js` entries, thumbnails or render exist for it.
