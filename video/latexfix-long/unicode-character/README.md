# Unicode character not set up: recorded runs

Real pdfLaTeX runs (TeX Live 2026, 2026-12-14) behind `site/latex-errors/unicode-character/`. Run each file from this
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

## Long video (2026-12-17)

`node build-latexfix-long.mjs --series unicode-character` builds the three-cause video: title card, the three cuts
(`storyboards/latex-errors/unicode-character-{symbol,minus,narrow-space}.json`), ModernTex card. Output (not tracked)
is `video/out/latex-errors/unicode-character-long/`: 108.7 s, 8.5 MB, poster, frames, thumbnails A/B/C
(`thumbs/ab/unicode-character-long.json`). Narration is ElevenLabs.

- Every on-screen log line matches the real pdfLaTeX log (UTF-8 comparison; `verify-latexfix.mjs` reads logs as latin1,
  so it reports the lines holding β, U+2212 and U+202F as missing, which is a reader artifact). All three fixed files
  compile clean. `check-latexfix.mjs` finds every line on the page.
- Measured: -18.0 LUFS integrated, LRA 5.5 LU, true peak -4.4 dBFS, no silence over 3 s at -45 dB.
- Shorter than the other long LaTeX videos (108.7 s against 150 to 160 s) because it has three causes; the builder warns
  below 2 minutes.
