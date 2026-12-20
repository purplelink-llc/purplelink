# TeX capacity exceeded: the five recorded runs

Real pdfLaTeX runs (TeX Live 2026, `pdflatex -interaction=nonstopmode`, 2026-12-14) behind
`site/latex-errors/tex-capacity-exceeded/`. The full `.log` files are not in git because they hold local paths; rerun
`pdflatex -interaction=nonstopmode <file>.tex` to regenerate one.

| Case | Cause on the page | Failing run | Fixed run |
|---|---|---|---|
| c1 / f1 | command redefined in terms of itself | `[input stack size=10000]`, l.5 | compiles clean |
| c2 / f2 | the same mistake inside a group (`\textit`) | `[grouping levels=255]`, names the internal `\maybe@load@fontshape`, l.5 | compiles clean |
| c3 / f3 | loop that makes too much | `[number of strings=468979]`, l.7 | stops at 200: compiles clean |
| c4 / f4 | macro that grows without end | `[main memory size=5000000]`, l.3 `\edef\b{\a}` | `\def\a{x}`: compiles clean |
| c5 / f5 | very large pgfplots plot | `[main memory size=5000000]` inside pgfplots, l.7 | `samples=2000`: compiles clean |

`c3-loop.tex` defines plain TeX's `\loop`, `\repeat` and `\n` first; the page's example is the loop line alone.

## One page claim was wrong, and is corrected
The page said externalizing a large figure (`\tikzexternalize` with `-shell-escape`) fixes cause 5. It does not:
`c5b-externalize-still-fails.tex` (the same 200,000-sample plot, externalized, built with the path set so the
sub-run can start) still ends with `TeX capacity exceeded [main memory size=5000000]`, and the externalized figure's own
run stops with an emergency stop. Plotting fewer points does fix it (`f5-fewer-samples.tex`, 2,000 samples). The page's
cause 5 now says that, shows the `samples` change as the After, and keeps externalizing as a compile-time saver.
LuaLaTeX, checked 2026-12-14 once it was allowed: `lualatex` builds the same 200,000-sample plot (`c5-big-plot.tex`,
1-page PDF, no capacity error), and the self-redefinition file (`c1`) still fails there with
`input stack size=10000`. Both the page's cause 5 and its FAQ ("a command that calls itself still fails in LuaLaTeX with
the same input stack message") are therefore confirmed.

What exists: the five storyboards (`video/storyboards/latex-errors/tex-capacity-*.json`) and entries in
`video/src/latexfix/data.js` (`tex-capacity-self-redefinition`, `-group-levels`, `-loop`, `-growing-macro`, `-big-plot`).
`verify-latexfix.mjs` reports every log line matching the real log for all five; `check-latexfix.mjs` finds every
string on the (corrected) page. The After blocks on screen are partial, so the verifier does not recompile them; the
fixed files above were compiled by hand.
The long video: `node build-latexfix-long.mjs --series tex-capacity` (title card, five cuts, ModernTex card). Rendered
2026-12-14 with Ben's yes to narration (ElevenLabs): 158.4 s, 12.6 MB, `video/out/latex-errors/tex-capacity-long/`.
Frames and thumbnails were viewed; the grouping-levels cut needed a smaller code size (`size16: 30`) and thumbnail B a
one-line headline. Measured with ffmpeg: integrated loudness -17.7 LUFS (range 4.6 LU), true peak -4.3 dBFS, no silent
stretch of 3 s or more at -45 dB. Local and unpublished.
