# How-to title style

New storyboards: lead with the task or the exact error, keep the title near 65 characters, and skip the
"problem on Mac (fix in parentheses)" tail. `scripts/howto_gate.py` warns above 70 characters. It never fails on length,
and titles already in `ledger.json` are left alone (re-titling a live video is a separate, outward step).

Say "on Mac" only when the fix is a Mac setting or app. A TeX or terminal error is not Mac-specific.

| Before | Chars | After | Chars |
|---|---|---|---|
| PDF still too big after Reduce File Size in Preview on Mac (fit it under an upload limit) | 89 | Compress a PDF on Mac when Preview's Reduce File Size isn't enough | 66 |
| Database password in a log you paste into ChatGPT on Mac (hide it with grep and sed) | 84 | Hide passwords in a log before pasting it into ChatGPT (grep and sed) | 68 |
| Not in outer par mode on Mac (put the minipage inside the figure, not the other way round) | 90 | LaTeX 'Not in outer par mode': put the minipage inside the figure | 65 |
