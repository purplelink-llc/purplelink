"""Two-column page reading order in papercheck._extract_page_text.

Before 2026-12-02 the gutter test looked for words in a fixed band around the exact midline and gave up when more
than 5% of words touched it, and it cropped from x=0 even when the page box did not start there. On 13 real papers
(IEEE, ACM, Elsevier, Frontiers, ICML, USENIX, CVPR) it never split a single page, so both columns of every
bibliography were read interleaved line by line, and two papers came back with no references at all.

These tests use fake pdfplumber pages: `extract_text` reads rows left to right across the whole page, which is
exactly the interleaving the real default produces.
"""
from latextools import papercheck as pc


class FakePage:
    def __init__(self, words, bbox=(0, 0, 612, 792)):
        self.words = words
        self.bbox = bbox
        self.width = bbox[2] - bbox[0]
        self.height = bbox[3] - bbox[1]

    def extract_words(self, x_tolerance=3):
        return list(self.words)

    def extract_text(self, x_tolerance=3):
        rows = {}
        for w in sorted(self.words, key=lambda w: (round(w["top"]), w["x0"])):
            rows.setdefault(round(w["top"]), []).append(w["text"])
        return "\n".join(" ".join(r) for _, r in sorted(rows.items()))

    def crop(self, box):
        x0, top, x1, bottom = box
        if x0 < self.bbox[0] or top < self.bbox[1] or x1 > self.bbox[2] or bottom > self.bbox[3]:
            raise ValueError("crop outside page bbox")   # pdfplumber raises the same way
        inside = [w for w in self.words
                  if x0 <= (w["x0"] + w["x1"]) / 2 <= x1 and top <= (w["top"] + w["bottom"]) / 2 <= bottom]
        return FakePage(inside, box)


def _line(text, x0, x1, top):
    """One text line as evenly spaced words filling [x0, x1]."""
    toks = text.split()
    step = (x1 - x0) / len(toks)
    return [{"text": t, "x0": x0 + i * step, "x1": x0 + (i + 1) * step - 3, "top": top, "bottom": top + 9}
            for i, t in enumerate(toks)]


def _two_column_page(head=True, left=(50, 296), right=(316, 562), bbox=(0, 0, 612, 792)):
    words = []
    if head:
        words += _line("Running head spans both columns of the page", 50, 562, 40)
    for i in range(30):
        words += _line(f"L{i} aa bb cc dd ee ff", left[0], left[1], 70 + i * 12)
        words += _line(f"R{i} gg hh ii jj kk ll", right[0], right[1], 70 + i * 12)
    return FakePage(words, bbox)


def _order(text, tags):
    pos = {t: text.find(t + " ") for t in tags}
    assert all(p >= 0 for p in pos.values()), pos
    return sorted(tags, key=pos.get)


def test_two_columns_read_left_column_then_right_with_head_first():
    text = pc._extract_page_text(_two_column_page())
    order = _order(text, ["Running", "L0", "L29", "R0", "R29"])
    assert order == ["Running", "L0", "L29", "R0", "R29"]
    assert "Running head spans both columns of the page" in text   # not cut at the gutter


def test_default_reading_interleaves_which_is_what_the_split_fixes():
    page = _two_column_page()
    plain = page.extract_text()
    assert plain.find("R0 ") < plain.find("L1 ")


def test_page_box_not_at_origin_still_splits():
    # Elsevier PDFs carry a page box like (8.5, -8.5, 603.8, 785.2); cropping from (0, 0) raised and fell back.
    page = _two_column_page(bbox=(8.5, -8.5, 620.5, 783.5))
    text = pc._extract_page_text(page)
    assert _order(text, ["L0", "L29", "R0"]) == ["L0", "L29", "R0"]


def test_off_centre_gutter_found():
    page = _two_column_page(left=(50, 320), right=(336, 590))
    text = pc._extract_page_text(page)
    assert _order(text, ["L0", "L29", "R0"]) == ["L0", "L29", "R0"]


def test_single_column_page_unchanged():
    words = []
    for i in range(40):
        words += _line(f"S{i} one two three four five six seven eight nine ten", 72, 540, 70 + i * 12)
    page = FakePage(words)
    assert pc._extract_page_text(page) == page.extract_text()


def test_lopsided_table_columns_not_split():
    # A single-column table whose widest gap sits well off centre (LNCS Table 1): narrow labels, wide cells.
    words = []
    for i in range(30):
        words += _line(f"E{i} label", 135, 255, 70 + i * 12)
        words += _line(f"T{i} a cell of wider text runs here", 268, 481, 70 + i * 12)
    page = FakePage(words)
    assert pc._extract_page_text(page) == page.extract_text()


def test_short_cells_not_split():
    # A figure or table with short cells on both sides leaves an empty middle but its rows do not fill a column.
    # One wide row per side sets equal column widths, so only the fill test can reject it.
    words = _line("Left header row runs the width", 50, 296, 58) + _line("Right header row runs the width", 316, 562, 58)
    for i in range(30):
        words += _line(f"a{i} 0.5", 50, 110, 70 + i * 12)
        words += _line(f"b{i} 0.7", 316, 376, 70 + i * 12)
    page = FakePage(words)
    assert pc._extract_page_text(page) == page.extract_text()


def test_full_width_caption_between_column_blocks_stays_in_place():
    words = []
    for i in range(10):
        words += _line(f"L{i} aa bb cc dd ee ff", 50, 296, 70 + i * 12)
        words += _line(f"R{i} gg hh ii jj kk ll", 316, 562, 70 + i * 12)
    words += _line("Figure 1: a caption across the whole page width", 50, 562, 200)
    for i in range(10, 20):
        words += _line(f"L{i} aa bb cc dd ee ff", 50, 296, 100 + i * 12)
        words += _line(f"R{i} gg hh ii jj kk ll", 316, 562, 100 + i * 12)
    text = pc._extract_page_text(FakePage(words))
    tags = ["L0", "L9", "R0", "R9", "Figure", "L10", "L19", "R10", "R19"]
    assert _order(text, tags) == tags
