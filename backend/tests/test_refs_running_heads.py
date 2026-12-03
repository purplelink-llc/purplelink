"""Running heads inside a references list that spans pages (papercheck._strip_running_heads).

Each page of a multi-page bibliography starts with the paper's running head. Glued onto the next entry, it made
the natbib split read that entry as prose and stop: an ICML paper (arXiv 1802.00420) gave 15 of its 34 references,
the Adam paper (1412.6980, "Published as a conference paper at ICLR 2015") 14 of 23.
"""
from latextools import papercheck as pc

HEAD = "Obfuscated Gradients Give a False Sense of Security: Circumventing Defenses to Adversarial Examples"

ENTRIES = [
    ("Carlini, N. and Wagner, D. Towards evaluating the robust-", "ness of neural networks. In IEEE S&P, 2017c."),
    ("Dhillon, G. S., Azizzadenesheli, K., and Anandkumar,", "A. Stochastic activation pruning. ICLR, 2018."),
    ("He, W., Wei, J., Chen, X., Carlini, N., and Song, D. Adver-", "sarial example defenses. arXiv preprint, 2017."),
    ("Ilyas, A., Jalal, A., Asteri, E., Daskalakis, C., and Di-", "makis, A. G. The robust manifold defense. 2017."),
    ("Kurakin, A., Goodfellow, I., and Bengio, S. Adversar-", "ial examples in the physical world. 2016a."),
    ("Kurakin, A., Goodfellow, I. J., and Bengio, S. Ad-", "versarial machine learning at scale. 2016b."),
]


def _blob(with_heads):
    lines = []
    for i, (a, b) in enumerate(ENTRIES):
        if with_heads and i in (3, 5):          # page breaks before the 4th and 6th entry
            lines.append(HEAD)
        lines += [a, b]
    return "\n".join(lines)


def test_running_head_key_ignores_page_numbers():
    assert pc._running_head_key("14 P. S. Patel") == pc._running_head_key("16 P. S. Patel") == "P. S. Patel"
    assert pc._running_head_key("Computers & Security 140 (2024) 103736") == "Computers & Security ()"
    assert pc._running_head_key("12") == ""        # a bare page number is not a key


def test_heads_removed_and_entries_split_cleanly():
    heads = ["", HEAD, HEAD, HEAD]              # page 1 has no head line; pages 2-4 do
    cleaned = pc._strip_running_heads(_blob(True), heads, [HEAD, HEAD])
    assert cleaned == _blob(False)
    entries = pc._split_references(cleaned)
    assert len(entries) == len(ENTRIES)
    assert entries[3].startswith("Ilyas, A.")


def test_with_heads_left_in_the_split_stops_early():
    # The failure this fixes: the head glued onto "Ilyas, ..." reads as prose and ends the list.
    assert len(pc._split_references(_blob(True)) or []) < len(ENTRIES)


def test_line_on_only_one_page_top_is_kept():
    # A first line seen on one page is not a running head (it may be the first reference on that page).
    blob = "\n".join([HEAD] + [l for a, b in ENTRIES for l in (a, b)])
    assert pc._strip_running_heads(blob, ["Some Other Paper Title Here", HEAD], [HEAD]) == blob


def test_key_shared_by_ordinary_reference_lines_is_kept():
    # Numbered lines that differ only by their numbers share one key; it opens every page but also fills the
    # pages, so it is not a running head (a cap test in test_papercheck_extract builds exactly this).
    lines = [f"[{n}] A. Author, B. Author. A Paper Title About Nothing. Journal Of Things, 2020." for n in range(1, 9)]
    key = pc._running_head_key(lines[0])
    blob = "\n".join(lines)
    assert pc._strip_running_heads(blob, [key, key, key], [key, key]) == blob


def test_no_heads_is_identity():
    blob = _blob(False)
    assert pc._strip_running_heads(blob, [], []) == blob
    assert pc._strip_running_heads("", [HEAD, HEAD], [HEAD]) == ""


def test_extract_paper_drops_heads_from_multi_page_reference_list():
    import io
    import pytest
    canvas = pytest.importorskip("reportlab.pdfgen.canvas")
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(612, 792))
    pages = [["Introduction", "Body text of the paper cites earlier work here."],
             ["References"] + [l for a, b in ENTRIES[:3] for l in (a, b)],
             [l for a, b in ENTRIES[3:] for l in (a, b)]]
    for n, lines in enumerate(pages, start=1):
        c.drawString(72, 750, f"{HEAD} {n}")
        for i, line in enumerate(lines):
            c.drawString(72, 700 - 14 * i, line)
        c.showPage()
    c.save()
    s = pc.extract_paper(buf.getvalue())
    assert len(s.references) == len(ENTRIES)
    assert not any("Obfuscated" in r.raw for r in s.references)
