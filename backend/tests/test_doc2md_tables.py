"""File to Markdown tables (2026-12-09 audit): a Word table came out under an empty header row, and a cell holding "|"
split into an extra column. CSV had the same pipe problem, and a line break inside a cell split the row."""
from docx import Document

from latextools import doc2md


def _table(md):
    return [line for line in md.splitlines() if line.startswith("|")]


def test_word_table_first_row_is_the_header_and_pipes_are_escaped(tmp_path):
    d = Document()
    t = d.add_table(rows=3, cols=3)
    for i, row in enumerate([["Model", "N", "Accuracy"], ["Baseline", "120", "0.71"], ["Ours | v2", "118", "0.84"]]):
        for j, v in enumerate(row):
            t.cell(i, j).text = v
    p = tmp_path / "t.docx"
    d.save(p)
    rows = _table(doc2md.convert_to_markdown(str(p)))
    assert rows[0] == "| Model | N | Accuracy |"
    assert rows[1] == "| --- | --- | --- |"
    assert rows[3] == "| Ours \\| v2 | 118 | 0.84 |"
    assert len(rows) == 4


def test_csv_cells_keep_their_pipes_and_line_breaks_in_one_row(tmp_path):
    p = tmp_path / "t.csv"
    p.write_bytes('﻿name,note\nAnn,"a | b"\nBo,"line1\nline2"\nCy\n'.encode("utf-8"))
    assert _table(doc2md.convert_to_markdown(str(p))) == [
        "| name | note |", "| --- | --- |", "| Ann | a \\| b |", "| Bo | line1<br>line2 |", "| Cy |  |"]


def test_html_table_with_a_header_is_unchanged_but_pipes_are_escaped(tmp_path):
    p = tmp_path / "t.html"
    p.write_text("<table><thead><tr><th>A</th><th>B</th></tr></thead><tbody><tr><td>1|2</td><td>3</td></tr></tbody></table>")
    assert _table(doc2md.convert_to_markdown(str(p))) == ["| A | B |", "| --- | --- |", "| 1\\|2 | 3 |"]


def test_xlsx_blank_cells_and_headers_stay_blank_and_numbers_keep_their_digits(tmp_path):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "S"
    ws.append(["a", None, "c"])
    ws.append([1, 2, None])
    ws.append(["x|y", None, 1 / 3])
    p = tmp_path / "t.xlsx"
    wb.save(p)
    md = doc2md.convert_to_markdown(str(p))
    assert md.startswith("## S\n")
    assert _table(md) == ["| a |  | c |", "| --- | --- | --- |", "| 1 | 2 |  |", "| x\\|y |  | 0.333333333333333 |"]
    assert "NaN" not in md and "Unnamed" not in md
