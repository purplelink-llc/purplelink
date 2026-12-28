# Missing $ inserted: long video, the five recorded runs

Real pdfLaTeX runs (TeX Live 2026, `pdflatex -interaction=nonstopmode`, 2026-12-13) of the five causes on
`site/latex-errors/missing-dollar-inserted/`. Each `cNN-*.tex` is the page's Before example in a minimal document, and
the matching `fNN-*.tex` is the page's After. The full `.log` files are not in git because they hold local paths; rerun
`pdflatex -interaction=nonstopmode <file>.tex` to regenerate one.

| Case | Cause (page order) | Failing run | Fixed run |
|---|---|---|---|
| c01 / f01 | underscore in text | `! Missing $ inserted.` at l.3 (after the `_`), again at l.4 | compiles clean |
| c02 / f02 | math command outside math mode (`\beta`) | at l.3 (after `\beta`), again at l.4 | compiles clean |
| c03 / f03 | caret typed in text (`m^2`) | at l.3 (after the `^`), again at l.4 | compiles clean |
| c04 / f04 | dollar sign used as currency | one error, at l.4 `\end{document}`, not at the `$` | compiles clean |
| c05 / f05 | blank line inside a displayed formula | first error at l.4 (the blank line), then "Display math should end with $$", "Bad math environment delimiter" and more | compiles clean |

Cause 4 confirms the page: the log points at the end of the paragraph, not at the dollar sign. In cause 5 the first
error is the one to fix; the video says so.

What exists now: the five per-cause storyboards (`video/storyboards/latex-errors/missing-dollar-*.json`) and the five
entries in `video/src/latexfix/data.js` (`missing-dollar-underscore`, `-math-command`, `-caret`, `-currency`,
`-blank-line`). The log lines were compared with these runs, and `check-latexfix.mjs` finds every other string on the
page. `verify-latexfix.mjs` itself was not run (it needs `pdflatex` on PATH, which my shell cannot set).

The render path now exists: `node build-latexfix-long.mjs --series missing-dollar` (from `video/`) builds title card,
the five cuts and a ModernTex card (`storyboards/latex-errors-long/title-missing-dollar.json` and
`moderntex-missing-dollar.json`; no footage clips, unlike File not found) into `out/latex-errors/missing-dollar-long/`.
`src/LatexLong.jsx` takes a `variant` prop, default `file-not-found`, so that render is unchanged.
Checked without rendering: the JSX parses (esbuild), the builder parses, and a synthetic-timing run of `buildLong`
finds every `data.js` cue in its narration and plans about 139 s of content (about 144 s with bumpers; real timings
will differ).
Rendered 2026-12-14 with Ben's yes: narration through `narrate.py` (ElevenLabs), then `node build-latexfix-long.mjs
--series missing-dollar --skip-narrate`: 135.6 s, 11.2 MB, `video/out/latex-errors/missing-dollar-long/` (mp4, poster,
9 frames, thumbnails A/B/C). Frames and thumbnails were viewed. Measured with ffmpeg: integrated loudness -17.8 LUFS
(range 3.9 LU), true peak -4.4 dBFS, no silent stretch of 3 s or more at -45 dB. The render is local and unpublished. Thumbnail C first read "! LaTeX Error: Missing $ inserted."
(wrong prefix, the real log line is "! Missing $ inserted."); the spec now has just the real text.
The long video links the 24-second Short (`A8m-t1rPuug`) as a teaser and does not reuse it as the hook.
