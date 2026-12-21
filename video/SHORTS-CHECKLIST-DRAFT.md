# Shorts checklist (DRAFT)

Status: draft, 2026-12-13. Not yet reviewed by Ben.

**Read this first.** Every line below is a rule written down in the pipeline docs or in Ben's decisions. None of it is
measured. No document in the repo ranks our Shorts by views or retention, so this is "how we make them", not "what
the data says works". The measured part is the last section.

## Hook (first seconds)
- [ ] Opens on the problem or the benefit, in the viewer's own words (`video/README.md`, storyboard order: hook, product, two or three features, closing line).
- [ ] Blunt and hook-first (Ben, LWYL launch 2026-12-06). Text on screen is the hook and the payoff reveal only; no title block, no replays (Ben, BallSim 3D, 2026-11-02).
- [ ] The action starts at once. Music bed intros are cut so the track opens on the action (bed template, 2026-11-09).
- [ ] Races: 3+ lead changes, one in the last 30% (`excitement.py` target, Ben 2026-11-15).
- [ ] Seamless loops carry no hook card and no end card; the clip must loop perfectly (Ben, polyrhythm, 2026-11-26).
- [ ] How-to Shorts use only scenes marked `"short": true` (usually hook, symptom, steps, check). Cause and app scenes are long-cut only; the brand comes from the bumpers.

## Length
- [ ] Promos and how-to Shorts: 15 to 40 s (`video/README.md`); chain Shorts 28 to 40 s including bumpers (`CHAIN.md`); LaTeX error fixes 20 to 25 s.
- [ ] BallSim 3D clips: 61 s at 30 fps with motion blur. NL clips under a minute are re-cut to about 61 to 63 s.
- [ ] No frozen stretch over 6 s (outside the closing bumper) and no one-frame pop; `howto_gate.py --video` fails the render otherwise.

## Captions
- [ ] Word-synced captions burned in, 58 px semi-bold white on near-black in 9:16.
- [ ] Keep the top 210 px and bottom 410 px clear of platform overlays; captions sit above that band.
- [ ] Text contrast at least 4.5:1 (checked from the `.qa.json` text boxes).
- [ ] Reads with the sound off (Circled Hoops: headline captions carry the story).
- [ ] How-tos also get an SRT track per cut, uploaded by `yt-captions.py`.
- [ ] No prices, emoji, em dashes or hype words in titles, narration or on-screen text (`howto_gate.py`).

## Voice and labels
- [ ] Female narration is ElevenLabs Charlotte on `eleven_v4` (storyboards still say `en-GB-SoniaNeural`; it maps to Charlotte). Narration is levelled to -16 LUFS.
- [ ] AI labels stay on.

## Music bed
- [ ] ACE-Step `acestep-v15-sft`, style-only prompt ending "No vocals", cover re-render (strength 1.0, shift 3.0), slow intro cut, 3 s fade-out, **-22 LUFS**, AAC 160 kb/s, ducked under the voice. Ben picks the take; LICENSE.md sits next to the file.
- [ ] Circled Hoops always uses `video/assets/music/circledhoops-bed.m4a`; do not make a new bed.
- [ ] Trend-style synth beds only. Never embed a real trending recording (Content ID, 2026-10-15). Hashtags must be relevant to the topic.
- [ ] Songs are public-domain tunes only, original score, no pop or game soundtrack.
- [ ] No bed on 3D BallSim formats ("balls are the music"), except races, which get a low one.

## Measured so far
- LWYL: `~/.purplelink/lwyl/stats.md` (average % viewed per video, joined to day type) is the only per-video performance file I found. I could not read it from this session.
- BallSim logs `hook_template` and `end_cta` per clip, so hook styles can be compared. No read-out is written down.
- Gap: a one-page "winners" table (top 10 Shorts by average % viewed, with hook, length, bed) does not exist. Building it from the two sources above is the next step before changing any rule here.
