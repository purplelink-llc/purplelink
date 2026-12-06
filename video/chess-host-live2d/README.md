# Chess host, Live2D render spike

Spike only. Not wired into `video/src/Root.jsx` and not used by any scheduled job. It proves that a Live2D (Cubism 5)
model renders in headless Chromium inside Remotion, with mouth open and mouth form driven by narration audio.

Run (from `video/`):

    node build-chess-host-live2d.mjs                      # all four clips
    node build-chess-host-live2d.mjs --lip loud --suffix -loud --only L2dAloneWide   # loudness-only comparison
    node build-chess-host-live2d.mjs --skip-narrate --only L2dBoardWide --stills 4.6

Output goes to `video/out/chess-host-live2d-spike/` (git-ignored). Narration is ElevenLabs when a key is on the machine
(`narrate.py` reads `~/.config/purplelink/elevenlabs-api-key`); `--kokoro` forces local Kokoro.

Compositions: `L2dDashWide` / `L2dDashTall` (stream-dashboard template: board as the hero, host on the face with large captions, one engine card with the best line, the puzzle line with its key idea, a slim goals strip; the tall one is laid out for Shorts safe areas), `L2dBoardWide` / `L2dBoardTall` (host in a corner panel over a placeholder board), `L2dAloneWide` / `L2dAloneTall` (host alone on a green key).
distance-to-mate chart, move list, key idea, sample channel goals, zoomed host, captions), `L2dBoardWide` / `L2dBoardTall`,
`L2dAloneWide` / `L2dAloneTall` (green key). Chess data comes from `analyze.mjs`: a Lichess puzzle (CC0) walked with the
repo's own Stockfish 19 lite under Node, so every number on screen is real. Goal numbers are labelled sample values.

## What is not in the repo, on purpose

Cubism Core and the model are never committed. The script reads them from a folder outside the repo
(default `~/.purplelink/chess-host/live2d`, override with `--l2d`) and stages them into `video/.cache/` (git-ignored).
It refuses to run if the staging or output folder is not ignored.

1. Download "Cubism SDK for Web" from live2d.com. The download page asks you to accept Live2D's licence agreements, so a
   person has to do that. Unzip it to `<dir>/sdk/` so that `<dir>/sdk/CubismSdkForWeb-*/Core/live2dcubismcore.min.js` exists.
2. Download one free sample model from live2d.com (the spike used Haru) and unzip it to `<dir>/haru/` so that
   `<dir>/haru/runtime/haru.model3.json` exists.
3. Sample models are for evaluation and training only. Clips made from them stay private.

## Notes on the runtime

- Library: `@naari3/pixi-live2d-display` 1.2.5 (MIT) on `pixi.js` 8. Both are only imported by the spike entry.
- The plugin and Cubism Core 6.0.1 (SDK 5-r.5) disagree on one field, and the plugin crashes on a model with no clipping
  masks. `Host.jsx` carries two small shims for these; the first draw in a page only uploads textures, so `Host.jsx` does it at init.
- Frames are a pure function of the frame number: physics is replayed for 45 frames before each frame.
- `lipsync.mjs` and the storyboard are copied from the VRM spike (PR 969) so the clips compare; `motion.js` likewise.
