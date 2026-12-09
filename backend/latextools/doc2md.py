"""Convert documents to Markdown using Microsoft markitdown.

Offline only: plugins are disabled and no LLM client is configured, so only
the built-in file converters run. Callers must pass a local file path, never a
URL, which keeps markitdown's network/URI converters (YouTube, http fetch)
unreachable.

Tables (2026-12-09 audit): a Word table came out under an empty header row,
and a cell holding "|" split into an extra column, so the row no longer lined
up. The first row is now the header, and "|" in a cell is escaped. CSV files
are written here for the same reason, with line breaks in a cell as <br>.
"""
import csv
import io
import re

import markdownify
from markitdown import MarkItDown

_converter = MarkItDown(enable_plugins=False)

_PIPE = re.compile(r"(?<!\\)\|")


def _escape_cell(text: str) -> str:
    return _PIPE.sub(r"\\|", text)


try:  # markitdown's HTML-to-Markdown class; the name is private, so a missing one only loses the escaping.
    from markitdown.converters._markdownify import _CustomMarkdownify

    def _td(self, el, text, parent_tags):
        return markdownify.MarkdownConverter.convert_td(self, el, _escape_cell(text), parent_tags)

    def _th(self, el, text, parent_tags):
        return markdownify.MarkdownConverter.convert_th(self, el, _escape_cell(text), parent_tags)

    _CustomMarkdownify.convert_td = _td
    _CustomMarkdownify.convert_th = _th
except ImportError:  # pragma: no cover
    pass


def _csv_markdown(path: str) -> str:
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "cp1252"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("utf-8", errors="replace")
    rows = [r for r in csv.reader(io.StringIO(text, newline="")) if r]
    if not rows:
        return ""
    width = max(len(r) for r in rows)

    def line(r):
        cells = [_escape_cell(c.replace("\r\n", "\n").replace("\r", "\n").strip()).replace("\n", "<br>") for c in r]
        cells += [""] * (width - len(cells))
        return "| " + " | ".join(cells) + " |"

    out = [line(rows[0]), "| " + " | ".join(["---"] * width) + " |"]
    out += [line(r) for r in rows[1:]]
    return "\n".join(out) + "\n"


def convert_to_markdown(path: str) -> str:
    """Convert a local file to Markdown text. Raises on failure."""
    if path.lower().endswith(".csv"):
        return _csv_markdown(path)
    result = _converter.convert(path, table_infer_header=True)
    # markitdown exposes `.markdown` in recent versions and keeps
    # `.text_content` for backward compatibility; prefer whichever exists.
    return getattr(result, "markdown", None) or result.text_content
