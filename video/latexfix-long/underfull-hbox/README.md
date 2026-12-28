# Underfull \hbox: recorded runs

Real pdfLaTeX runs (TeX Live 2026, `pdflatex -interaction=nonstopmode`, 2026-12-13) behind
`site/latex-errors/underfull-hbox/`. The full `.log` files were kept out of git because they hold local paths; rerun
`pdflatex -interaction=nonstopmode <file>.tex` to regenerate one. The warning text is quoted on the page.

| Cause on the page | Before | Warnings in the log | After | Warnings in the log |
|---|---|---|---|---|
| 1. Narrow text block | `u3-narrow-block` | 1 Underfull, badness 10000 | `f3-narrow-block-raggedright` | none |
| 1b. Narrow table column | `u2-narrow-column` | 1 Underfull, badness 2343 (plus 2 Overfull from a long word) | not run | |
| 2. Hyphenation off | `u5-hyphenation-off` | 5 Underfull, badness 10000 | `f5-hyphenation-on` | 1 Underfull, badness 1325 |
| 3. Phrase that cannot break | `u6-mbox` | 2 Underfull, badness 10000 | `f6-no-mbox` | none |

Tried and dropped, no warning in the log: a forced `\\` break and `\linebreak` in a justified paragraph, and a
hyphenation-off paragraph at full text width.

Next for the Underfull long video: the per-cause storyboards and `underfull-hbox-long.json` before/after strings can
now quote these logs.
