# Missing $ inserted: long video, the five recorded runs

Draft, nothing recorded yet. The long video (working title "LaTeX 'Missing $ inserted': the five causes and fixes")
follows the five causes on `site/latex-errors/missing-dollar-inserted/`. Every error line it shows must come from a
real run, as the how-to gate requires, so record them first:

    bash video/latexfix-long/missing-dollar/record.sh

That compiles each `cNN-*.tex` with TinyTeX's pdflatex (it needs a shell that may run it) and writes `cNN-*.log`
next to it, then prints the first lines of each log. Check each log shows `! Missing $ inserted.` (cases 1 to 4) and
read case 5 by eye. Then copy the log lines into the per-cause storyboards and `src/latexfix/data.js`.

| Case | Cause (page order) | Fix shown |
|---|---|---|
| c01 | underscore in text | `\_` |
| c02 | math command outside math mode (`\alpha`) | `$\alpha$` |
| c03 | caret typed in text | `$R^2$` |
| c04 | dollar sign used as currency | `\$` |
| c05 | blank line inside a displayed formula | delete the blank line |

Case 1 already exists as the Short (`A8m-t1rPuug`, `video/storyboards/latex-errors/missing-dollar-inserted.json`); the
long video links it and does not reuse it as the hook. Case 4 is the one where the log points at the paragraph end,
not at the `$`; the log decides which line the video highlights.
