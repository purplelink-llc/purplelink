# Overfull \hbox: the four recorded runs

Real pdfLaTeX runs (TeX Live 2026, `pdflatex -interaction=nonstopmode`, 2026-12-14) behind
`site/latex-errors/overfull-hbox/`. The full `.log` files are not in git because they hold local paths; rerun
`pdflatex -interaction=nonstopmode <file>.tex` to regenerate one. An overfull box is a warning, so every run produces a PDF.

| Case | Cause on the page | Failing run | Fixed run |
|---|---|---|---|
| c1 / f1 | long URL in `\texttt` | `345.63582pt too wide` (the page's own log) | `f1a` `\url` alone: `8.24693pt too wide`; `f1` with `xurl`: clean |
| c2 / f2b | table wider than the text block | `224.8343pt too wide` | `p{4cm}p{4.5cm}`: no overfull box (one mild Underfull, badness 4072, in a narrow cell) |
| c3b / f3b | figure wider than the text block | `394.76996pt too wide` | `[width=\linewidth]` inside a figure environment: clean |
| c4 / f4 | word TeX cannot hyphenate | `111.24887pt too wide` | `\emergencystretch=3em`: no overfull box (a mild Underfull, badness 2205, takes its place) |

`wide-chart.tex` makes the 26 cm wide test image (`wide-chart.pdf`); compile it first and point `TEXINPUTS` at the output
folder (`-cnf-line=TEXINPUTS=<folder>//:`) when compiling c3b and f3b.

## Two page examples were wrong, and are corrected
- Cause 2: the page's After used `p{4.5cm}p{5cm}`, which was still `12.32904pt too wide` (f2). The widths now read
  `p{4cm}p{4.5cm}`, with a sentence on adding up the widths.
- Cause 3: the page's After was a bare `\includegraphics[width=\linewidth]{...}` in a paragraph, which was still
  `15.0pt too wide` because the first line of a paragraph is indented 15pt (f3). Both blocks now sit in a `figure`
  environment with `\centering`, and the paragraph says why.
Causes 1 and 4 were confirmed as the page states them: `\url` alone is `8.24693pt` too wide and `xurl` clears it
(the page said "8pt"), and `\emergencystretch=3em` removes the overfull box.

What exists: the four storyboards (`video/storyboards/latex-errors/overfull-hbox-*.json`) and entries in
`video/src/latexfix/data.js` (`overfull-hbox-url` aliases the Short's entry, `-table`, `-figure`, `-word`).
`check-latexfix.mjs` finds every string on the corrected page; `verify-latexfix.mjs` reports all log lines matching the
real log for url, table and word. The figure entry is marked `noVerify` (the verifier does not write the image file);
its log was recorded by hand above. The After blocks on screen are partial, so the verifier does not recompile them;
the fixed files were compiled by hand.
The long video: `node build-latexfix-long.mjs --series overfull-hbox` (title card, four cuts, ModernTex card).
Rendered 2026-12-14 with Ben's yes to narration (ElevenLabs): 149.6 s, 12.1 MB, `video/out/latex-errors/overfull-hbox-long/`.
Frame review caught three things, all fixed and re-rendered: two captions lacked the backslash (`\texttt`), and the word cut
numbered its source lines from 3 although the log says lines 3 to 5 (now from 1). Thumbnails A, B and C were viewed; A and
C carry no "!" marker because an Overfull line is a warning. Measured with ffmpeg: integrated loudness -18.0 LUFS (range
4.6 LU), true peak -4.4 dBFS, no silent stretch of 3 s or more at -45 dB. Local and unpublished.
