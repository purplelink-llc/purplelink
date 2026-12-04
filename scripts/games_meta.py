"""Search and answer-engine copy for every /games/ page, kept apart from the page markup.

Each entry feeds scripts/gen_games_pages.py: the <title>, meta description, the one-paragraph answer shown at the top
of the page (also marked as speakable), HowTo steps for JSON-LD, tips, related games and the share-card file.
Voice: calm, plain, specific. No marketing words, no emojis, no dashes.
"""

SITE_NAME = "Purplelink"
FOUNDED = "2026-10-04"   # games section launch date

GAMES = {
    "games/linkle/": dict(
        slug="linkle", name="Linkle", genre="Word game", minutes=3,
        title="Linkle: a free daily five-letter word game with a new twist each day",
        desc="Guess the hidden five-letter word in six tries. Linkle is free, has a new word every day and a different twist each weekday, and needs no account.",
        answer="Linkle is a free daily word game. Guess the hidden five-letter word in six tries, using the colored tiles as clues. A new word arrives at midnight, and each weekday adds its own twist: a revealed first letter, an extra guess, a vowel count, and more.",
        features=["Six guesses to find a five-letter word", "A different rule every weekday", "Ranks and a weekly tracker", "Share your result as plain text, with no spoilers"],
        steps=[("Type a five-letter word", "Use your keyboard or the on-screen keys, then press Enter. The word must be in the word list."),
               ("Read the tiles", "Purple means the right letter in the right place. Striped yellow means the letter is in the word somewhere else. Gray means it is not in the word."),
               ("Check the day's twist", "The banner above the board states today's rule, such as a revealed first letter or a seventh guess."),
               ("Solve it in six tries or fewer", "Use each result to narrow the possibilities, then copy your result to share it.")],
        tips=["Open with a word that uses common, different letters, such as a mix of vowels and consonants, so the first row tells you as much as possible.",
              "A guess does not have to be a possible answer. Use it to test letters you have not tried yet.",
              "A word can contain the same letter twice. A tile marked present for one E does not rule out a second E.",
              "On Friday the answer never repeats a letter and on Saturday it always does, which narrows the list quickly.",
              "On Sunday's hard mode, every hint you have found has to be used in your next guess, so plan two guesses ahead."],
        related=["quadlink", "crossword", "peaklink"], og_photo="dsc-3940"),
    "games/quadlink/": dict(
        slug="quadlink", name="Quadlink", genre="Word game", minutes=5,
        title="Quadlink: a free daily four-board word game",
        desc="Solve four five-letter words at once in nine guesses. Quadlink is a free daily word puzzle where every guess is scored on all four boards.",
        answer="Quadlink is a free daily word game where you solve four hidden five-letter words at once in nine guesses. Every guess is scored against all four boards at the same time, so a good guess works four times over.",
        features=["Four boards, nine guesses", "One shared keyboard with a bar per board", "Free, no account needed"],
        steps=[("Enter a five-letter word", "Type it and press Enter. The same guess is checked against all four boards."),
               ("Read each board", "Each board uses the same colors as Linkle: purple for right, striped yellow for misplaced, gray for absent."),
               ("Watch the keyboard bars", "Under each key, four small bars show what is known about that letter on boards one to four."),
               ("Solve all four", "A board stops taking guesses once you solve it. You win when all four are solved within nine guesses.")],
        tips=["Start with two or three words that cover many different letters before you commit to any one board.",
              "Finish the board that is closest to solved first, because its guesses also feed the others.",
              "Prefer valid words that fit more than one board, since one guess can score on several at once.",
              "Letters can repeat across boards, so a gray tile on one board says nothing about the others."],
        related=["linkle", "crossword", "peaklink"], og_photo="dsc-8610"),
    "games/crossword/": dict(
        slug="crossword", name="Daily Crossword", genre="Crossword puzzle", minutes=10,
        title="Daily Crossword: a free themeless puzzle, easy Monday to hard Sunday",
        desc="A free themeless crossword, easiest on Monday and hardest on Sunday, with letter, word and puzzle checking. New crosswords stop after November 14, 2026, and the last one stays here to play again. No account needed.",
        answer="Daily Crossword is a free themeless crossword puzzle. New crosswords stop after November 14, 2026; after that the last puzzle stays here to play again. You can check one letter, one word or the whole puzzle, or turn on auto-check.",
        features=["Grids from 9 by 9 on Monday to 15 by 15 on Sunday", "Check a letter, a word or the puzzle, plus auto-check", "Reveal a letter, a word or the puzzle", "Best time per weekday for unaided solves"],
        steps=[("Select a clue or a square", "Click a square and type. Click it again, or press Space, to switch between across and down."),
               ("Fill in the answers", "Arrow keys move around the grid, Tab jumps to the next clue and Backspace deletes."),
               ("Check as you go", "Check a letter, a word or the whole puzzle, or turn on auto-check to flag wrong letters as you type."),
               ("Finish the grid", "When every square is right you see your time, streak and best time for that weekday.")],
        tips=["Fill in the short answers you are sure of first, since they give you crossing letters for the long ones.",
              "Plurals usually end in S, and past-tense clues usually end in ED. The clue matches the answer's tense and number.",
              "A question mark at the end of a clue means light wordplay.",
              "On a phone, tap a square and use the on-screen keyboard. Tap the same square again to switch direction."],
        related=["linkle", "quadlink", "peaklink"], og_photo="dsc-4267"),
    "games/chess-puzzles/": dict(
        slug="chess-puzzles", name="Chess Puzzles", genre="Chess puzzle", minutes=2,
        title="Chess Puzzles: unlimited rated tactics from the Lichess database",
        desc="Free, unlimited chess puzzles with a rating that rises and falls as you solve. Puzzles come from the Lichess database. Sign in to join the leaderboard.",
        answer="Chess Puzzles is a free, unlimited chess tactics trainer. Each puzzle is picked near your rating from the Lichess puzzle database. Solve it and your rating goes up, miss it and it goes down, with no daily limit.",
        features=["Unlimited puzzles, picked near your rating", "Rush: three minutes, as many as you can", "An Elo-style puzzle rating", "Optional leaderboard for signed-in players", "Puzzles from the Lichess database (CC0)"],
        steps=[("See the position", "The opponent has just moved. Find the best move for the side shown at the bottom of the board."),
               ("Play your moves", "Click a piece, then its destination square. After each correct move the opponent replies and you continue."),
               ("Solve or miss", "The first wrong move ends the puzzle and shows the correct line. A checkmate always counts."),
               ("Watch your rating", "A solve raises your rating, more so when the puzzle is rated above you. A miss lowers it. Then take the next puzzle.")],
        tips=["Check every forcing move first: checks, captures and threats, in that order.",
              "Look at what the opponent's last move changed. Puzzles start right after a mistake or a sacrifice.",
              "Ratings settle after about 20 puzzles, so do not read much into the first few results.",
              "If you cannot see it in a minute, use Show solution. It counts as a miss, but reading the line is still practice.",
              "Easier puzzles gain little when you solve them and cost a lot when you miss, so a streak of easy wins is not a shortcut."],
        related=["leaderboard", "linkle", "quadlink"], og_photo="dsc-6626-edit"),
    "games/leaderboard/": dict(
        slug="leaderboard", name="Leaderboards", genre="Ratings", minutes=1,
        title="Game leaderboards: all-time wins, streaks and puzzle ratings",
        desc="Who did best today on every daily game, plus all-time boards by wins, best streak and average percentile, plus a rating board for Chess Puzzles. Players join by choice.",
        answer="The Purplelink leaderboards rank every daily game by wins, best streak and average percentile, and list the highest ratings in Chess Puzzles. Only signed-in players who choose to appear are listed, under their display name.",
        features=["Today and yesterday boards for every daily game", "All-time wins, best streak and average percentile for every daily game", "Top 100 by rating for Chess Puzzles", "Your rank even when you are outside the top 100", "Opt-in, with a display name only"],
        steps=[("Play", "Finish daily puzzles, or rated puzzles in Chess Puzzles."),
               ("Sign in", "Use the email link on your account page so your results are kept on the server."),
               ("Pick a display name", "Choose a name on the account page. It is the only thing shown."),
               ("Join the board", "Turn on the leaderboard on the account page or after a puzzle. You can leave at any time.")],
        tips=["The weekly board needs at least three rated puzzles that week and resets on Monday.",
              "Ratings are server-checked: the rating service only accepts reports for real puzzles in a plausible time.",
              "You can switch the leaderboard off at any time and your row is removed."],
        related=["chess-puzzles", "linkle", "quadlink"], og_photo="dsc-3940"),
    "games/peaklink/": dict(
        slug="peaklink", name="Peaklink", genre="Geography game", minutes=3,
        title="Peaklink: a free daily mountain guessing game",
        desc="Guess the mystery mountain in eight tries. Each guess compares continent, country, height, latitude, longitude and whether it is a volcano. Free, new every day.",
        answer="Peaklink is a free daily geography game about mountains. Guess the mystery peak in eight tries. After each guess, every column (continent, country, height, latitude, longitude and volcano) shows whether you matched, were close, or were off, with arrows for the numbers.",
        features=["Eight guesses, one mountain a day", "Countries are a set, so shared peaks count as partly right", "Height, latitude and longitude arrows", "Open data: Wikidata (CC0)"],
        steps=[("Type a mountain", "Pick it from the list as you type."),
               ("Read the row", "Purple means the same. Striped yellow means close, or a shared country. An arrow points the way for numbers."),
               ("Home in", "Height and the compass arrows narrow the range; volcano splits the list."),
               ("Solve in eight or fewer", "A hint appears after four guesses.")],
        tips=["Try a famous high peak first: its height arrow tells you whether to go up or down the range of altitudes.",
              "Peaks on a border list two countries, and sharing one counts as close.",
              "Volcanoes cluster along a few belts, so a yes narrows the map fast."],
        related=["linkle", "quadlink", "crossword"], og_photo="dsc-8610"),
}

HUB = dict(
    title="Free daily games: Linkle, Quadlink, crossword and more",
    desc="Free daily puzzles from Purplelink: a word game, a four-board word game and a mountain guessing game, new every midnight, plus a crossword and unlimited chess puzzles.",
    answer="Purplelink's daily games are a set of free puzzles that change every day at midnight: Linkle, Quadlink and Peaklink (guess the mountain). Lockerlink, which links two NBA players through their teammates, now lives on Circled Hoops. There is also a themeless crossword; new crosswords stop after November 14, 2026, and the last one stays to play again. You can play without an account. The daily games have no third-party ads. Chess Puzzles adds unlimited rated puzzles and leaderboards, and shows Google ads.",
    og_photo="dsc-3940",
)
