# Rich puzzle Shorts (`--rich`)

A richer presentation for the daily puzzle Shorts (hosttop layout, `L2dDashTall`). Off by default: without `--rich` the build
and its frames are unchanged (checked: four stills hash-identical to the spike branch). Ideas came from a 16-agent swarm
and a two-round Delphi panel (chess coach, Shorts editor, motion designer, casual viewer, retention analyst), 2026-12-20.

Code: `rich.mjs` (pure timeline, unit tests in `rich.test.mjs`), `rich-squares.mjs` (engine search per square),
`src/chesshost-live2d/Rich.jsx` (drawing), wired in `build-chess-host-live2d.mjs`.

## Honesty rules

- Every number, arrow, glyph and line comes from the repo's Stockfish 19 lite at **depth 18**, the same depth and the same
  analysis file the on-screen engine chip already reads, so two numbers on screen never disagree. The solution itself is
  still checked at depth 22 by the weekly job's `week.py`.
- The per-square readout uses one `go depth 18 searchmoves <uci>` per destination (`rich-squares.mjs`, about 9 s a puzzle,
  cached as `.cache/chess-host-live2d/rich-squares-<id>.json`). A move that the MultiPV analysis also holds shows that
  score, so the readout matches the chip.
- Spoiler gate (`checkRich`, run by the build, exit 3 on failure): nothing starts before the reveal except the frame-0
  stamp, and the stamp must be the opponent's setup move (ply 0 to 1), which gives nothing away.

## Win chance and glyphs

Win% = 50 + 50 (2 / (1 + e^(-0.00368208 cp)) - 1) (Lichess's curve), from the mover's side; a mate counts as 10000 cp.
Loss = win% of the engine's best move minus win% after the move played.

| Glyph | Rule |
|---|---|
| `??` | not the best move, loss >= 30 |
| `?` | not the best move, loss >= 20 |
| `?!` | not the best move, loss >= 10 |
| (none) | any of the above when the mover still has >= 90% after the move |
| `!` | the best move, the engine's second line is >= 30 win% worse, and the mover was not already >= 95% (a mate stays eligible) |
| `!!` | `!`, plus a sacrifice (the mover is >= 3 points of material down after the opponent's answer), plus the second line < 75% (without the move the mover is not winning) |
| (none) | mate in one; a plain recapture on the square just moved to (a recapture that is also a sacrifice keeps its glyph) |
| `!?` | never: no engine rule makes it honest |

Caps per Short: 3 glyphs including the stamp, at most one `!` and one `!!`, at least 6 s apart. Measured on 21 cached
puzzles: stamp `??` 18, `?` 1, `?!` 2 (a stamp on every one); key move `!` 14, `!!` 5, none 2. So the key move gets a
reward glyph on 19 of 21: looser than the panel's "about half", because a daily puzzle's key move is nearly always the only
winning move; `!!` (a real sacrifice) is the rarer hit.

Badge: 64 px circle (3 px dark ring), glyph 30-36 px heavy, dark text on the glyph colour: `!!` #3fb8af, `!` #7fb88a,
`?!` #e6c75a, `?` #e8893c, `??` #e05a4f. Sits on the destination square's top-right corner (top-left on the right-hand
file). Pops 0 -> 1.15 over 5 frames, -> 1.0 over 3, holds at least 1.5 s (until the next move, at most 3 s), fades over 6 frames.

**Frame-0 stamp:** the opponent's setup move as a faint red arrow (#e05a4f, 0.6) with its glyph, shown in the same windows
as the hook card (from frame 0 to the end of the hook, and again from the close to the last frame), so the loop frames
still match. It is drawn without a pop at frame 0.

## Pacing (slower playback)

- Length: hard cap **52 s**, at most **+4 s** added, as silence after solve scenes: up to 2.4 s after the key scene (the
  variation's beat), up to 0.8 s after each later solve scene. A Short already over 51.7 s gets nothing added; the build
  fails if `--rich` pushed one past 52 s.
- Every forward move of the game line slides instead of jumping (ease-in-out cubic). Solver moves first show a gold ring on
  the selected piece for 0.25 s. Slide: key move 0.9 s, other solver moves 0.6 s, defender replies 0.45 s (no ring).
  The piece lifts 5% mid-slide; a captured piece fades between 50% and 70% of the slide. The move click lands with the piece.

## Arrows

- Best arrow (the script's arrow): gold #d9a441 at 0.95, shaft 0.15 square (14.6 px), 3 px dark outline. Draws on tail to
  head over 0.3 s, then one width pulse (+35%) over 0.6 s.
- Faint arrows (engine alternatives to the move just played), green #7fb88a at 0.55, shaft 0.09 square, dark outline,
  150 ms after the best arrow, at most 2:
  - defender replies: lines within 10 win% of the best defence;
  - solver moves: lines within 30 win% of best and still >= +1.00 for the solver.
  Measured: a defender reply has such a line 20 times in 20; a solver move 1 time in 51 (puzzles have one solution).
  Never more than one faint arrow while a glyph is on the board.

## Per-move eval readout (top left)

When a solver piece is selected (the ring), a panel at x 48, y 214 (left of the host, below the headline) shows "If the
<piece> moves" (26 px) and its 3 best destinations by the engine (36 px mono), with the score in the same sign convention as
the engine chip (plus is good for White, mate as M3). Colour by the mover's loss against the best square: green <= 3 win%,
gold <= 15, red above. Scrim rgba(12,13,17,0.62); rows after the first at 0.78. Shown for 2.8 s from the selection, fades
0.2/0.25 s. The move played is always one of the rows.

## Variation (alternate line)

One per Short: the solver's second engine line at the puzzle position (the move a viewer may have tried), two plies, played
on a temporary board in the silent beat after the key scene's narration (only when that beat is >= 2.4 s). The board
cross-fades to the puzzle position (0.25 s) inside a dashed 5 px frame, each move slides 0.6 s with a dashed grey arrow
(#c9cfdb), 0.35 s apart, and the panel reads "If instead <move>" with the line and its engine score in red/gold/green; then
it cross-fades back (0.2 s). A temporary board rather than ghost pieces, because the line starts from the position before
the key move, not the one on screen.

## Zoom

One per Short, at most 1.2x (skipped below 1.1x), on a best arrow that is on screen alone for long enough: never with the
readout or the variation. The key move's arrow first (it zooms after its readout fades), then defender arrows, then later
solver arrows. Fit: the arrow's squares plus one square each side. Ease in 0.5 s, hold up
to 1.2 s (at least 0.8 s), ease out 0.5 s, back to 1.0 before the next move. The board scales inside its fixed 780 px window,
clamped so no edge shows; the outside coordinates fade to 20% while zoomed. The panel preferred a pulse to a zoom (median 4
of 9); the zoom is kept mild because Ben asked for it, and every best arrow also pulses.

## Sweep (14 cached Shorts, 6 Black to move, holds simulated)

No crash, no spoiler-gate failure, none over 52 s. Variation on 12 (dropped on the two that were already about 50 s),
zoom on 11 (6 on the key move), faint arrows on 9, a readout on every one.

## Clutter budget

On the board at once: the best arrow, at most 2 faint arrows, at most 1 glyph, the last-move tint. Zoom, readout and
variation never overlap one another.

## Not built (panel ideas for later)

A verified "why" label ("Fork: king and queen", median 6, coach and viewer 8); a soft audio sting on glyphs (median 6);
a countdown ring (5). The "tempting wrong move" before the reveal was rejected by all five panelists as a spoiler.
