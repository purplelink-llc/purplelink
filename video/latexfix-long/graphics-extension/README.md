# Unknown graphics extension: recorded runs

Real pdfLaTeX runs (TeX Live 2026, macOS, 2026-12-16) behind `site/latex-errors/unknown-graphics-extension/`.
Run each file from this folder, so the pictures are found, with
`pdflatex -interaction=nonstopmode -output-directory=out <file>.tex` (create `out/` first).
The `.log` files are kept out of git because they hold local paths. TeX exits 1 on an error, which is expected.
`diagram.png`, `results.v2.png`, `plot.Png` and `plot-renamed.png` are the same 80 by 60 pixel PNG under different names.
`diagram.svg` is a small valid SVG.

| Cause on the page | Before | Result | After | Result |
|---|---|---|---|---|
| 1. A file type pdfLaTeX cannot read | `u1-svg` | Unknown graphics extension: .svg (l.4), file present | `f1-png` | no error |
| 2. A dot in the name and a path that does not match | `u2-dot-wrong-path` | File not found warning, then Unknown graphics extension: .v2 (l.4) | `f2-path-fixed` | no error |
| 3. An extension in a spelling LaTeX does not list | `u3-mixed-case` | Unknown graphics extension: .Png (l.4), file present | `f3-lowercase-extension` | no error |

Every error run gives one error and still writes a PDF (one page, without the picture). Every "After" file compiles with no error and no warning.

Other runs, folded into the causes:

- `t4-gif` and `t5-tiff`: the file is not there, and the log shows File not found and then Unknown graphics extension: .gif and .tif. Same as cause 1.
- `t9-wrong-path-with-extension`: `images/results.v2.png`, a wrong folder with the extension written. The error is different: "Package pdftex.def Error: File ... not found: using draft setting". This is the contrast for cause 2.

Tried and left out, because they gave no error:

- `t7-no-extension`: `{diagram}` with `diagram.png` on disk. Found.
- `t8-declare-ext`: `{results.v2}` with `\DeclareGraphicsExtensions{.png}`. Found.
- `t6-upper-png`: `{DIAGRAM.PNG}` found `diagram.png`. This Mac's file system ignores case, so the run says nothing about uppercase extensions on a case-sensitive system.
