#!/usr/bin/env python3
"""Draw the two original Purplelink chess piece sets and the CSS that maps every set onto the board.

  python3 scripts/chess_pieces.py

Writes
  site/games/chess/pieces/purplelink/{w,b}{K,Q,R,B,N,P}.svg      flat, crisp silhouettes in ink and paper
  site/games/chess/pieces/purplelink-duo/{w,b}{K,Q,R,B,N,P}.svg  the same shapes with a purple collar and base
  site/games/chess/pieces.css                                     .cb-piece[data-p] background rules per set

The shapes are drawn on the usual 45 by 45 grid of chess piece art, standing on a base at y = 39.5,
so the sets line up with the third-party ones in the same folder (see pieces/NOTICE.md).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "site" / "games" / "chess" / "pieces"
CSS = ROOT / "site" / "games" / "chess" / "pieces.css"

# Every set on the site, in menu order: (folder, label). Third-party sets keep their own files.
SETS = [("purplelink", "Purplelink"), ("purplelink-duo", "Purplelink Duo"), ("cburnett", "Classic"),
        ("chessnut", "Chessnut"), ("fantasy", "Fantasy"), ("bold", "High visibility")]

BASE = '<rect class="base" x="11" y="35.5" width="23" height="4" rx="2"/>'

# body parts: "body" takes the piece colour, "band" the collar colour, "line" the contrast detail
SHAPES = {
    "P": [("body", '<circle cx="22.5" cy="14.2" r="5.7"/>'),
          ("body", '<path d="M16.4 35.5C17.6 29 19.4 25.2 20.2 22h4.6c.8 3.2 2.6 7 3.8 13.5z"/>'),
          ("band", '<rect x="16.2" y="19.6" width="12.6" height="2.9" rx="1.3"/>')],
    "R": [("body", '<path d="M15.8 19.4h13.4l1.6 13.1H14.2z"/>'),
          ("body", '<path d="M12.2 8.4h4.6v3.2h3.1V8.4h5.2v3.2h3.1V8.4h4.6v8.5H12.2z"/>'),
          ("band", '<rect x="14" y="16.9" width="17" height="2.6" rx="1"/>'),
          ("band", '<rect x="13" y="32.4" width="19" height="3.2" rx="1.2"/>')],
    "B": [("body", '<circle cx="22.5" cy="7.4" r="2.3"/>'),
          ("body", '<path d="M22.5 9.7c7 4.6 8.1 11.2 4.8 16.4h-9.6c-3.3-5.2-2.2-11.8 4.8-16.4z"/>'),
          ("body", '<path d="M18.2 28.6h8.6c.5 2.6 2 4.9 3.8 6.9H14.4c1.8-2 3.3-4.3 3.8-6.9z"/>'),
          ("band", '<rect x="15.6" y="26" width="13.8" height="2.7" rx="1.2"/>'),
          ("line", '<path d="M24.9 13.8l-3.9 5.4"/>')],
    "N": [("body", '<path d="M15 35.5h16c.6-8.6-.4-17.4-5-23-1.6-2-4-3.2-6.1-3.1l-.6-2.6-2 2.9c-2.1 1.3-4.1 3.8-5.6 7.3l-1.4 4.4c-.3 1.6 1.3 2.6 2.6 1.8l3.6-2.3c1.5-.6 3-.7 4-1.6-.6 4.6-4.1 7.7-5.5 16.2z"/>'),
          ("line", '<path d="M25.6 13.6c2.7 3.9 3.6 10 3.5 17"/>'),
          ("eye", '<circle cx="17.6" cy="14.6" r="1.15"/>')],
    "Q": [("body", '<path d="M11 13.2l4.4 13.6h14.2L34 13.2l-5.3 7.4-.3-11.1-4.2 10.4-1.7-12-1.7 12-4.2-10.4-.3 11.1z"/>'),
          ("body", '<circle cx="11" cy="13" r="2.1"/><circle cx="16.6" cy="9.4" r="2.1"/><circle cx="22.5" cy="7.6" r="2.1"/><circle cx="28.4" cy="9.4" r="2.1"/><circle cx="34" cy="13" r="2.1"/>'),
          ("body", '<path d="M16.1 29.4h12.8c.5 2.4 1.4 4.3 2.6 6.1h-18c1.2-1.8 2.1-3.7 2.6-6.1z"/>'),
          ("band", '<rect x="14.1" y="26.8" width="16.8" height="2.7" rx="1.2"/>')],
    "K": [("body", '<rect x="21.2" y="2.8" width="2.6" height="7.8" rx=".6"/><rect x="18.6" y="5.2" width="7.8" height="2.6" rx=".6"/>'),
          ("body", '<rect x="20.5" y="10.4" width="4" height="6.6" rx="1"/>'),
          ("body", '<path d="M13.6 26.1c-2.6-5.9-.6-11.8 4.4-11.6 2.5.3 4 2 4.5 3.6.5-1.6 2-3.3 4.5-3.6 5-.2 7 5.7 4.4 11.6z"/>'),
          ("body", '<path d="M16.1 28.7h12.8c.5 2.6 1.4 4.8 2.6 6.8h-18c1.2-2 2.1-4.2 2.6-6.8z"/>'),
          ("band", '<rect x="14.1" y="26" width="16.8" height="2.8" rx="1.2"/>')],
}

# (fill, stroke, band fill, detail stroke) per set and colour
PALETTE = {
    "purplelink": {"w": ("#f7f3fb", "#1d1424", "#f7f3fb", "#1d1424"), "b": ("#2b2133", "#0d0911", "#2b2133", "#eadff3")},
    "purplelink-duo": {"w": ("#fcfaff", "#24182d", "#c39be6", "#24182d"), "b": ("#3b2649", "#100a15", "#9a5fd0", "#f1e6fa")},
    # for low vision: pure white with a heavy black outline, pure black with a heavy white outline, so each side
    # reads against light and dark squares alike and the outline colour alone tells the sides apart
    "bold": {"w": ("#ffffff", "#000000", "#ffffff", "#000000"), "b": ("#000000", "#ffffff", "#000000", "#ffffff")},
}
# outline width per set (the 45 by 45 grid)
STROKE = {"purplelink": 1.4, "purplelink-duo": 1.4, "bold": 2.6}


def svg(set_name: str, color: str, piece: str) -> str:
    fill, stroke, band, detail = PALETTE[set_name][color]
    parts = []
    for kind, el in SHAPES[piece]:
        if kind == "body":
            parts.append(f'<g fill="{fill}">{el}</g>')
        elif kind == "band":
            parts.append(f'<g fill="{band}">{el}</g>')
        elif kind == "eye":
            parts.append(f'<g fill="{detail}" stroke="none">{el}</g>')
        else:
            parts.append(f'<g fill="none" stroke="{detail}" stroke-width="{1.3 if set_name != "bold" else 2.2}">{el}</g>')
    base = BASE.replace('class="base"', f'fill="{band}"')
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 45 45">'
            f'<g stroke="{stroke}" stroke-width="{STROKE[set_name]}" stroke-linejoin="round" stroke-linecap="round">'
            + base + "".join(parts) + "</g></svg>\n")


def css() -> str:
    lines = ["/* generated by scripts/chess_pieces.py: one background image per piece and set */",
             ".cb-piece { background: center / 94% no-repeat; }"]
    for folder, _ in SETS:
        sel = f'[data-set="{folder}"]'
        for c in "wb":
            for p in "KQRBNP":
                lines.append(f'{sel} .cb-piece[data-p="{c}{p}"] {{ background-image: url("/games/chess/pieces/{folder}/{c}{p}.svg"); }}')
    return "\n".join(lines) + "\n"


def main() -> int:
    for set_name in PALETTE:
        d = OUT / set_name
        d.mkdir(parents=True, exist_ok=True)
        for c in "wb":
            for p in "KQRBNP":
                (d / f"{c}{p}.svg").write_text(svg(set_name, c, p))
    CSS.write_text(css())
    print(f"wrote {len(PALETTE) * 12} pieces and {CSS.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
