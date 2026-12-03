"""Build the chess play page and analysis board from the Chess Puzzles page shell.

  python3 scripts/gen_chess_pages.py

Writes site/games/chess/index.html and site/games/chess/analysis/index.html. The head (fonts, theme, site CSS),
the games dock and the footer are copied from site/games/chess-puzzles/index.html, so the three chess pages stay in
step; the AdSense tag is left out (chess pages carry no ads until Ben decides otherwise). The text, FAQ and JSON-LD
for each page live below. Edit them here and rerun rather than editing the generated HTML by hand.
"""
import json, re, html
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent; SITE = ROOT / "site"
src = (SITE / "games/chess-puzzles/index.html").read_text()
head_end = src.index("</head>")
head = src[:head_end]
# strip page-specific head bits, rebuild
head_tail = head[head.index('<link rel="icon"'):]
head_tail = re.sub(r'\s*<script async src="https://pagead2[^\n]*\n', "\n", head_tail)
dock_start = src.index('    <nav class="game-dock"'); dock_end = src.index('      <div class="games-wrap">')
dock = src[dock_start:dock_end]
dock = dock.replace(' aria-current="page"', "")
top = src[src.index("  <body>"):src.index('    <main id="main-content"')]
footer = src[src.index("    <footer class=\"footer\">"):]
scripts_core = """    <script src="/games/core.js" defer></script>
    <script src="/games/fx.js" defer></script>
    <script src="/games/sync.js" defer></script>
    <script src="/games/achievements.js" defer></script>
    <script src="/games/goals.js" defer></script>
    <script src="/games/dock.js" defer></script>
    <script src="/games/chess/board.js" defer></script>
    <script src="/games/chess/engine.js" defer></script>
    <script src="/games/chess/play.js" defer></script>
"""
def esc(s): return html.escape(s, quote=True)

STEP_ICONS = {
 "first": ('Go to the start', 'M4 4h2v12H4zM16 4v12L7 10z'),
 "prev": ('Back one move', 'M14 4v12L5 10z'),
 "next": ('Forward one move', 'M6 4v12l9-6z'),
 "last": ('Go to the end', 'M14 4h2v12h-2zM4 4v12l9-6z'),
}
def step(k):
    lab, d = STEP_ICONS[k]
    return f'<button type="button" class="btn btn-ghost ch-step" id="cx-{k}" aria-label="{lab}"><svg class="ch-ico" viewBox="0 0 20 20" aria-hidden="true" focusable="false"><path d="{d}"/></svg></button>'

BOARD = """            <div class="cx-player cx-player--top"><span class="cx-name" id="cx-top-name"></span><span class="cx-clock" id="cx-top-clock" role="timer" hidden></span></div>
            <div class="cx-boardrow">
              <div class="cx-evalbar" id="cx-evalbar" hidden aria-hidden="true"><span class="cx-evalfill" id="cx-evalfill"></span><span class="cx-evalnum" id="cx-evalnum"></span></div>
              <div class="cb-wrap" id="ch-wrap">
                <div class="cb-board" id="ch-board" role="group" aria-label="Chess board"></div>
                <div class="ch-promo" id="ch-promo" hidden role="dialog" aria-modal="true" aria-label="Promote the pawn to">
                  <button type="button" class="ch-promo-opt" data-p="q" aria-label="Queen"><span class="cb-piece" data-t="Q" aria-hidden="true"></span></button>
                  <button type="button" class="ch-promo-opt" data-p="n" aria-label="Knight"><span class="cb-piece" data-t="N" aria-hidden="true"></span></button>
                  <button type="button" class="ch-promo-opt" data-p="r" aria-label="Rook"><span class="cb-piece" data-t="R" aria-hidden="true"></span></button>
                  <button type="button" class="ch-promo-opt" data-p="b" aria-label="Bishop"><span class="cb-piece" data-t="B" aria-hidden="true"></span></button>
                  <button type="button" class="ch-promo-x" data-p="" aria-label="Cancel the promotion">Cancel</button>
                </div>
              </div>
            </div>
            <div class="cx-player cx-player--bot"><span class="cx-name" id="cx-bot-name"></span><span class="cx-clock" id="cx-bot-clock" role="timer" hidden></span></div>
"""
TYPE = """            <form class="ch-type" id="ch-type" hidden>
              <label for="ch-type-in">Type a move</label>
              <input id="ch-type-in" autocomplete="off" autocapitalize="off" spellcheck="false" enterkeyhint="go" placeholder="Nf3 or g1f3" aria-describedby="ch-type-help">
              <button type="submit" class="btn btn-ghost">Play</button>
              <span class="visually-hidden" id="ch-type-help">Use chess notation such as Nf3, exd5 or e8=Q, or the two squares such as g1f3.</span>
            </form>
"""
psrc = src
SETTINGS = psrc[psrc.index('          <details class="ch-settings" id="ch-settings">'):psrc.index('          <details class="ch-fen">')]
SETTINGS = SETTINGS.replace("<span>Promote to a queen without asking. A puzzle whose answer needs another piece still asks.</span>", "<span>Promote to a queen without asking</span>")
SETTINGS = re.sub(r'\s*<label class="ch-set-row"><span>Replay speed</span>.*?</label>', "", SETTINGS)
SETTINGS = "\n".join("  " + l if l else l for l in SETTINGS.split("\n"))

MOVES = f"""              <section class="cx-panel" aria-labelledby="cx-moves-h">
                <h2 class="cx-h" id="cx-moves-h">Moves</h2>
                <p class="cx-opening" id="cx-opening"></p>
                <ol class="cx-moves" id="cx-moves" aria-label="Moves played"></ol>
                <div class="ch-steps" role="group" aria-label="Step through the game">{step("first")}{step("prev")}{step("next")}{step("last")}<button type="button" class="btn btn-ghost ch-step" id="cx-flip">Flip</button></div>
                <p class="ch-keys">Arrow keys step through the moves. Home and End jump to the start and the end.</p>
              </section>
"""
EXPORT = """              <details class="cx-export">
                <summary>Save or share the game</summary>
                <div class="game-actions">
                  <button type="button" class="btn btn-ghost" id="cx-pgn-download">Download PGN</button>
                  <button type="button" class="btn btn-ghost" id="cx-pgn-copy">Copy PGN</button>
                  <button type="button" class="btn btn-ghost" id="cx-fen-copy">Copy FEN</button>
                </div>
                <p class="cx-fen-line">Position: <code id="cx-fen"></code></p>
              </details>
"""

PLAY_MAIN = """        <section class="cx-setup" id="cx-setup" aria-labelledby="cx-setup-h">
          <h2 id="cx-setup-h">New game</h2>
          <form id="cx-setup-form" class="cx-setup-form">
            <fieldset class="cx-seg">
              <legend>Opponent</legend>
              <label><input type="radio" name="opp" value="bot" checked><span>The computer</span></label>
              <label><input type="radio" name="opp" value="friend"><span>A friend on this device</span></label>
            </fieldset>
            <div class="cx-level-row" id="cx-level-row">
              <label class="ch-set-row"><span>Strength</span><select id="cx-level"></select></label>
              <p class="ch-set-note" id="cx-level-note"></p>
            </div>
            <fieldset class="cx-seg">
              <legend>You play</legend>
              <label><input type="radio" name="color" value="w" checked><span>White</span></label>
              <label><input type="radio" name="color" value="b"><span>Black</span></label>
              <label><input type="radio" name="color" value="random"><span>Either</span></label>
            </fieldset>
            <label class="ch-set-row"><span>Clock</span><select name="clock">
              <option value="none">No clock</option>
              <option value="1+0">Bullet, 1 minute</option>
              <option value="2+1">Bullet, 2 minutes plus 1 second a move</option>
              <option value="3+2">Blitz, 3 minutes plus 2 seconds a move</option>
              <option value="5+0">Blitz, 5 minutes</option>
              <option value="10+0">Rapid, 10 minutes</option>
              <option value="15+10">Rapid, 15 minutes plus 10 seconds a move</option>
              <option value="30+0">Classical, 30 minutes</option>
            </select></label>
            <div class="game-actions"><button type="submit" class="gbtn" id="cx-setup-go">Start the game</button></div>
          </form>
        </section>
        <div class="cx-game" id="cx-game" hidden>
          <p class="ch-msg" id="cx-status" role="status" aria-live="polite"></p>
          <p class="visually-hidden" id="cx-sr" aria-live="polite"></p>
          <div class="cx-layout">
            <div class="cx-boardcol">
""" + BOARD + TYPE + """            </div>
            <div class="cx-side">
              <section class="game-result cx-over" id="cx-over" hidden aria-labelledby="cx-over-head">
                <h2 id="cx-over-head"></h2>
                <p class="game-reveal" id="cx-over-why"></p>
                <div class="game-actions">
                  <button type="button" class="gbtn" id="cx-review-game">Review the game</button>
                  <button type="button" class="btn btn-ghost" id="cx-new">New game</button>
                </div>
              </section>
              <div class="game-actions cx-actions" id="cx-play-actions">
                <button type="button" class="btn btn-ghost" id="cx-hint">Hint</button>
                <button type="button" class="btn btn-ghost" id="cx-takeback">Take back</button>
                <button type="button" class="btn btn-ghost" id="cx-draw">Offer a draw</button>
                <button type="button" class="btn btn-ghost" id="cx-resign">Resign</button>
                <button type="button" class="btn btn-ghost" id="cx-abort">New game</button>
              </div>
""" + MOVES + EXPORT + """            </div>
          </div>
""" + SETTINGS + """        </div>
"""

ANALYSIS_MAIN = """        <div class="cx-game" id="cx-game">
          <p class="ch-msg" id="cx-status" role="status" aria-live="polite"></p>
          <p class="visually-hidden" id="cx-sr" aria-live="polite"></p>
          <div class="cx-layout">
            <div class="cx-boardcol">
""" + BOARD + TYPE + """              <aside class="cx-mark-note" id="cx-mark-note" hidden aria-live="polite">
                <p class="cx-mark-word" id="cx-mark-word"></p>
                <p class="cx-mark-why" id="cx-mark-why"></p>
              </aside>
            </div>
            <div class="cx-side">
              <section class="cx-panel" aria-labelledby="cx-engine-h">
                <div class="cx-panel-head">
                  <h2 class="cx-h" id="cx-engine-h">Engine</h2>
                  <label class="cx-toggle"><input type="checkbox" id="cx-engine-on" checked><span>On</span></label>
                </div>
                <p class="cx-depth" id="cx-depth">Stockfish 19 starts when you open the page.</p>
                <ol class="cx-lines" id="cx-lines" aria-label="The engine's best lines"></ol>
              </section>
""" + MOVES + """              <section class="cx-panel" aria-labelledby="cx-review-h">
                <h2 class="cx-h" id="cx-review-h">Game review</h2>
                <p class="ch-set-note">Grades every move: best, inaccuracy, mistake or blunder, and marks only moves and sacrifices that work.</p>
                <div class="game-actions"><button type="button" class="gbtn" id="cx-review-run">Review this game</button></div>
                <div class="cx-review-progress" id="cx-review-progress" hidden><progress id="cx-review-bar" value="0" max="1"></progress><span id="cx-review-progress-text"></span></div>
                <div class="cx-review-out" id="cx-review-out" hidden>
                  <div class="game-statline">
                    <div><b id="cx-acc-w"></b><span>White</span></div>
                    <div><b id="cx-acc-b"></b><span>Black</span></div>
                  </div>
                  <p class="ch-set-note"><span id="cx-cnt-w"></span><br><span id="cx-cnt-b"></span></p>
                  <svg class="cx-graph" id="cx-graph" viewBox="0 0 300 60" preserveAspectRatio="none" role="img" aria-label="How the evaluation moved over the game. Click to jump to a move."></svg>
                  <div class="game-actions">
                    <button type="button" class="btn btn-ghost" id="cx-mark-prev">Previous mistake</button>
                    <button type="button" class="btn btn-ghost" id="cx-mark-next">Next mistake</button>
                  </div>
                </div>
              </section>
              <section class="cx-panel" aria-labelledby="cx-book-h">
                <h2 class="cx-h" id="cx-book-h">Opening book</h2>
                <ul class="cx-book" id="cx-book" aria-label="Book moves from this position"></ul>
                <p class="ch-set-note" id="cx-book-empty" hidden>This position has left the book of named openings.</p>
              </section>
              <section class="cx-panel" aria-labelledby="cx-learn-h">
                <h2 class="cx-h" id="cx-learn-h">Learn an opening</h2>
                <label class="ch-set-row cx-learn-row"><span>Search by name or ECO code</span><input type="search" id="cx-learn-q" placeholder="Sicilian, Ruy Lopez, B90" autocomplete="off"></label>
                <ul class="cx-learn" id="cx-learn-list"></ul>
                <p class="ch-set-note" id="cx-learn-empty" hidden>No opening by that name.</p>
              </section>
              <section class="cx-panel" aria-labelledby="cx-import-h">
                <h2 class="cx-h" id="cx-import-h">Load a game or position</h2>
                <form id="cx-import" class="cx-import">
                  <label for="cx-import-text" class="ch-set-note">Paste a PGN from any chess site, or a FEN.</label>
                  <textarea id="cx-import-text" rows="4" spellcheck="false"></textarea>
                  <div class="game-actions">
                    <button type="submit" class="btn btn-ghost">Load</button>
                    <button type="button" class="btn btn-ghost" id="cx-reset">Start position</button>
                  </div>
                  <p class="ch-set-note" id="cx-import-msg" role="status"></p>
                </form>
              </section>
""" + EXPORT + """            </div>
          </div>
""" + SETTINGS + """        </div>
"""

CREDIT = '<p class="quiz-credit">The engine is <a href="https://stockfishchess.org/" rel="noopener">Stockfish 19</a>, free software under the GNU GPL version 3, running in your browser from this site; its licence and source are listed in <a href="/assets/vendor/stockfish/SOURCE.md">SOURCE.md</a>. Opening names come from <a href="https://github.com/lichess-org/chess-openings" rel="noopener">lichess-org/chess-openings</a> (CC0). Chess rules are handled by <a href="https://github.com/jhlywa/chess.js" rel="noopener">chess.js</a> (BSD). The Classic, Chessnut and Fantasy piece sets are by Colin M. L. Burnett (BSD), Alexis Luengas (Apache 2.0) and Maurizio Monge (MIT); the Purplelink and High visibility sets are our own.</p>'

PAGES = {
 "chess": dict(
   path="games/chess/", mode="play", h1="Play Chess",
   title="Play Chess against Stockfish or a friend, free and in your browser",
   desc="Play chess against Stockfish at eight levels from beginner to full strength, or against a friend on one device. Clocks, hints, takebacks, PGN download and a move-by-move review. No sign-up.",
   lede="Play a full game against the computer at the strength you choose, or pass the device to a friend. Every game can be reviewed move by move afterwards on the analysis board.",
   main=PLAY_MAIN, og="games-chess", ogalt="Play Chess on Purplelink",
   features=["Stockfish 19 at eight levels, with honest strength labels", "Pass-and-play against a friend", "Bullet, blitz, rapid and classical clocks", "Hints, takebacks, draw offers and resignation", "PGN download and copy", "Opening names and a move-by-move game review"],
   faq=[
    ("How strong is the computer?", "Levels 3 to 7 use Stockfish's own strength limit. Its authors calibrated that limit against other engines on the CCRL rating list, in one-minute games, so the labels (about 1400 to about 2600) are a rough guide to a human rating, not an exact match. Levels 1 and 2 are weaker than the limit allows: they pick among the engine's top moves and slip on purpose, and carry no number because nobody has calibrated them. Level 8 is full strength, far above any human."),
    ("Does the engine run on your server?", "No. Stockfish runs in your browser as WebAssembly, loaded from this site when the game starts. Your moves are not sent anywhere, and once the engine has loaded the game keeps working without a connection."),
    ("Can I take a move back?", "Yes. Against the computer, Take back undoes your last move and its reply. Against a friend it undoes one move. Hints and takebacks are free; the end-of-game note lists how many hints you used."),
    ("How do the clocks work?", "Pick a time control before the game. The side to move loses time; a move adds the increment, if there is one. Running out of time loses, unless the other side has no pieces left that could give mate, which is a draw. In a friend game the clocks start after both first moves."),
    ("Can I save a game?", "Yes. A game in progress is kept on this device, so a reload picks up where you left off. Download PGN saves the game in the standard format every chess site and program reads."),
    ("What does Review the game do?", "It opens the game on the analysis board and has Stockfish grade every move. Inaccuracies, mistakes and blunders get the usual ?!, ? and ?? marks, with the better move and a one-line reason. Moves that were the only good option, and sacrifices that work, get marked too."),
   ],
   howto=["Choose the computer or a friend, your colour and a clock.", "Drag a piece, or tap it and then tap the square. Turn on typed moves in the settings to type Nf3 or g1f3.", "Use Hint for a suggested move, or Take back to undo.", "When the game ends, press Review the game to see every mistake and the better move."],
   prose="""        <div class="games-prose">
        <h2>How it works</h2>
        <p>Set up a game, then play by dragging or tapping pieces. Against the computer, Stockfish answers after a short pause. Against a friend, the board stays the same way up and each player moves in turn. The game ends by checkmate, stalemate, resignation, agreement, the clock, threefold repetition, the 50-move rule or insufficient material, the same as over the board.</p>
        <h2>Strength levels</h2>
        <table class="games-table">
          <thead><tr><th scope="col">Level</th><th scope="col">Strength</th></tr></thead>
          <tbody>
            <tr><td>1. Beginner</td><td>Not calibrated</td></tr><tr><td>2. Casual</td><td>Not calibrated</td></tr><tr><td>3. Club</td><td>About 1400</td></tr><tr><td>4. Strong club</td><td>About 1700</td></tr>
            <tr><td>5. Expert</td><td>About 2000</td></tr><tr><td>6. Master</td><td>About 2300</td></tr><tr><td>7. Grandmaster</td><td>About 2600</td></tr><tr><td>8. Full strength</td><td>Far above any human</td></tr>
          </tbody>
        </table>
        <h2>Questions</h2>
{faq}
        {credit}
        </div>
        <div class="games-prose">
          <h2>More chess</h2>
          <ul class="games-related">
          <li><a href="/games/chess/analysis/"><strong>Analysis board</strong></a>: set up any position or paste a game, see Stockfish's best lines, explore named openings and grade every move.</li>
          <li><a href="/games/chess-puzzles/"><strong>Chess Puzzles</strong></a>: unlimited rated tactics from the Lichess database, plus a three-minute Rush.</li>
          </ul>
        </div>
"""),
 "analysis": dict(
   path="games/chess/analysis/", mode="analysis", h1="Chess Analysis Board",
   title="Chess Analysis Board: free Stockfish analysis, opening explorer and game review",
   desc="A free chess analysis board with Stockfish 19 in your browser. See the best lines, explore named openings, paste a PGN and have every move graded for inaccuracies, mistakes and blunders.",
   lede="Move pieces for either side and Stockfish shows the evaluation and its three best lines as you go. Paste a game to have every move graded, or look up an opening by name and step through its moves.",
   main=ANALYSIS_MAIN, og="games-chess-analysis", ogalt="The Purplelink chess analysis board",
   features=["Stockfish 19 in the browser, with an evaluation bar and three best lines", "Game review with inaccuracy, mistake and blunder marks", "Only-move and sacrifice marks", "Opening book of 3,865 named lines (CC0)", "PGN and FEN import and export"],
   faq=[
    ("Is the analysis really free?", "Yes. Stockfish runs in your browser as WebAssembly, loaded from this site, so there is no server to pay for and no limit on how much you analyse. Nothing you load is uploaded."),
    ("How are moves graded?", "For each move, Stockfish scores the position before and after it and turns both scores into a winning percentage for the side that moved. A move that lowers it by 5 points is an inaccuracy (?!), by 10 points a mistake (?) and by 15 points a blunder (??). These are the thresholds Lichess uses, so the marks are comparable."),
    ("What are only moves and brilliant moves?", "An only move (!) is the engine's best move in a position where every other move is clearly worse. A brilliant move (!!) is a best move that offers up material, a knight or more, and still holds the position. They are rare, by design."),
    ("How accurate is the review?", "Each position gets a fast search to depth 14. That finds most tactical mistakes, but it can miss deep tactics and misjudge long endgames. The engine's own first choice is never marked as an error. For a closer look at one position, step to it after the review and let the live engine run; it keeps searching deeper."),
    ("Where does the opening book come from?", "From lichess-org/chess-openings, a public-domain (CC0) list of 3,865 named lines with their ECO codes. The book shows the named continuations from the current position; once a game leaves them, it says so."),
    ("Can I load a game from another site?", "Yes. Paste the PGN that Lichess, Chess.com or any chess program exports. A FEN loads a single position."),
   ],
   howto=["Make moves for either side, or paste a PGN or FEN and press Load.", "Read the evaluation bar and the three best lines; click a line to play its first move.", "Press Review this game to grade every move, then use Next mistake to jump to each one.", "Search Learn an opening by name to load and step through its main line."],
   prose="""        <div class="games-prose">
        <h2>How it works</h2>
        <p>The board accepts moves for both sides. Stockfish searches each new position at once and keeps going deeper while you think. The bar beside the board shows who is better, from White's side: a full bar is a win, half is level. Making a move from an earlier position starts a new line from there.</p>
        <h2>Marks used in the review</h2>
        <table class="games-table">
          <thead><tr><th scope="col">Mark</th><th scope="col">Meaning</th></tr></thead>
          <tbody>
            <tr><td>??</td><td>Blunder: the mover&#x27;s winning percentage drops 15 points or more</td></tr><tr><td>?</td><td>Mistake: drops 10 to 15 points</td></tr><tr><td>?!</td><td>Inaccuracy: drops 5 to 10 points</td></tr>
            <tr><td>!</td><td>Only move: the one move that holds</td></tr><tr><td>!!</td><td>Brilliant: a sound sacrifice of a piece or more</td></tr>
          </tbody>
        </table>
        <h2>Questions</h2>
{faq}
        {credit}
        </div>
        <div class="games-prose">
          <h2>More chess</h2>
          <ul class="games-related">
          <li><a href="/games/chess/"><strong>Play Chess</strong></a>: a full game against Stockfish at eight levels, or a friend on the same device, with clocks.</li>
          <li><a href="/games/chess-puzzles/"><strong>Chess Puzzles</strong></a>: unlimited rated tactics from the Lichess database, plus a three-minute Rush.</li>
          </ul>
        </div>
"""),
}

def jsonld(p):
    url = "https://purplelink.llc/" + p["path"]; img = f"https://purplelink.llc/assets/og/{p['og']}.png"
    crumbs = [("Purplelink", "https://purplelink.llc/"), ("Games", "https://purplelink.llc/games/")]
    if p["mode"] == "analysis": crumbs.append(("Play Chess", "https://purplelink.llc/games/chess/"))
    crumbs.append((p["h1"], url))
    g = {"@context": "https://schema.org", "@graph": [
      {"@type": "Organization", "@id": "https://purplelink.llc/#organization", "name": "Purplelink LLC", "url": "https://purplelink.llc/",
       "sameAs": ["https://www.youtube.com/@PurplelinkPL", "https://github.com/purplelink-llc"]},
      {"@type": "WebPage", "@id": url + "#webpage", "url": url, "name": p["title"], "description": p["desc"], "inLanguage": "en",
       "isPartOf": {"@type": "WebSite", "@id": "https://purplelink.llc/#website", "url": "https://purplelink.llc/", "name": "Purplelink"},
       "about": {"@id": url + "#app"}, "mainEntity": {"@id": url + "#app"}, "breadcrumb": {"@id": url + "#breadcrumb"},
       "primaryImageOfPage": {"@type": "ImageObject", "url": img, "width": 1200, "height": 630},
       "datePublished": "2026-12-03", "dateModified": "2026-12-03",
       "speakable": {"@type": "SpeakableSpecification", "cssSelector": [".game-lede", "h1"]}},
      {"@type": "WebApplication", "@id": url + "#app", "name": p["h1"], "url": url, "description": p["lede"],
       "applicationCategory": "GameApplication", "applicationSubCategory": "Chess", "genre": "Chess",
       "operatingSystem": "Any (web-based)", "browserRequirements": "Requires JavaScript and WebAssembly", "inLanguage": "en",
       "isAccessibleForFree": True, "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"},
       "featureList": p["features"], "image": img, "datePublished": "2026-12-03", "dateModified": "2026-12-03",
       "publisher": {"@id": "https://purplelink.llc/#organization"}, "author": {"@id": "https://purplelink.llc/#organization"}},
      {"@type": "HowTo", "@id": url + "#howto", "name": "How to use " + p["h1"], "totalTime": "PT5M",
       "step": [{"@type": "HowToStep", "position": i + 1, "text": t} for i, t in enumerate(p["howto"])]},
      {"@type": "FAQPage", "@id": url + "#faq", "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in p["faq"]]},
      {"@type": "BreadcrumbList", "@id": url + "#breadcrumb", "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": n, "item": u} for i, (n, u) in enumerate(crumbs)]},
    ]}
    body = json.dumps(g, indent=2, ensure_ascii=False)
    return '    <script type="application/ld+json">\n' + "\n".join("    " + l for l in body.split("\n")) + "\n    </script>\n"

for key, p in PAGES.items():
    url = "https://purplelink.llc/" + p["path"]; img = f"https://purplelink.llc/assets/og/{p['og']}.png"
    t, d = esc(p["title"]), esc(p["desc"])
    h = f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta name="robots" content="index, follow, max-image-preview:large">
    <title>{t}</title>
    <meta name="description" content="{d}">
    <link rel="canonical" href="{url}">
    <meta property="og:title" content="{t}">
    <meta property="og:description" content="{d}">
    <meta property="og:type" content="website">
    <meta property="og:url" content="{url}">
    <meta property="og:site_name" content="Purplelink">
    <meta property="og:locale" content="en_US">
    <meta property="og:image" content="{img}">
    <meta property="og:image:width" content="1200">
    <meta property="og:image:height" content="630">
    <meta property="og:image:alt" content="{esc(p['ogalt'])}">
    <meta name="twitter:card" content="summary_large_image">
    <meta name="twitter:title" content="{t}">
    <meta name="twitter:description" content="{d}">
    <meta name="twitter:image" content="{img}">
    <meta name="twitter:image:alt" content="{esc(p['ogalt'])}">
""" + jsonld(p) + "    " + head_tail.rstrip() + "\n</head>\n"
    faq = "\n".join(f"        <h3>{esc(q)}</h3>\n        <p>{esc(a)}</p>" for q, a in p["faq"])
    body = (top + f'    <main id="main-content" class="games" data-g="chess" data-cx-mode="{p["mode"]}">\n' + dock +
      '      <div class="games-wrap cx-wrap">\n        <div class="game-head">\n          <h1>' + p["h1"] + '</h1>\n        </div>\n' +
      f'        <p class="game-lede">{esc(p["lede"])}</p>\n' +
      '        <p class="mode-switch" role="group" aria-label="Chess"><a class="mode-opt" href="/games/chess/"' + (' aria-current="page"' if key == "chess" else "") + '>Play</a><a class="mode-opt" href="/games/chess/analysis/"' + (' aria-current="page"' if key == "analysis" else "") + '>Analysis board</a><a class="mode-opt" href="/games/chess-puzzles/">Puzzles</a></p>\n' +
      p["main"] + p["prose"].replace("{faq}", faq).replace("{credit}", CREDIT) +
      '        <p class="games-note"><a href="/games/">All daily games</a></p>\n      </div>\n    </main>\n\n' + scripts_core + footer)
    out = SITE / p["path"] / "index.html"; out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(h + body)
    print("wrote", out.relative_to(ROOT))
