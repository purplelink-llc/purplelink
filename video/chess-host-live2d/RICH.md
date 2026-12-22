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
`?!` #e6c75a, `?` #e8893c, `??` #e05a4f. Sits on the destination square's top corner away from the arrow (top-right when
the arrow comes straight up or down; always inward on the edge files). On the top row it sits 14 px further out, beside the
piece, because there is no room above the square. Pops 0 -> 1.15 over 5 frames, -> 1.0 over 3, holds at least 1.5 s (until the next move, at most 3 s), fades over 6 frames.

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

Special moves are drawn as played, in the game line and in the variation: castling slides the king and the rook together; a
pawn stays a pawn until it lands, then becomes the piece it promoted to (underpromotion included); an en passant capture
fades the pawn beside the destination square, not on it. The label and the readout name the promotion actually played.

## Arrows

Arrows are drawn above the square tints and **below the pieces**, so an arrow never hides the piece that is moving or the
one it points at.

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

## Before the answer: "you might try X, but ..." (Ben 2026-12-20)

Every Short now shows one tempting wrong move and the reply that refutes it, after the hint and before the countdown. The panel had
rejected a tempting move before the reveal as a spoiler; Ben asked for it, so the rules below keep it from giving the answer away.

- Picked by `decoys.mjs` at depth 22 (the weekly claim depth): every legal move of the puzzle position is searched with
  `go depth 22 searchmoves <uci>`. A decoy loses >= 20 win% against the best move and is not the answer; neither it nor the engine's
  reply starts or ends on either of the answer's two squares (so the line never moves, takes or rescues the piece the answer is about).
- Most tempting first: a move whose material is level or better after the decoy and the reply (it looks fine and fails deeper), then
  the biggest capture, a check, the biggest piece it attacks. A quiet king step never. One decoy per Short (the file keeps two).
- Amy says "You might try {move}. But {reply}, {outcome}." The outcome words follow the score after the decoy, from the solver's side:
  mate against: "and that is mate" / "and {side} has a forced mate"; under 35% "and {side} is better"; under 65% "and the edge is gone";
  otherwise "and most of the edge is gone". "The {piece} takes back" only when the decoy captured and the reply recaptures on that
  square. The loss is measured against the analysis's first line (the answer), so a mate in one, which the per-move search cannot
  score, still has the right baseline.
- Length: the line adds about 4 to 6 s. week.py estimates every Short before it is voiced (0.0687 s a character + 0.956 s a scene
  + 3.85 s, fitted on the 14 Charlotte Shorts of Dec 14 and 21, max error 1.8 s) and keeps it under 56.5 s: if the full line does
  not fit it uses "You might try X. But Y." without the outcome words, and if that does not fit either it fails with how many
  characters to cut from the hint or solve lines, so the line is never dropped silently. Over 52 s, --rich adds no extra holds
  (extraHolds has no budget left); the rest of --rich is unchanged.
- `week.py` writes it into script.json as "tempt" (cached in weeks/<monday>/decoys/); `make-short.mjs` makes it its own scene (0.4 s
  beat before it, the countdown hold plus 0.6 s after it); the build plays both moves on top of the puzzle position (slides of 0.6 s
  in --rich, a dashed orange board frame) and puts the board back at the puzzle position when the countdown starts.
- The "If instead" variation is dropped when its first move is the decoy's (no line shown twice).
- Spoiler gate: the decoy may play before the reveal only on ply 1, and `checkRich` fails the render if it plays the answer, lands on
  either of the answer's squares, or is still on the board at the reveal. `check-frames.py` still sees no solver move before the reveal.
- Sweep (21 cached puzzles, depth 18): a decoy on 21/21; level material two moves deep on 16/21.

## Difficulty meter (top right)

The calendar (puzzle-selector/year.json) already climbs through the week: median Lichess rating Mon 1165, Tue 1326, Wed 1545, Thu 1735,
Fri 1945, Sat 2124, Sun 2348. The meter names the band and shows the rating on a green-to-red bar from 900 to 2500:
Beginner < 1270 <= Easy < 1500 <= Intermediate < 1690 <= Advanced < 1880 <= Hard < 2090 <= Very hard < 2300 <= Expert.
Box 300 px wide at x 732, y 206 (clear of the host's head and the readout), word 28 px in the band's colour, rating 24 px mono,
bar 12 px with a 22 px marker. On for the whole Short, so the loop frames match. `--rich-no-meter` drops it.

## End swap (Ben 2026-12-21)

During the close the headline ("White to move. A free rook.") crossfades into "Free puzzles: purplelink.llc/chess" in the same slot
(x 48, y 126), font, size and weight, then crossfades back over the last 0.3 s, so the last frame equals the first. Fade in over
0.3 s at the start of the close. A close shorter than 1.2 s skips the swap. The slot sits high for TikTok's top tab bar but is where
viewers look, and YouTube Shorts keeps it clear. `--rich-no-endchip` drops it.

## Panel follow-ups (built 2026-12-20; numbers are this session's, the panel rated the ideas but set no values)

- Why label (N1): one motif for the key move, top right under the meter, 0.3 s after the key slide lands (later if a readout is up
  then, so the two panels never share the screen), 2.6 s, fade 0.25 s. An exception drops the label with a note, never the Short.
  Named only when Lichess tags the puzzle with it AND the board confirms it right after the key move: named mates (ending in mate),
  double check (two checkers), discovered check (the checker is not the moved piece), fork (the moved piece hits two pieces worth more,
  or the king, or an undefended minor or better), sacrifice (>= 3 points down after the reply; "the X is given up" only when the reply
  takes it), free piece (a non-pawn capture on a square no enemy piece attacks), promotion, quiet move (no capture, no check), mate in N (only when the headline does not say it). Otherwise no label.
  Sweep: 9 of 21 cached puzzles get one; each board was printed right after the key move and the label checked against it
  (double check x2, fork, free rook, quiet move x2, mate in two x2, kill box mate). `--rich-no-why` drops it.
- Sting (N2): a soft bell chord (C6 + E6, plus G6 for !!; 6 ms attack, 0.22 s decay, peak 0.14 of full scale before loudnorm)
  0.15 s after the key move's ! or !! badge pops (the knock of the landing piece comes first). Once per Short at most, never on the frame-0 stamp. `--rich-no-sting` drops it.
- Countdown ring (N5): a 10 px ring (r 128) around the 3-2-1 disc that empties as the reveal nears. `--rich-no-ring` drops it.

## Not built (panel ideas for later)

Nothing left from the panel list: the why label, the sting and the countdown ring are built (above). The "tempting wrong move"
before the reveal, which all five panelists rejected as a spoiler, is now built on Ben's call with the guards above.
