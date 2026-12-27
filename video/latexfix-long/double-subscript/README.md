# Double subscript: recorded runs

Real pdfLaTeX runs (TeX Live 2026, 2026-12-27) behind `site/latex-errors/double-subscript/`. Run each file from this folder with
`pdflatex -interaction=nonstopmode -output-directory=out <file>.tex` (create `out/` first).
The `.log` files are kept out of git because they hold local paths. TeX exits 1 on an error, which is expected.

| Cause on the page | Before (error) | After (no error) |
|---|---|---|
| 1. Two subscripts where one was meant | `u1-two-subscripts`, `u3-braces-missing-max` | `f1-nested`, `f2-comma`, `f5-max` |
| 2. A macro that already has a subscript | `u2-macro-with-sub` | `f3-braced-macro`, `f4-macro-arg` |
| 3. Two conditions under a sum | `u4-sum`, `t12-substack` | `f6-substack` |
| How to find the line (`align`, error twice, at `\end{align}`) | `u6-align` | `f9-align` |

Same error: `t6-prime-sub`, `t7-space`, `t8-sub-sup-sub`, `t11-operatorname`.

No error: `t5-underscore-name`, `t10-empty-group`, `t13-fine`, `f7-text-name`, `f8-text-name`, `f10-prime`.

A different error: `t9-text-underscore` gives "Missing $ inserted".

`t14-substack-no-amsmath` (`\substack` without `amsmath`) gives "Undefined control sequence".
