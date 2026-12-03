#!/usr/bin/env python3
"""Build the puzzles behind Chess Puzzles from the Lichess puzzle database (CC0).

  pip install zstandard
  python3 scripts/fetch_chess_pool.py path/to/lichess_db_puzzle.csv.zst

One pass over the database writes:
  site/games/data/chess-pool/<bucket>.json     rated play: PER_BUCKET puzzles in every 100-point bucket
  site/games/data/chess-themes/<theme>.json    theme practice: up to PER_BAND puzzles per 200-point band, per theme
  site/games/data/chess-themes/index.json      the themes offered, with how many puzzles each has
  site/games/data/chess-daily.json             the daily puzzle list (one a day, the same for everyone)
  netlify/lib/chess-index.json                 {id: [rating, number of moves]} for every puzzle above, so the rating
                                               service can check a report. Ids already in the index are kept, so a
                                               puzzle in progress when this ships still rates.
Each list keeps the most popular, most played puzzles, then a seeded shuffle picks among them, so a rebuild from the
same database gives the same files. The snapshot is committed; nothing at runtime touches the network.
"""
import base64, csv, heapq, io, json, random, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "site" / "games" / "data"
POOL, THEMES, DAILY = DATA / "chess-pool", DATA / "chess-themes", DATA / "chess-daily.json"
INDEX = ROOT / "netlify" / "lib" / "chess-index.json"
LO, HI, STEP, PER_BUCKET = 500, 2900, 100, 480
BAND, PER_BAND = 200, 40
DAILY_DAYS, DAILY_LO, DAILY_HI = 730, 1300, 2000
MIN_POP, MIN_PLAYS, MAX_RD = 88, 2500, 90

# the themes a player can pick, in the order the page lists them
THEME_LIST = ["mateIn1", "mateIn2", "mateIn3", "fork", "pin", "skewer", "discoveredAttack", "doubleCheck",
              "hangingPiece", "trappedPiece", "backRankMate", "smotheredMate", "deflection", "attraction",
              "capturingDefender", "clearance", "interference", "intermezzo", "sacrifice", "quietMove", "zugzwang",
              "promotion", "advancedPawn", "exposedKing", "opening", "middlegame", "endgame", "rookEndgame",
              "pawnEndgame", "queenEndgame", "knightEndgame", "bishopEndgame"]
# the daily puzzle skips the plain "winning advantage" ones: it should have a clear idea
DAILY_THEMES = {"fork", "pin", "skewer", "discoveredAttack", "doubleCheck", "deflection", "attraction", "sacrifice",
                "smotheredMate", "backRankMate", "mateIn2", "mateIn3", "quietMove", "clearance", "interference",
                "capturingDefender", "trappedPiece", "intermezzo", "zugzwang"}


def keep(heap, cap, item):
    """Keep the cap best items (highest popularity, then plays) in a min-heap."""
    if len(heap) < cap: heapq.heappush(heap, item)
    elif item > heap[0]: heapq.heapreplace(heap, item)


def pick(heap, n, seed):
    top = [x[-1] for x in sorted(heap, reverse=True)]
    random.Random(seed).shuffle(top)
    return sorted(top[:n], key=lambda p: p["i"])


def slim(p):
    return {"i": p["i"], "f": p["f"], "m": base64.b64encode(p["m"].encode()).decode(), "r": p["r"], "t": p["t"]}


def main() -> int:
    import zstandard
    src = Path(sys.argv[1])
    buckets = {b: [] for b in range(LO, HI + STEP, STEP)}
    bands = {(t, b): [] for t in THEME_LIST for b in range(LO - LO % BAND, HI + BAND, BAND)}
    daily: list = []
    rows = 0
    with open(src, "rb") as fh:
        reader = io.TextIOWrapper(zstandard.ZstdDecompressor().stream_reader(fh), encoding="utf-8")
        for row in csv.DictReader(reader):
            rows += 1
            try:
                rating, pop, plays, rd = int(row["Rating"]), int(row["Popularity"]), int(row["NbPlays"]), int(row["RatingDeviation"])
            except ValueError:
                continue
            if pop < MIN_POP or plays < MIN_PLAYS or rd > MAX_RD:
                continue
            moves = row["Moves"].split()
            if not 2 <= len(moves) <= 10:      # mate-in-one puzzles are two moves; only theme practice takes them
                continue
            themes = row["Themes"].split()
            p = {"i": row["PuzzleId"], "f": row["FEN"], "m": row["Moves"], "r": rating, "t": themes[:8]}
            item = (pop, plays, p["i"], p)
            b = min(HI, max(LO, rating // STEP * STEP))
            if len(moves) >= 4: keep(buckets[b], PER_BUCKET * 3, item)
            band = min(HI, max(LO, rating)) // BAND * BAND
            for t in themes:
                if (t, band) in bands: keep(bands[(t, band)], PER_BAND * 3, item)
            if len(moves) >= 4 and DAILY_LO <= rating <= DAILY_HI and pop >= 92 and plays >= 8000 and DAILY_THEMES.intersection(themes):
                keep(daily, DAILY_DAYS * 3, item)
    print("rows read:", rows)

    index = {}
    try: index.update(json.loads(INDEX.read_text()))
    except (OSError, ValueError): pass
    old = len(index)

    def note(p): index[p["i"]] = [p["r"], len(p["m"].split())]

    POOL.mkdir(parents=True, exist_ok=True)
    total = 0
    for b, heap in buckets.items():
        chosen = pick(heap, PER_BUCKET, f"chess-pool-{b}")
        for p in chosen: note(p)
        (POOL / f"{b}.json").write_text(json.dumps({"b": b, "p": [slim(p) for p in chosen]}, separators=(",", ":")) + "\n")
        total += len(chosen)
    print("rated pool:", total)

    THEMES.mkdir(parents=True, exist_ok=True)
    offered = []
    for t in THEME_LIST:
        chosen = []
        for (tt, band), heap in sorted(bands.items()):
            if tt == t: chosen += pick(heap, PER_BAND, f"chess-theme-{t}-{band}")
        chosen.sort(key=lambda p: (p["r"], p["i"]))
        if len(chosen) < 60:
            print("skip theme", t, len(chosen)); continue
        for p in chosen: note(p)
        (THEMES / f"{t}.json").write_text(json.dumps({"t": t, "p": [slim(p) for p in chosen]}, separators=(",", ":")) + "\n")
        offered.append([t, len(chosen)])
        print(f"theme {t}: {len(chosen)}")
    (THEMES / "index.json").write_text(json.dumps({"themes": offered}, separators=(",", ":")) + "\n")

    days = pick(daily, DAILY_DAYS, "chess-daily")
    random.Random("chess-daily-order").shuffle(days)       # not sorted by id: day n is just the n-th entry
    for p in days: note(p)
    DAILY.write_text(json.dumps({"start": "2026-12-03", "p": [slim(p) for p in days]}, separators=(",", ":")) + "\n")
    print("daily:", len(days))

    INDEX.write_text(json.dumps(dict(sorted(index.items())), separators=(",", ":")) + "\n")
    print(f"index: {len(index)} ids ({old} before), {INDEX.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
