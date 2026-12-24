# Rich v2 (`--rich2`)
Second version of the puzzle Short presentation. `--rich` (RICH.md) is unchanged; the two flags cannot be combined.
Files: `rich2.mjs` (timeline, pure, tested by `rich2.test.mjs`), `src/chesshost-live2d/Rich2.jsx` (layout and drawing).

- **Layout.** 880 px board at x 20-900, y 656-1536. Host on the right above it. Captions, hook question and countdown on the left, off the host and off the board.
- **Hook.** Give the script no `intro` and no `boardLine`: the question runs about 3 s.
- **Ghost.** After the countdown and before the key move, a see-through copy of the piece visits two losing squares (its best-scoring moves that lose 20 win% or more; the wrong try already shown is skipped), then the best one. Words on the board, pawns lost against the best move top left. Mates are words, never numbers. The best move is never shown as a gain.
- **Arrows.** Gold: the solver's best move. Faint dotted green: another move within 5 win% and with the same outcome, at most two. None when the engine has none.
- **Markers.** `??` octagon, `?` diamond, `!` circle, `!!` star. The refuted wrong try gets `?` or `??` only from its own engine score. `!!` needs a sacrifice that is not won straight back, or a mate.
- **Zoom.** 1.35x once on the key move, only if both ends and the piece that takes back fit.
- **Ending slot.** 4.2-5.6 s: the opponent's other real defence (within 10 win%), then rewound; otherwise the winning moves numbered. Dropped when the voice leaves no room (about 48 s of voice and holds).
- **Length.** 58 s cap. Slides 0.7-1.1 s, up to 2.6 s of stillness on the key move and 2.0 s on the final position.
- **Spoiler gate** (`checkRich2`). Before the reveal only the setup move's stamp, the wrong try, its `?`/`??` and a panel without numbers may show.
- **Voice.** Lines come from `.cache/voice-store`. Copy the store into a new worktree first: `NO_CLOUD_TTS` does not stop ElevenLabs.
