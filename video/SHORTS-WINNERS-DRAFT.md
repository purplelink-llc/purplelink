# Shorts winners table (DRAFT)

Status: draft, 2026-12-13. Source: `~/.purplelink/lwyl/stats.md` as written 2026-12-13 (nightly `export_lwyl.py`).
Companion to `SHORTS-CHECKLIST-DRAFT.md`. Ben has not reviewed it.

**A top 10 does not exist yet.** `stats.md` lists 21 videos. Only 3 have an average % viewed. Two more show `0.0` with
12 and 40 views and `0.0` seconds; that reads as "analytics not filled in", not as a real zero, so they are left out.
The rest show `-`. Each of the 3 is one video, with 6 to 60 views. Treat the table as a starting point, not a result.

| Rank | Published | Day type | Avg % viewed | Avg seconds | Views | Hook (title) | Length | Bed |
|---|---|---|---|---|---|---|---|---|
| 1 | 2026-12-06 | after you stop | 47.3 | 17.0 | 60 | What happened after people stopped the shot | not in stats | not in stats |
| 2 | 2026-12-09 | protein | 33.9 | 15.0 | 21 | Not hungry on the shot? How much protein the advisory sets | not in stats | not in stats |
| 3 | 2026-12-08 | label reality | 13.4 | 5.0 | 6 | How much of the weight lost on the shot is muscle? | not in stats | not in stats |

## What the three show (weak evidence)
- Watch time is short in all three: 5 to 17 s average, so the first seconds carry most of the video. This fits the checklist's "action starts at once" rule but does not test it.
- The best one is a plain statement of what happened; the worst opens on a question about muscle loss. One video each, so this is a pattern to test, not a finding.
- Day type follows the title pattern, so hook style and topic are mixed together here.
- Views differ by 10x (6 to 60) on a channel with 3 subscribers, so % viewed is on very few viewers.

## What is missing to finish the table
1. **Length and bed per video.** Neither is in `stats.md`. The LWYL storyboards the daily job writes (`scripts/lwyl_gate.py` points to `video/lwyl-host/`) are not in this repo checkout, so I could not read them. Need: the storyboard or the render's `run-log.txt` for 2026-12-06, 12-08 and 12-09.
2. **More videos with numbers.** Revisit when 10 or more LWYL videos have an average % viewed. Until then a "top 10" is the whole list.
3. **Other channels.** `stats.md` covers only Lift While You Lose. BallSim logs `hook_template` per clip but no per-clip retention file was found; the how-to Shorts have no retention data in the repo.
4. The two 0.0 rows (2026-10-14, 2026-10-10) deserve a check in `export_lwyl.py`: if the API returns nothing for them, they should print `-`, not `0.0`.
