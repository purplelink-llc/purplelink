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

## Rethink: views and day type (2026-12-22)
`stats.md` (2026-12-21) has 5 videos with an average % viewed, up from 3 on 12-13. The new ones: 12-12 (23.6%) and 12-16 (40.1%, 5 views). A video with 0 views never gets a retention figure, and 12 of the 13 December videos have 22 views or fewer, so the count of 10 may take weeks, or never arrive. This section ranks by what every video has: views and day type.

| Day type | Videos | Views per video | Total | With avg % viewed |
|---|---|---|---|---|
| myth check | 2 (12-12, 12-19) | 16, 22 | 38 | 1 (23.6) |
| after you stop | 3 (12-06, 12-10, 12-17) | 60, 0, 0 | 60 | 1 (47.3) |
| protein | 2 (12-09, 12-16) | 21, 5 | 26 | 2 (33.9, 40.1) |
| label reality | 2 (12-08, 12-15) | 6, 0 | 6 | 1 (13.4) |
| week recap | 1 (12-20) | 3 | 3 | 0 |
| bad day minimum | 2 (12-11, 12-18) | 0, 0 | 0 | 0 |
| strength test | 1 (12-14) | 0 | 0 | 0 |

What this can and cannot say:
- **Age is the biggest confound.** The 12-17 to 12-20 videos are one to four days old, and the 12-06 video had 15 days. Views per day, not totals, is the fairer measure, and `stats.md` does not give it.
- **Samples are 1 to 3 per day type.** No day type has enough videos to call a winner. "Myth check" (16 and 22 views) and "protein" (21 and 5, both with retention above 33%) look better than "bad day minimum" (0 and 0), but that is two videos each.
- **Protein is the only day type with retention on both videos** (33.9 and 40.1), which makes it the one to watch.
- The one 60-view video (12-06) is the first public one and may have had extra exposure; treat it as an outlier until another video repeats it.

**Proposed rule for when to trust a ranking:** at least 5 videos per day type, each at least 7 days old, with views per day computed from the daily series (`lwyl_daily`), and a shared floor of 10 views before a video counts. With seven day types rotating at about one video a day, each type gets a new video about once a week and has 1 to 3 now, so that is mid to late January.
