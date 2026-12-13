"""Pure, dependency-free logic for the LaTeX tools backend.

Nothing in this module shells out or imports Modal/TeX. It is unit-tested
directly so the security-critical decisions (validation, command building,
log parsing) have fast, deterministic coverage.
"""
from __future__ import annotations

import hashlib
import io
import logging
import ipaddress
import re
import shutil
import zipfile
from pathlib import Path

MAX_UPLOAD_BYTES = 5 * 1024 * 1024   # 5 MB cap for single .tex files
MAX_ZIP_UPLOAD_BYTES = 10 * 1024 * 1024   # 10 MB cap for project ZIPs (compressed)
MAX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024  # 50 MB uncompressed (zip-bomb guard)
MAX_ZIP_FILES = 500

# Extensions allowed inside a project ZIP.
ALLOWED_ZIP_EXTENSIONS = frozenset({
    ".tex", ".bib", ".cls", ".sty", ".bst",
    ".png", ".jpg", ".jpeg", ".pdf", ".eps", ".svg",
    ".tikz", ".pgf", ".dat", ".csv",
    ".bbx", ".cbx", ".lbx",  # biblatex driver files
    ".clo",   # class option files
    ".def",   # definition files
    ".fd",    # font definition files
    ".cfg",   # config files
    ".ist",   # makeindex style
})


class ValidationError(Exception):
    """Raised when an uploaded file fails a safety/format check."""


NOT_UTF8_MESSAGE = (
    "This file is not saved as UTF-8 (for example Latin-1 or Windows-1252), so some characters could not be read. "
    "In your editor choose Save with Encoding, then UTF-8, and upload it again."
)


def decode_tex_upload(data: bytes) -> str:
    """Text of an uploaded .tex file. UTF-16 with a byte-order mark (what Notepad's \"Unicode\" option writes) is read as
    UTF-16; a file with NUL bytes is binary, not LaTeX, and is refused with a plain message; anything else is UTF-8
    with unreadable bytes replaced, as before. Before 2026-12-11 a UTF-16 file compiled to \"Unicode character U+FFFD\"
    and a binary file became a junk Word document in the converter."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            return data.decode("utf-16")
        except UnicodeDecodeError:
            raise ValidationError(NOT_UTF8_MESSAGE)
    if b"\x00" in data:
        raise ValidationError(
            "This file contains binary data, so it is not a plain-text .tex file. Upload the .tex source itself "
            "(a .zip if the project has several files), not a PDF, Word file or image renamed to .tex."
        )
    return data.decode("utf-8", errors="replace")


def validate_upload(filename: str, size_bytes: int) -> None:
    """Validate an uploaded LaTeX file's name and size. Raises ValidationError."""
    if size_bytes <= 0:
        raise ValidationError("File is empty.")
    if size_bytes > MAX_UPLOAD_BYTES:
        raise ValidationError(
            f"File is too large (max {MAX_UPLOAD_BYTES // (1024 * 1024)} MB)."
        )
    if any(c in filename for c in ("/", "\\", "\x00")) or filename in ("", ".", ".."):
        raise ValidationError("invalid filename")
    if not filename.lower().endswith(".tex"):
        raise ValidationError("File must be a .tex file.")


MAX_BIB_UPLOAD_BYTES = 2 * 1024 * 1024   # 2 MB cap for .bib files
MAX_DOCX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB cap for .docx files


def validate_bib_upload(filename: str, size_bytes: int) -> None:
    """Validate a .bib upload's name and size. Raises ValidationError."""
    if size_bytes <= 0:
        raise ValidationError("File is empty.")
    if size_bytes > MAX_BIB_UPLOAD_BYTES:
        raise ValidationError(
            f"File is too large (max {MAX_BIB_UPLOAD_BYTES // (1024 * 1024)} MB)."
        )
    if any(c in filename for c in ("/", "\\", "\x00")) or filename in ("", ".", ".."):
        raise ValidationError("invalid filename")
    if not filename.lower().endswith(".bib"):
        raise ValidationError("File must be a .bib file.")


def validate_docx_upload(filename: str, size_bytes: int) -> None:
    """Validate a .docx upload's name and size. Raises ValidationError."""
    if size_bytes <= 0:
        raise ValidationError("File is empty.")
    if size_bytes > MAX_DOCX_UPLOAD_BYTES:
        raise ValidationError(
            f"File is too large (max {MAX_DOCX_UPLOAD_BYTES // (1024 * 1024)} MB)."
        )
    if any(c in filename for c in ("/", "\\", "\x00")) or filename in ("", ".", ".."):
        raise ValidationError("invalid filename")
    if not filename.lower().endswith(".docx"):
        raise ValidationError("File must be a .docx file.")


MAX_MD_UPLOAD_BYTES = 2 * 1024 * 1024   # 2 MB cap for markdown files
MAX_PDF_UPLOAD_BYTES = 20 * 1024 * 1024  # 20 MB cap for PDFs to compress


_MD_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_MD_ITEM = re.compile(r"^\s*(?:[-*+]|\d{1,9}[.)])\s+\S")
# A list may interrupt a paragraph only when it is a bullet or starts at 1, as in CommonMark; "2024. We found" on a
# wrapped line stays text.
_MD_ITEM_START = re.compile(r"^ {0,3}(?:[-*+]|1[.)])\s+\S")
_MD_HEADING = re.compile(r"^ {0,3}#{1,6}\s+\S")
_MD_ENV_BEGIN = re.compile(r"^\s*\\begin\{([^{}]+)\}")


def markdown_block_breaks(md: str) -> str:
    """Insert the blank line Pandoc's Markdown needs before a heading or a list that follows a paragraph line.

    Text from ChatGPT, GitHub and most editors writes "Steps:" and "1. First" on consecutive lines, and Pandoc's
    reader then runs the list (or a heading) into the paragraph above. CommonMark and GitHub start the list there,
    so this does the same, outside fenced code and $$ display math, and keeps every other line as it was. Lines
    inside a list are left alone, so a tight list stays tight.
    """
    out: list[str] = []
    fence = ""
    in_math = False
    prev = ""           # previous line, "" when blank
    in_list = False
    lines = md.split("\n")
    # YAML front matter ("---" on the first line through "---" or "..."): metadata, never prose. A "tags:" key
    # followed by "- a" must not get a blank line inside it.
    if lines and lines[0].rstrip() == "---":
        for i in range(1, len(lines)):
            if lines[i].rstrip() in ("---", "..."):
                out.extend(lines[: i + 1])
                lines = lines[i + 1:]
                break
    env, env_depth = "", 0   # raw LaTeX environment being passed through untouched (a blank line breaks align)
    for line in lines:
        if env:
            env_depth += line.count("\\begin{" + env + "}") - line.count("\\end{" + env + "}")
            if env_depth <= 0:
                env = ""
            out.append(line)
            prev = line
            continue
        if fence:
            if line.strip().startswith(fence):
                fence = ""
            out.append(line)
            prev = line
            continue
        m = _MD_FENCE.match(line)
        if m:
            fence = m.group(1)[0] * 3
            out.append(line)
            prev, in_list = line, False
            continue
        if line.strip().count("$$") % 2 == 1:
            in_math = not in_math
            out.append(line)
            prev = line
            continue
        if in_math:
            out.append(line)
            prev = line
            continue
        if not line.strip():
            out.append(line)
            prev, in_list = "", False
            continue
        m = _MD_ENV_BEGIN.match(line)
        if m:
            name = m.group(1)
            depth = line.count("\\begin{" + name + "}") - line.count("\\end{" + name + "}")
            if depth > 0:
                env, env_depth = name, depth
            out.append(line)
            prev = line
            continue
        is_item = bool(_MD_ITEM.match(line))
        starts_block = bool(_MD_HEADING.match(line)) or (bool(_MD_ITEM_START.match(line)) and not in_list)
        if starts_block and prev.strip() and not _MD_HEADING.match(prev):
            out.append("")
        out.append(line)
        if is_item:
            in_list = True
        elif _MD_HEADING.match(line):
            in_list = False
        prev = line
    return "\n".join(out)


def validate_md_upload(filename: str, size_bytes: int) -> None:
    """Validate a markdown upload's name and size. Raises ValidationError."""
    if size_bytes <= 0:
        raise ValidationError("File is empty.")
    if size_bytes > MAX_MD_UPLOAD_BYTES:
        raise ValidationError(
            f"File is too large (max {MAX_MD_UPLOAD_BYTES // (1024 * 1024)} MB)."
        )
    if any(c in filename for c in ("/", "\\", "\x00")) or filename in ("", ".", ".."):
        raise ValidationError("invalid filename")
    if not filename.lower().endswith((".md", ".markdown", ".txt")):
        raise ValidationError("File must be a .md, .markdown, or .txt file.")


def validate_pdf_upload(filename: str, size_bytes: int) -> None:
    """Validate a .pdf upload's name and size. Raises ValidationError."""
    if size_bytes <= 0:
        raise ValidationError("File is empty.")
    if size_bytes > MAX_PDF_UPLOAD_BYTES:
        raise ValidationError(
            f"File is too large (max {MAX_PDF_UPLOAD_BYTES // (1024 * 1024)} MB)."
        )
    if any(c in filename for c in ("/", "\\", "\x00")) or filename in ("", ".", ".."):
        raise ValidationError("invalid filename")
    if not filename.lower().endswith(".pdf"):
        raise ValidationError("File must be a .pdf file.")


MAX_DOC2MD_UPLOAD_BYTES = 20 * 1024 * 1024  # 20 MB cap for files converted to Markdown
MAX_PAPER_UPLOAD_BYTES = 20 * 1024 * 1024   # 20 MB cap for paper-review submissions


def validate_paper_upload(filename: str, size_bytes: int) -> None:
    """Validate a Paper Review upload's name and size. Raises ValidationError.

    Paper Review accepts only PDF manuscripts; the magic-byte check happens
    in the endpoint to keep this helper pure.
    """
    if size_bytes <= 0:
        raise ValidationError("File is empty.")
    if size_bytes > MAX_PAPER_UPLOAD_BYTES:
        raise ValidationError(
            f"File is too large (max {MAX_PAPER_UPLOAD_BYTES // (1024 * 1024)} MB)."
        )
    if any(c in filename for c in ("/", "\\", "\x00")) or filename in ("", ".", ".."):
        raise ValidationError("invalid filename")
    if not filename.lower().endswith(".pdf"):
        raise ValidationError("File must be a .pdf manuscript.")


def validate_manuscript_upload(filename: str, size_bytes: int) -> str:
    """Validate a Paper Review upload that may be a PDF or a Word file.

    Returns "pdf" or "docx" from the extension. The magic-byte check is done in
    the endpoint, as for validate_paper_upload. Raises ValidationError.
    """
    if size_bytes <= 0:
        raise ValidationError("File is empty.")
    if size_bytes > MAX_PAPER_UPLOAD_BYTES:
        raise ValidationError(
            f"File is too large (max {MAX_PAPER_UPLOAD_BYTES // (1024 * 1024)} MB)."
        )
    if any(c in filename for c in ("/", "\\", "\x00")) or filename in ("", ".", ".."):
        raise ValidationError("invalid filename")
    lower = filename.lower()
    if lower.endswith(".pdf"):
        return "pdf"
    if lower.endswith(".docx"):
        return "docx"
    raise ValidationError("File must be a .pdf or .docx manuscript.")


RESUME_ALLOWED_EXTENSIONS = (".pdf", ".docx")


def validate_resume_upload(filename: str, size_bytes: int) -> None:
    """Validate a Resume Review upload. Raises ValidationError.

    Restricted to PDF and DOCX (unlike doc2md's broader format list) —
    those are the two formats resumes actually get submitted in; accepting
    PPTX/XLSX/HTML/CSV/EPUB here would just be surface area with no real
    use case for this product.
    """
    if size_bytes <= 0:
        raise ValidationError("File is empty.")
    if size_bytes > MAX_PAPER_UPLOAD_BYTES:
        raise ValidationError(
            f"File is too large (max {MAX_PAPER_UPLOAD_BYTES // (1024 * 1024)} MB)."
        )
    if any(c in filename for c in ("/", "\\", "\x00")) or filename in ("", ".", ".."):
        raise ValidationError("invalid filename")
    if not filename.lower().endswith(RESUME_ALLOWED_EXTENSIONS):
        raise ValidationError("File must be a .pdf or .docx resume.")


PROSE_ALLOWED_EXTENSIONS = (".docx", ".tex", ".txt", ".md")


def validate_prose_upload(filename: str, data: bytes) -> int:
    """Validate a Wording Review upload and return its prose word count (the number the price tier is checked
    against). Raises ValidationError with a message the buyer can act on."""
    if not data:
        raise ValidationError("File is empty.")
    if len(data) > MAX_PAPER_UPLOAD_BYTES:
        raise ValidationError(f"File is too large (max {MAX_PAPER_UPLOAD_BYTES // (1024 * 1024)} MB).")
    if any(c in filename for c in ("/", "\\", "\x00")) or filename in ("", ".", ".."):
        raise ValidationError("invalid filename")
    low = filename.lower()
    if low.endswith(".pdf"):
        raise ValidationError("Send the Word, LaTeX or text file, not a PDF: the edits go into the file you write in.")
    if low.endswith(".doc"):
        raise ValidationError("Save the file as .docx (File > Save As in Word) and send that.")
    if not low.endswith(PROSE_ALLOWED_EXTENSIONS):
        raise ValidationError("File must be .docx, .tex, .txt or .md.")
    from latextools import prose_tells

    if low.endswith(".docx"):
        if not data.startswith(b"PK"):
            raise ValidationError("That file is not a Word .docx file.")
        from latextools import prose_docx

        try:
            if prose_docx.pending_revisions(data):
                raise ValidationError("This file already has tracked changes. Accept or reject them in Word "
                                      "(Review > Accept All, or Reject All), save, and send it again.")
            text = "\n\n".join(p["text"] for p in prose_docx.paragraphs(data))
        except ValidationError:
            raise
        except Exception as e:
            raise ValidationError("Word could not read this file. Open it in Word, save it again as .docx, "
                                  "and send that.") from e
    else:
        if b"\x00" in data[:4096] and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
            raise ValidationError("That file is not text.")
        text = prose_tells.decode_text(data)
        if text is None:
            raise ValidationError("Save the file as UTF-8 text and send it again.")
    words = prose_tells.count_words(prose_tells.blank(text))
    if words >= 150:
        from latextools import prose_review

        paras = prose_review.split_plain(text)
        if not prose_review.eligible(paras, is_tex=low.endswith(".tex")):
            raise ValidationError("No paragraph in this file is long enough to edit (each needs a full sentence or "
                                  "two). If every sentence sits on its own line, join them into paragraphs and "
                                  "send it again.")
    return words


DOC2MD_ALLOWED_EXTENSIONS = (
    ".pdf", ".docx", ".pptx", ".xlsx", ".html", ".htm", ".csv", ".epub",
)


def validate_doc2md_upload(filename: str, size_bytes: int) -> None:
    """Validate a file-to-markdown upload's name and size. Raises ValidationError."""
    if size_bytes <= 0:
        raise ValidationError("File is empty.")
    if size_bytes > MAX_DOC2MD_UPLOAD_BYTES:
        raise ValidationError(
            f"File is too large (max {MAX_DOC2MD_UPLOAD_BYTES // (1024 * 1024)} MB)."
        )
    if any(c in filename for c in ("/", "\\", "\x00")) or filename in ("", ".", ".."):
        raise ValidationError("invalid filename")
    if not filename.lower().endswith(DOC2MD_ALLOWED_EXTENSIONS):
        raise ValidationError(
            "Unsupported file type. Allowed: PDF, DOCX, PPTX, XLSX, HTML, CSV, EPUB."
        )


# Word-stats accepts everything doc2md does PLUS plain-text-shaped formats
# (the stat engine just needs text). .tex/.md/.txt are read directly; .rtf
# and .odt go through markitdown.
WORDSTATS_ALLOWED_EXTENSIONS = DOC2MD_ALLOWED_EXTENSIONS + (
    ".txt", ".md", ".markdown", ".tex", ".rtf", ".odt",
)
WORDSTATS_PLAINTEXT_EXTENSIONS = (".txt", ".md", ".markdown", ".tex")


def validate_wordstats_upload(filename: str, size_bytes: int) -> None:
    """Validate a Word Counter (Document Insights) upload. Raises ValidationError."""
    if size_bytes <= 0:
        raise ValidationError("File is empty.")
    if size_bytes > MAX_DOC2MD_UPLOAD_BYTES:
        raise ValidationError(
            f"File is too large (max {MAX_DOC2MD_UPLOAD_BYTES // (1024 * 1024)} MB)."
        )
    if any(c in filename for c in ("/", "\\", "\x00")) or filename in ("", ".", ".."):
        raise ValidationError("invalid filename")
    if not filename.lower().endswith(WORDSTATS_ALLOWED_EXTENSIONS):
        raise ValidationError(
            "Unsupported file type. Allowed: PDF, DOCX, ODT, RTF, EPUB, HTML, "
            "CSV, LaTeX (.tex), Markdown, and plain text."
        )


def doc2md_signature_ok(filename: str, data: bytes) -> bool:
    """Lightweight magic-byte check for binary doc2md formats.

    PDF starts with %PDF-; the ZIP-based Office/EPUB formats start with the
    local-file-header signature PK\\x03\\x04. Text formats (.html/.htm/.csv)
    have no reliable signature and pass.
    """
    name = filename.lower()
    if name.endswith(".pdf"):
        return data[:5] == b"%PDF-"
    if name.endswith((".docx", ".pptx", ".xlsx", ".epub")):
        return data[:4] == b"PK\x03\x04"
    return True


def validate_zip_upload(filename: str, size_bytes: int) -> None:
    """Validate a project ZIP upload's name and compressed size. Raises ValidationError."""
    if size_bytes <= 0:
        raise ValidationError("File is empty.")
    if size_bytes > MAX_ZIP_UPLOAD_BYTES:
        raise ValidationError(
            f"File is too large (max {MAX_ZIP_UPLOAD_BYTES // (1024 * 1024)} MB)."
        )
    if any(c in filename for c in ("/", "\\", "\x00")) or filename in ("", ".", ".."):
        raise ValidationError("invalid filename")
    if not filename.lower().endswith(".zip"):
        raise ValidationError("File must be a .zip file.")


def extract_project_zip(zip_bytes: bytes, workdir: Path) -> None:
    """Safely extract a LaTeX project ZIP to *workdir*.

    Security invariants enforced:
    - No path traversal (rejects '..' components and paths outside workdir)
    - No symlinks (Unix external_attr mode check)
    - Extension whitelist (TeX-ecosystem types only; other files are skipped, never written)
    - File-count cap (MAX_ZIP_FILES)
    - Uncompressed-size cap (MAX_UNCOMPRESSED_BYTES, zip-bomb guard)

    Raises ValidationError on any violation, or if the archive contains no
    top-level main.tex.
    """
    try:
        zf_handle = zipfile.ZipFile(io.BytesIO(zip_bytes))
    except zipfile.BadZipFile:
        raise ValidationError("File is not a valid ZIP archive.")

    workdir_real = workdir.resolve()
    total_uncompressed = 0
    file_count = 0
    skipped: set[str] = set()

    with zf_handle as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue

            # Reject symlinks (Unix mode 0120000 in the high 16 bits of external_attr).
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValidationError(
                    f"ZIP contains a symbolic link: {info.filename!r}"
                )

            file_count += 1
            if file_count > MAX_ZIP_FILES:
                raise ValidationError(
                    f"ZIP contains too many files (max {MAX_ZIP_FILES})."
                )

            # Build a safe destination path (ZIP paths use forward slashes).
            raw = info.filename.replace("\\", "/")
            parts = [p for p in raw.split("/") if p and p != "."]
            if ".." in parts:
                raise ValidationError(
                    f"ZIP contains path traversal in: {info.filename!r}"
                )
            if not parts:
                continue

            dest = workdir_real.joinpath(*parts)
            try:
                dest.relative_to(workdir_real)
            except ValueError:
                raise ValidationError(
                    f"ZIP path escapes workdir: {info.filename!r}"
                )

            # Skip, never write, any other file type. Project folders routinely carry stray files (desktop.ini,
            # .DS_Store, __MACOSX/ copies, editor settings); rejecting the whole ZIP over one of them failed real
            # latex-diff runs (2026-10-23, a ".ini"). A skipped file is never extracted, so this is as safe as the old
            # rejection: only allowlisted types ever reach disk or the TeX run.
            suffix = Path(info.filename).suffix.lower()
            if suffix not in ALLOWED_ZIP_EXTENSIONS or parts[0] == "__MACOSX":
                skipped.add(suffix or "(none)")
                continue

            total_uncompressed += info.file_size
            if total_uncompressed > MAX_UNCOMPRESSED_BYTES:
                raise ValidationError(
                    f"ZIP uncompressed content exceeds "
                    f"{MAX_UNCOMPRESSED_BYTES // (1024 * 1024)} MB."
                )

            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(zf.read(info.filename))

    if skipped:
        logging.getLogger(__name__).warning("project zip: skipped file types %s", ", ".join(sorted(skipped))[:120])
    _settle_main_tex(workdir)


# Preferred names when a ZIP holds more than one complete document at its root.
_MAIN_NAMES = ("main", "paper", "manuscript", "article", "thesis", "dissertation", "report")


def _is_document(path: Path) -> bool:
    try:
        head = path.read_text(encoding="utf-8", errors="replace")[:200_000]
    except OSError:
        return False
    return "\\documentclass" in head and "\\begin{document}" in head


def _settle_main_tex(workdir: Path) -> None:
    """Make sure *workdir* has a top-level main.tex, the entry point every tool uses.

    Real uploads often lack one (2026-10-23: three of six realistic ZIP shapes failed): a folder zipped in Finder
    puts everything under proj/, and Overleaf exports and journal templates name the file paper.tex or
    sample-sigconf.tex. In order: keep a top-level main.tex; else step into a single top-level folder; else use the
    one root .tex that is a complete document (copied to main.tex, so its relative includes still resolve);
    with several, prefer a conventional name. Raises ValidationError when no document can be chosen.
    """
    if (workdir / "main.tex").exists():
        return
    entries = [p for p in workdir.iterdir() if not p.name.startswith(".")]
    if len(entries) == 1 and entries[0].is_dir() and not entries[0].is_symlink():
        inner = entries[0]
        for child in list(inner.iterdir()):
            target = workdir / child.name
            if target.exists():
                break
            shutil.move(str(child), str(target))
        else:
            inner.rmdir()
        if (workdir / "main.tex").exists():
            return
    docs = sorted(p for p in workdir.glob("*.tex") if p.is_file() and _is_document(p))
    if not docs:
        raise ValidationError(
            "ZIP must contain a main .tex file (one with \\documentclass and \\begin{document}) at its top level."
        )
    if len(docs) > 1:
        ranked = [d for name in _MAIN_NAMES for d in docs if d.stem.lower() == name]
        if not ranked:
            raise ValidationError(
                "ZIP has more than one main .tex file at its top level. Rename the one to use main.tex."
            )
        docs = ranked[:1]
    shutil.copyfile(docs[0], workdir / "main.tex")


# Engine name -> latexmk engine flag. LuaLaTeX deliberately excluded (spec §RCE).
_ENGINE_FLAGS = {
    "pdflatex": "-pdf",
    "xelatex": "-xelatex",
}


def build_latexmk_command(engine: str, jobname: str) -> list[str]:
    """Build the latexmk argv for a hardened single-file compile.

    -no-shell-escape disables \\write18. File-read/write confinement is set
    via texmf.cnf (openin_any/openout_any=p) baked into the image.
    """
    flag = _ENGINE_FLAGS.get(engine)
    if flag is None:
        raise ValidationError(f"unsupported engine: {engine}")
    return [
        "latexmk",
        flag,
        "-interaction=nonstopmode",
        "-halt-on-error",
        "-no-shell-escape",
        "-file-line-error",
        f"{jobname}.tex",
    ]


MAX_REPORTED_ERRORS = 20

# With -file-line-error, errors look like:  main.tex:12: Undefined control sequence.
_FILE_LINE_ERROR = re.compile(r"^(?P<file>[^:\n]+\.tex):(?P<line>\d+):\s*(?P<msg>.+)$")


_MISSING_FILE = re.compile(r"File [`']([^'`\s]+)' not found")
_NOISE = re.compile(r"^(Emergency stop\.?|==> Fatal error occurred.*|Fatal error occurred.*)$")
_PROJECT_FILE = re.compile(r"(/|\.(png|jpe?g|pdf|eps|svg|tex|bib|csv|dat|tikz|pgf)$)", re.IGNORECASE)


def _missing_file_message(name: str) -> str:
    """A plain explanation for a file TeX could not find (2026-10-23: these showed only as "Emergency stop")."""
    if _PROJECT_FILE.search(name):
        return (f"File not found: {name}. Upload the whole project as a .zip, with main.tex and this file in "
                "the same folders as in your project.")
    return (f"File not found: {name}. This class or package is not installed in the free compiler; if it "
            "came with your template, include it in a .zip with main.tex.")


_PACKAGE_LINE_ERROR = re.compile(r"^(?P<file>[^:\n]+\.(?:sty|cls|def|cfg|clo|ltx)):(?P<line>\d+):\s*(?P<msg>.+)$")
_BANG = re.compile(r"^! (?P<msg>.+)$")
_SOURCE_LINE = re.compile(r"^l\.(?P<line>\d+)\b")
# TeX breaks log lines at max_print_line (79 characters in TeX Live), so a long error message is cut mid-word
# ("...with the -shell-escap" / "e flag."). A line of exactly that length continues on the next line.
_MAX_PRINT_LINE = 79


def _unwrap(lines: list[str], i: int, msg: str) -> str:
    """The message of the error on lines[i], with the continuation lines TeX wrapped off it joined back on."""
    text = msg.rstrip()
    j = i
    while len(lines[j]) >= _MAX_PRINT_LINE and j + 1 < len(lines) and lines[j + 1].strip():
        j += 1
        text += lines[j].rstrip()   # TeX keeps a word's own leading space on the continuation line
    return text.strip()


def _bang_errors(lines: list[str]) -> list[dict]:
    r"""Errors TeX printed only in "! message" form, with no file:line prefix.

    Some errors never get the file:line form even with -file-line-error: a runaway argument at the end of the file
    ("! File ended while scanning use of \textbf.") is one. Without this the tools received an empty error list and
    showed "Something went wrong. Please try again.", which no retry can fix (reproduced 2026-12-09).
    """
    found: list[dict] = []
    for i, raw in enumerate(lines):
        m = _BANG.match(raw)
        if not m or _NOISE.match(m.group("msg").strip()) or m.group("msg").startswith(" ==>"):
            continue
        line = 0
        for nxt in lines[i + 1:i + 9]:
            s = _SOURCE_LINE.match(nxt)
            if s:
                line = int(s.group("line"))
                break
        found.append({"file": "main.tex", "line": line, "message": _unwrap(lines, i, m.group("msg"))})
        if len(found) >= MAX_REPORTED_ERRORS:
            break
    return found


MISSING_END_MESSAGE = (
    "The file ends before \\end{document}. Check that the last line is \\end{document} and that every \\begin has its \\end."
)
NO_ERROR_LINE_MESSAGE = (
    "LaTeX stopped without printing an error line. Check that the file ends with \\end{document} and that every "
    "\\begin has its \\end, then try again."
)


def parse_latex_log(log_text: str) -> list[dict]:
    """Extract structured errors from a latexmk/pdflatex log.

    Returns a list of {"file", "line", "message"} dicts, capped at
    MAX_REPORTED_ERRORS. Returns [] when no errors are found. A file TeX could not find is reported first in
    plain words; a missing class or package otherwise surfaces only as "Emergency stop", because that message
    is not written in file:line form.
    """
    errors: list[dict] = []
    lines = log_text.splitlines()
    for i, raw in enumerate(lines):
        m = _FILE_LINE_ERROR.match(raw.strip())
        if m:
            errors.append(
                {
                    "file": m.group("file"),
                    "line": int(m.group("line")),
                    "message": _unwrap(lines, i, m.group("msg")),
                }
            )
        else:
            # An error raised inside a package or class file (fontspec on pdfLaTeX, 2026-12-09) is reported against
            # that file, not main.tex. Its line number is in the package, so report line 0 (no line of the document).
            p = _PACKAGE_LINE_ERROR.match(raw.strip())
            if not p:
                continue
            msg = _unwrap(lines, i, p.group("msg"))
            if _NOISE.match(msg):
                continue
            errors.append({"file": p.group("file").rsplit("/", 1)[-1], "line": 0, "message": msg})
        if len(errors) >= MAX_REPORTED_ERRORS:
            break
    if not errors:
        errors = _bang_errors(lines)
    if not errors and re.search(r"^! Emergency stop\.\s*\n<\*> main\.tex", log_text, re.MULTILINE):
        # TeX prints only "Emergency stop" and the <*> main.tex input marker, which is dropped as noise below, so the visitor saw no message
        # at all (2026-12-11, a file with no \\end{document}).
        errors = [{"file": "main.tex", "line": 0, "message": MISSING_END_MESSAGE}]
    missing = list(dict.fromkeys(_MISSING_FILE.findall(log_text)))[:5]
    if missing:
        anchor = next((e for e in errors if any(n in e["message"] for n in missing)), errors[0] if errors else None)
        first = [{"file": anchor["file"] if anchor else "main.tex", "line": anchor["line"] if anchor else 1,
                  "message": _missing_file_message(n)} for n in missing]
        rest = [e for e in errors if not _NOISE.match(e["message"]) and not any(n in e["message"] for n in missing)]
        errors = (first + rest)[:MAX_REPORTED_ERRORS]
    # "Emergency stop" and "==> Fatal error occurred" only restate that the run stopped. Drop them whenever a real
    # error remains (2026-10-23); keep them when they are all the log has, so the visitor still sees something.
    real = [e for e in errors if not _NOISE.match(e["message"])]
    out = real or errors
    for e in out:
        # U+FFFD is what an unreadable byte became when the upload was decoded: the file is not UTF-8. Saying "Unicode
        # character not supported" would send the visitor to XeLaTeX for a problem a re-save fixes.
        if re.search(r"Unicode character \ufffd|U\+FFFD", e["message"]):
            e["message"] = NOT_UTF8_MESSAGE
    return out


def log_has_tex_error(log_text: str) -> bool:
    """True when the TeX log records an error ("! ..." or file:line: form), not just warnings."""
    return any(line.startswith("! ") for line in log_text.splitlines()) or bool(parse_latex_log(log_text))


_PICTUREENV = r"PICTUREENV=(?:picture|DIFnomarkup|tabular)[\w\d*@]*"

_DIFF_LEGEND = (
    r"\fbox{\parbox{0.9\linewidth}{\textbf{How to read this revision diff:} "
    r"\textcolor{blue}{\uwave{blue underlined text}} was added; "
    r"\textcolor{red}{\sout{red struck-through text}} was deleted. "
    r"Changes inside tables are shown in final form only.}}"
)


def build_latexdiff_command(old_name: str, new_name: str, markup: str = "UNDERLINE") -> list[str]:
    """Build the latexdiff argv with table-safe defaults (spec §latex-diff).

    *markup* is latexdiff's --type. UNDERLINE (wavy underline and strike-through, from the ulem package) is the
    default; CFONT (blue and red text, no ulem) is the fallback when ulem itself stops the compile."""
    if markup not in ("UNDERLINE", "CFONT"):
        raise ValueError("unsupported latexdiff markup: " + markup)
    return [
        "latexdiff",
        f"--type={markup}",
        f"--config={_PICTUREENV}",
        "--",
        old_name,
        new_name,
    ]


# What a compile stops on when the ulem package, which latexdiff's UNDERLINE markup draws with, cannot take the
# document: "Forbidden control sequence found while scanning use of \UL@word" (seen twice on the live tool, 2026-12-10)
# or an option clash with the document's own \usepackage{ulem}. \UL@ names appear only in ulem's own error context.
_ULEM_FAILURE = re.compile(r"\\UL@\w+|Option clash for package ulem")
CFONT_NOTE = (
    "The underline markup could not be built for this document (it conflicts with the ulem package), so changes are "
    "marked with colour instead: added text is blue, deleted text is small and red."
)


def ulem_failure(log_text: str) -> bool:
    """True when a compile log shows ulem, not the document's own content, stopped the run."""
    return bool(_ULEM_FAILURE.search(log_text or ""))


_IMAGE_EXT = re.compile(r"\.(pdf|png|jpe?g|eps)$", re.IGNORECASE)
_BEGIN_DOCUMENT = re.compile(r"^(?P<pre>[^%\n]*?)\\begin\{document\}", re.MULTILINE)
_FIGURE_BOX = (
    r"{\fbox{\parbox{0.6\linewidth}"
    r"{\centering\small Figure not uploaded: \texttt{\detokenize{#4}}. Upload the project as a .zip to include it.}}}"
)
# latexdiff saves the original command as \DIFOincludegraphics in the preamble (\LetLtxMacro) and draws every added or
# deleted figure through that copy, so the copy gets the same box (checked on the live TeX Live, 2026-11-19).
_FIGURE_PLACEHOLDER = (
    r"\AtBeginDocument{\DeclareDocumentCommand{\includegraphics}{s d<> O{} m}" + _FIGURE_BOX
    + r"\DeclareDocumentCommand{\DIFOincludegraphics}{s d<> O{} m}" + _FIGURE_BOX + "}"
)


def missing_files(log_text: str) -> list[str]:
    """Names of the files TeX reported as not found, in log order, without repeats."""
    return list(dict.fromkeys(_MISSING_FILE.findall(log_text)))


def only_missing_images(log_text: str) -> bool:
    r"""True when TeX stopped on missing files and every one of them is a figure.

    A figure is a name with an image extension, or no extension at all (graphicx reports \includegraphics{fig1}
    as `fig1'; a missing \input or package always carries .tex, .sty or .cls).
    """
    names = missing_files(log_text)
    return bool(names) and all(_IMAGE_EXT.search(n) or "." not in n.rsplit("/", 1)[-1] for n in names)


def inject_figure_placeholders(tex: str) -> str | None:
    r"""Make every \includegraphics print a labelled box instead of reading a file.

    Used when a single .tex is uploaded without its figures (2026-11-19: such a file failed the whole run on the
    first figure). Returns None when there is no uncommented \begin{document} to insert before.
    """
    m = _BEGIN_DOCUMENT.search(tex)
    if not m:
        return None
    at = m.start() + len(m.group("pre"))
    return tex[:at] + _FIGURE_PLACEHOLDER + "\n" + tex[at:]


# Fonts that templates written on Windows or macOS name with fontspec, which the compile server (Linux, TeX Live)
# does not have, mapped to an installed font with the same metrics where one exists, so line and page breaks stay
# close. Each target was confirmed with a live XeLaTeX compile on 2026-12-09.
SYSTEM_FONT_SUBSTITUTES = {
    "times new roman": "TeX Gyre Termes",
    "times": "TeX Gyre Termes",
    "arial": "Arimo",
    "helvetica": "TeX Gyre Heros",
    "helvetica neue": "TeX Gyre Heros",
    "courier new": "TeX Gyre Cursor",
    "courier": "TeX Gyre Cursor",
    "calibri": "Carlito",
    "cambria": "Caladea",
}
_FONT_NOT_FOUND = re.compile(r'The font "([^"]{1,80})" cannot\s*be\s*found', re.IGNORECASE)


def missing_system_fonts(log_text: str) -> list[str]:
    """Font names fontspec reported as not found, as written in the document, without repeats. The log is read
    with its line breaks removed, because TeX wraps log lines at 79 characters, also inside a font name."""
    return list(dict.fromkeys(_FONT_NOT_FOUND.findall(log_text.replace("\n", ""))))


def substitute_system_fonts(tex: str, missing: list[str]) -> str | None:
    r"""Replace each missing font that has a known substitute, where the document gives it as a whole braced
    argument ({Times New Roman}, as in \setmainfont{Times New Roman}). Returns None when any missing font has no
    substitute (the run would fail on it anyway) or nothing changed."""
    if not missing or any(name.strip().lower() not in SYSTEM_FONT_SUBSTITUTES for name in missing):
        return None
    out = tex
    for name in missing:
        target = SYSTEM_FONT_SUBSTITUTES[name.strip().lower()]
        out = re.sub(r"\{\s*" + re.escape(name) + r"\s*\}", lambda _m: "{" + target + "}", out)
    return None if out == tex else out


def font_substitution_note(name: str) -> str:
    """The note shown with a PDF compiled with a substitute for *name* (see SYSTEM_FONT_SUBSTITUTES)."""
    target = SYSTEM_FONT_SUBSTITUTES[name.strip().lower()]
    return (f"{name} is not installed on our server, so this PDF uses {target}, which has the same letter widths. "
            f"Compiled on your own computer, the document will use {name}.")


def figure_placeholder_note(names: list[str]) -> str:
    """The note shown with a PDF whose missing figures were drawn as labelled boxes."""
    shown = ", ".join(names[:5]) + (f" and {len(names) - 5} more" if len(names) > 5 else "")
    what = "1 figure was" if len(names) == 1 else f"{len(names)} figures were"
    return (f"{what} not in the upload, so each is drawn as a labelled box: {shown}. To include them, upload a .zip "
            f"with main.tex and the figures.")


def compile_notes_header(notes: list[str], limit: int = 2000) -> str:
    """Notes as a JSON list for an HTTP header: ASCII only (json escapes the rest, file names included), notes
    dropped from the end until it fits in *limit* bytes."""
    import json
    keep = list(notes)
    while keep:
        value = json.dumps(keep, ensure_ascii=True)
        if len(value) <= limit:
            return value
        keep.pop()
    return "[]"


def inject_diff_legend(diff_tex: str) -> str:
    r"""Insert a 'how to read this diff' box immediately after \maketitle.

    No-op if the document has no \maketitle.
    """
    marker = r"\maketitle"
    idx = diff_tex.find(marker)
    if idx == -1:
        return diff_tex
    insert_at = idx + len(marker)
    return diff_tex[:insert_at] + "\n" + _DIFF_LEGEND + "\n" + diff_tex[insert_at:]


DAILY_LIMIT = 25  # requests per IP per endpoint bucket per UTC day


def _is_public_ip(ip: str) -> bool:
    """True only for well-formed, globally routable addresses."""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return not (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_reserved
        or addr.is_unspecified
        or addr.is_multicast
    )


def client_ip_from_forwarded(xff: str, peer: str | None) -> str:
    """Resolve the rate-limiting identity from an X-Forwarded-For chain.

    X-Forwarded-For is fully caller-controllable *except* the single entry the
    trusted ingress appends after the request arrives. We therefore only ever
    trust the *last* entry in the chain -- the one position a caller cannot
    write to, because the proxy appends after any client-supplied value and
    does not let the client add anything after that. We do NOT keep scanning
    further left looking for "the first public-looking address": doing so
    would let a caller smuggle a fabricated public IP one hop earlier and have
    it accepted whenever the true last hop happens to be private, malformed,
    or missing (e.g. a proxy quirk, an added CDN hop, or a bare peer socket).
    If that last entry isn't a well-formed public address, the chain is not
    trustworthy and we fall back to the direct socket peer instead.

    NOTE: this assumes the ingress appends exactly one trusted hop to the
    right of XFF and never forwards a client-supplied XFF verbatim. Verify
    against the deployment's proxy before relying on it as a hard security
    boundary; today it is a soft cost-control, not an auth gate.
    """
    if xff:
        parts = [p.strip() for p in xff.split(",") if p.strip()]
        if parts and _is_public_ip(parts[-1]):
            return parts[-1]
    if peer and _is_public_ip(peer):
        return peer
    return peer or "0.0.0.0"


def rate_limit_key(ip: str, day: str, bucket: str = "") -> str:
    """Build a daily, hashed, per-bucket rate-limit key. Raw IP is never persisted.

    *bucket* lets each endpoint family carry an independent daily quota so heavy
    use of one tool does not exhaust a user's allowance for the others.
    """
    digest = hashlib.sha256(ip.encode("utf-8")).hexdigest()[:16]
    prefix = f"rl:{bucket}:" if bucket else "rl:"
    return f"{prefix}{day}:{digest}"


def check_and_increment(store, key: str, limit: int | None = None) -> tuple[bool, int]:
    """Increment the counter for *key* in a dict-like *store*.

    Returns (allowed, remaining). When the prior count is already at the
    limit (DAILY_LIMIT unless *limit* is given), returns (False, 0) and does
    not increment further.
    *store* is any object supporting .get(key, default) and item assignment
    (a plain dict in tests, a modal.Dict in production).
    """
    cap = DAILY_LIMIT if limit is None else limit
    current = store.get(key, 0)
    if current >= cap:
        return False, 0
    store[key] = current + 1
    return True, cap - (current + 1)


def check_limits_and_increment(store, limits: list[tuple[str, int]]) -> int | None:
    """Enforce several counters at once (e.g. hourly + daily + global).

    *limits* is a list of (key, cap). Every counter is checked first, and
    only if all are under their cap is each one incremented, so a request
    blocked by one window does not burn quota in the others. Returns None
    when allowed, else the index of the first exhausted limit.
    """
    counts = [store.get(key, 0) for key, _ in limits]
    for i, (count, (_, cap)) in enumerate(zip(counts, limits)):
        if count >= cap:
            return i
    for count, (key, _) in zip(counts, limits):
        store[key] = count + 1
    return None


def word_to_latex_payload(workdir, tex_path):
    """The Word to LaTeX download: (bytes, media type, file name).

    A document with no images is the .tex as text/plain. With images, pandoc's --extract-media has written them under
    workdir/media and the .tex names them (./media/rId10.png), so the answer is a .zip holding converted.tex and that
    media folder; a .tex alone would not compile. Only regular files inside workdir/media are packed (no symlinks).
    """
    import io
    import zipfile
    from pathlib import Path

    workdir = Path(workdir)
    tex = Path(tex_path).read_text(encoding="utf-8", errors="replace")
    media_root = workdir / "media"
    files = []
    if media_root.is_dir() and not media_root.is_symlink():
        root = media_root.resolve()
        for f in sorted(media_root.rglob("*")):
            if f.is_symlink() or not f.is_file():
                continue
            if root not in f.resolve().parents:
                continue
            files.append(f)
    if not files:
        return tex.encode("utf-8"), "text/plain; charset=utf-8", "converted.tex"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("converted.tex", tex)
        for f in files:
            z.write(f, f.relative_to(workdir).as_posix())
    return buf.getvalue(), "application/zip", "converted.zip"

# ---------------------------------------------------------------------------
# Equation Renderer: the standalone document for one equation (2026-12-09 audit)
# ---------------------------------------------------------------------------
# Display mode used \[...\], which takes the whole line width even in a standalone page: E = mc^2 came out as 79 px of
# ink in a 741 px wide image. $\displaystyle ...$ keeps display-size symbols and a tight box. What people paste was
# also refused: math with its own delimiters ($x$, $$x$$, \[x\], \(x\)), and align or gather blocks, which cannot sit
# inside math. Those are unwrapped, and numbered environments become their unnumbered inner forms.

_EQ_DELIMS = (("$$", "$$"), ("\\[", "\\]"), ("\\(", "\\)"), ("$", "$"))
_EQ_WRAPPERS = ("equation", "equation*", "displaymath", "math")
# Outer environment -> inner form usable inside math.
_EQ_INNER = {
    "align": "aligned", "align*": "aligned", "flalign": "aligned", "flalign*": "aligned", "eqnarray": "aligned",
    "eqnarray*": "aligned", "gather": "gathered", "gather*": "gathered", "multline": "gathered", "multline*": "gathered",
}
_EQ_ENV_RE = re.compile(r"^\\begin\{([a-z]+\*?)\}(\{\d+\})?(.*)\\end\{\1\}$", re.S)


def _strip_eq_tags(body: str) -> str:
    body = re.sub(r"\\(?:tag\*?|label)\s*\{[^{}]*\}", "", body)
    return re.sub(r"\\(?:nonumber|notag)\b\s*", "", body)


def equation_body(equation: str) -> str:
    """The math to typeset, with pasted delimiters and outer environments taken off."""
    # A blank line is a paragraph break, which math cannot hold.
    s = re.sub(r"\n[ \t]*\n+", "\n", equation.strip())
    for _ in range(3):  # "$$\begin{aligned}...$$" or "\[\begin{equation}..." nest at most this deep in practice
        changed = False
        for a, b in _EQ_DELIMS:
            if len(s) > len(a) + len(b) and s.startswith(a) and s.endswith(b):
                inner = s[len(a):-len(b)].strip()
                # "$a$ and $b$" is not one wrapped expression.
                if a == "$" and "$" in inner:
                    continue
                s, changed = inner, True
                break
        m = _EQ_ENV_RE.match(s)
        if m:
            env, arg, inner = m.group(1), m.group(2) or "", m.group(3).strip()
            if env in _EQ_WRAPPERS:
                s, changed = _strip_eq_tags(inner), True
            elif env in ("alignat", "alignat*") and arg:
                s, changed = "\\begin{alignedat}" + arg + _strip_eq_tags(inner) + "\\end{alignedat}", True
            elif env in _EQ_INNER:
                inner = inner.replace("&=&", "&=") if env.startswith("eqnarray") else inner
                s = "\\begin{" + _EQ_INNER[env] + "}" + _strip_eq_tags(inner) + "\\end{" + _EQ_INNER[env] + "}"
                changed = True
        if not changed:
            break
    return s


def equation_document(equation: str, mode: str) -> str:
    """A standalone LaTeX document whose page is the equation's own size."""
    body = equation_body(equation)
    math = "$\\displaystyle " + body + "$" if mode == "display" else "$" + body + "$"
    return (
        "\\documentclass[border=6pt,preview]{standalone}\n"
        "\\usepackage{amsmath}\n"
        "\\usepackage{amssymb}\n"
        "\\usepackage{amsfonts}\n"
        "\\usepackage{mathtools}\n"
        "\\usepackage{bm}\n"
        "\\begin{document}\n"
        f"{math}\n"
        "\\end{document}\n"
    )
