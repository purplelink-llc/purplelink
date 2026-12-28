# Shorts scorecard (DRAFT)

Status: draft, 2026-12-13. Applies `SHORTS-CHECKLIST-DRAFT.md` to the 5 newest how-to storyboards
(`video/storyboards/howto/`, by file date). The Short is the scenes marked `"short": true`; storyboards do not say
anything about captions style, music bed or voice, so those checklist items are not scored here.

**Scoring, 0 to 2 each (max 6).**
- Hook: opens on the viewer's problem in their own words, no filler.
- Length: estimated seconds against the checklist's 15 to 40 s band. Estimate = short-scene narration words / 2.4 per second + 4.7 s of bumpers. It is a rough count, not a render. The 15 to 40 s band is written for promos; the how-to docs set no Short length, so treat Length as a guide. 2 = inside the band, 1 = up to 55 s, 0 = over.
- On-screen load: lines per scene and the length of the longest line.

| Storyboard | Hook | Length (est.) | Load | Total | One fix |
|---|---|---|---|---|---|
| `compress-pdf-mac` | 2 | 1 (52 s) | 2 | 5/6 | Shorten the symptom narration from 39 to about 24 words: "An invented report of about twenty one megabytes comes out of Reduce File Size at ten point four. A ten megabyte limit still turns it away." Takes the Short to about 46 s. |
| `combine-files-into-one-pdf` | 2 | 1 (45 s) | 2 | 5/6 | The hook (32 words) and the symptom (15) both say Preview does not list Word or Excel. Cut the hook to "You have a Word report, a spreadsheet and notes to send as one PDF. Preview cannot open the Word or Excel files." Takes it to about 41 s. |
| `app-not-showing-in-spotlight` | 1 | 0 (62 s) | 1 | 2/6 | Set the check scene to `"short": false` (the Safari example was never broken, and it is 41 words) and drop "Here is why, and Apple's fix." from the hook. Takes it to about 43 s. The 2026-12-13 branch edits make the steps scene longer, so this matters more after that merges. |
| `window-snaps-to-half-screen-when-dragged` | 2 | 1 (47 s) | 1 | 4/6 | The second steps scene is an optional Option-key tip. Set it to `"short": false`; the Short keeps the one switch that fixes the problem and drops to about 33 s. |
| `watermark-pdf-mac` | 2 | 2 (27 s) | 2 | 6/6 | The only one inside the band, with room to spare, but its steps are vague ("Use its page tools"). Replace that line with the real ModernPaper menu path once it is checked in the app, so the gate's honesty check can back it. Do not guess the menu name. |

## Reading the table
- Length is the common miss: 4 of 5 are over 40 s by this estimate. The cause scene is already long-only, so cuts come from the symptom and check scenes and from optional steps.
- The weakest is the Spotlight Short (hook filler, six step lines, a 62 s estimate, and a check that proves nothing about the viewer's app).
- Not scored, and needs a render or the pipeline: real durations (from `build-howto.mjs`), caption contrast, whether the music bed is on, and the longest-line wrap on `combine-files-into-one-pdf`'s symptom command.
- All five are already published, so these fixes only matter for a re-render or as a template for new storyboards. The checklist is a draft and its length band is not tested against retention.

## Addendum 2026-12-13: the two how-tos published that day
Same rubric and word-count estimate (words / 2.4 per second + 4.7 s). Both are in the ledger as published 2026-12-13.

| Storyboard | Hook | Length (est.) | Load | Total | One fix |
|---|---|---|---|---|---|
| `html-webpage-to-pdf-mac` | 2 | 2 (38 s) | 2 | 6/6 | Nothing needed for length. The hook says "the print converter has no filter for it", which is the symptom scene's job; end the hook at "Preview will not open an HTML file. How do you save a web page as a PDF?" |
| `whisper-cli-model-file-not-found` | 2 | 1 (52 s) | 2 | 5/6 | Cut the hook to "You installed whisper dot c p p with Homebrew, ran it on a recording, and got model file not found." (30 to about 19 words; "Here is what is missing" repeats what the steps scene says). Takes the Short to about 47 s. |

- Both use only hook, symptom, steps (plus a check in the whisper one) in the Short, which is the pattern the earlier five that scored well also follow.
- The whisper Short spells out "whisper dot c p p" and "dash m" for the voice. Keep that; it is the right call for narration.
