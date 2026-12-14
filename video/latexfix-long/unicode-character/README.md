# Unicode character not set up: recorded runs

Real pdfLaTeX runs (TeX Live 2026, 2026-12-14) behind `site/latex-errors/unicode-character-not-set-up/`. Run each file from this
folder with `pdflatex -interaction=nonstopmode -output-directory=out <file>.tex` (create `out/` first). The `.log` files are kept
out of git because they hold local paths. TeX exits 1 on an error, which is expected.

| Cause on the page | Before | Result | After | Result |
|---|---|---|---|---|
| 1. A letter or symbol LaTeX has no declaration for (a Greek beta) | `u1-greek-in-text` | Unicode character β (U+03B2) not set up for use with LaTeX, l.3 | `f1-math-mode` | no error |
| 2. A true minus sign pasted from Word or a PDF (U+2212) | `u2-minus-sign` | Unicode character − (U+2212) not set up, l.3 | `f2-hyphen-minus` | no error |
| 3. Narrow no-break spaces between a number and a unit (U+202F) | `u3-narrow-space` | two errors, one for each character, both l.3 | `f3-thin-space` | no error |

`u0-inputenc-loaded` is `u1` with `\usepackage[utf8]{inputenc}` added. In TeX Live 2026 it prints the same message,
"LaTeX Error: Unicode character β (U+03B2) not set up for use with LaTeX", not "Package inputenc Error". No older TeX Live was run.

`u1-greek-in-text` was also run with `--file-line-error`: `./u1-greek-in-text.tex:3: LaTeX Error: Unicode character β (U+03B2)`.

`u3-narrow-space.tex` holds two U+202F characters, between 12 and kg and between 14 and kg. They look like ordinary spaces, and
the editor used to write the sources turns them into plain spaces, so the file was written by a script with ` ` and the count of that character in it was checked with the same script.

In all three runs TeX carried on and wrote a PDF. XeLaTeX and LuaLaTeX were not run.
