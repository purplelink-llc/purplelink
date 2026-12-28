# Fourth long video: independent check of two candidate pages (2026-12-15)

Checked by the channels worker, to have one ready if a fourth long video is wanted. I re-ran every cause on both pages
with my own test files (TeX Live 2026, `pdflatex -interaction=nonstopmode`), separate from the recorded runs already in
`missing-endcsname/` and `unicode-character/`. Every claim reproduced; neither page needed a correction. No storyboards,
`data.js` entries, thumbnails or render exist for either.

## /latex-errors/missing-endcsname/ (three causes)
- Formatting command in a `\ref` key: `! Missing \endcsname inserted.`, `<to be read again> \protect`, l.4, then
  `Extra \else`, `Extra \endcsname`, `File ended while scanning use of \@firstoffive`, `Emergency stop`, no PDF. Fixed
  `\ref{x}`: clean on the second run (the first run has the usual undefined-reference warning; the second does not).
- Symbol command in a label key (`eq:\alpha`): the error is at the `\ref` line, not the `\label` line, then `Emergency stop`,
  no PDF. Fixed `eq:alpha`: clean.
- Command inside a counter name (`\setcounter{\textbf{section}}{2}`): `Missing \endcsname inserted`, then
  `No counter '\textbf {section}' defined`, a PDF is written. Fixed: clean.
- The page's side claim that `\cite{\textit{k}}` compiles without an error also held.

## /latex-errors/unicode-character/ (three causes)
- Greek letter typed as text (`β`): `! LaTeX Error: Unicode character β (U+03B2) not set up for use with LaTeX.` at l.3, PDF
  written. Fixed `$\beta$`: clean.
- True minus sign (U+2212): same error, PDF written. Fixed `$-3$`: clean.
- Narrow no-break spaces (U+202F) between a number and its unit: two errors, one per space, each showing a blank where the
  character is, PDF written. Fixed `12\,kg`: clean.
- Not run, and the page says so: XeLaTeX and LuaLaTeX.

## Which one first
Both have three causes (about 1:50 against 2:30 to 2:40 for the earlier long videos). If one is built, I would pick
`unicode-character`: pasting text from Word and PDFs is a common way to hit it, and every run recovers and writes a PDF, so
the viewer sees the warning, the fix and a result. `missing-endcsname` is more dramatic (two cases stop with no PDF) but
reads as rarer. That is judgment, not demand data; the funnel has no per-page numbers. My broader recommendation is still to
wait for results from the first three long videos before building any fourth.
