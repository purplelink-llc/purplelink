"""Subprocess execution of latexmk / latexdiff in a working directory.

This is the only module that requires the TeX toolchain, so it is covered
by integration tests that skip when latexmk is unavailable.
"""
from __future__ import annotations

import logging
import os
import signal
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from latextools import core, texflatten
from latextools.safe_exec import minimal_env

logger = logging.getLogger(__name__)


@dataclass
class CompileResult:
    ok: bool
    pdf_bytes: bytes | None
    errors: list[dict]
    log: str
    timed_out: bool = False
    # Plain-language notes on what the compiler changed to produce the PDF (a substituted font, figures drawn as
    # boxes). Sent with the PDF in the X-Compile-Notes header and shown above the preview.
    notes: list[str] = field(default_factory=list)


_BUILD_FILES = ("pdf", "log", "aux", "fdb_latexmk", "fls", "out", "toc", "bbl", "blg", "xdv", "synctex.gz")
_MIN_RETRY_SECONDS = 10


def run_compile(
    workdir: Path, tex_source: str | None, engine: str, timeout: int,
    figure_placeholders: bool = False,
) -> CompileResult:
    """Compile workdir/main.tex with latexmk.

    If *tex_source* is given it is written to main.tex first; pass None when
    the file already exists in *workdir* (e.g. extracted from a project ZIP).

    With *figure_placeholders* (single .tex uploads only: there is no folder the figures could be in), a run that
    stops only on missing figures is compiled once more with each figure drawn as a labelled box. If that second
    run does not give a clean PDF, the first run's errors are returned unchanged.

    A run that stops because fontspec cannot find a Windows or macOS font (Times New Roman, Arial, Calibri...)
    is compiled once more with an installed font of the same metrics (core.SYSTEM_FONT_SUBSTITUTES), under
    the same rule: the first run's errors come back unless the repaired run gives a clean PDF.
    """
    started = time.monotonic()
    first = _compile_once(workdir, tex_source, engine, timeout)
    res = first
    # Up to two repairs, in the order TeX meets the problems: a font fontspec cannot find (it stops in the
    # preamble), then missing figures. Each runs only if the previous run failed on exactly that.
    notes: list[str] = []
    for step in ("fonts", "figures"):
        if res.ok or res.timed_out:
            break
        main = Path(workdir) / "main.tex"
        tex = main.read_text(encoding="utf-8", errors="replace")
        if step == "fonts":
            fonts = core.missing_system_fonts(res.log)
            patched = core.substitute_system_fonts(tex, fonts)
            step_notes = [core.font_substitution_note(f) for f in fonts] if patched is not None else []
        elif figure_placeholders and core.only_missing_images(res.log):
            patched = core.inject_figure_placeholders(tex)
            step_notes = [core.figure_placeholder_note(core.missing_files(res.log))]
        else:
            patched = None
        remaining = int(timeout - (time.monotonic() - started))
        if patched is None or remaining < _MIN_RETRY_SECONDS:
            continue
        for ext in _BUILD_FILES:
            (Path(workdir) / f"main.{ext}").unlink(missing_ok=True)
        res = _compile_once(workdir, patched, engine, remaining)
        notes += step_notes
        if res.ok:
            logger.info("compile ok after the %s repair", step)
    if res.ok:
        res.notes = notes
        return res
    return first


# TeX and latexdiff write bytes, and pdflatex wraps its console output at 79 columns, so an error line about a non-ASCII
# character can end in the middle of a UTF-8 sequence. A strict text-mode read raised UnicodeDecodeError out of
# communicate() and the request ended as an HTTP 500 instead of the compile error (reproduced 2026-12-11 on the live
# image with a document containing a character pdflatex cannot typeset). Every read here replaces bad bytes.
def _compile_once(
    workdir: Path, tex_source: str | None, engine: str, timeout: int
) -> CompileResult:
    cmd = core.build_latexmk_command(engine, "main")  # validates engine; raises on bad
    if tex_source is not None:
        tex_path = Path(workdir) / "main.tex"
        tex_path.write_text(tex_source, encoding="utf-8")

    proc = subprocess.Popen(
        cmd, cwd=workdir, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        encoding="utf-8", errors="replace", start_new_session=True, env=minimal_env(workdir),
    )
    try:
        stdout, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        proc.communicate()
        return CompileResult(False, None, [], "", timed_out=True)

    log_path = Path(workdir) / "main.log"
    log = log_path.read_text(errors="replace") if log_path.exists() else stdout
    pdf_path = Path(workdir) / "main.pdf"

    if proc.returncode == 0 and pdf_path.exists():
        return CompileResult(True, pdf_path.read_bytes(), [], log)
    # latexmk exits non-zero when bibtex or biber fails (for example a missing .bib), yet the PDF is complete
    # apart from unresolved citations. Return it when TeX itself recorded no error (2026-10-23).
    if pdf_path.exists() and not core.log_has_tex_error(log):
        return CompileResult(True, pdf_path.read_bytes(), [], log)
    # A failed run always carries a message: an empty list reached the page as a blank error (2026-12-11).
    errors = core.parse_latex_log(log) or [{"file": "main.tex", "line": 0, "message": core.NO_ERROR_LINE_MESSAGE}]
    return CompileResult(False, None, errors, log)


def inline_project_includes(workdir: Path, old_dir: Path) -> bool:
    """Rewrite workdir/old.tex and workdir/new.tex with their included .tex files inlined, the old version's from
    *old_dir* and the new version's from *workdir*. Both or neither: if either side is too large, both stay as
    uploaded. Returns whether they were rewritten.

    Never raises: any failure (a main or included file that is not UTF-8, an unreadable file, a parser bug) leaves
    both files as uploaded, which is how /diff worked before inlining existed."""
    workdir, old_dir = Path(workdir), Path(old_dir)
    old_path, new_path = workdir / "old.tex", workdir / "new.tex"
    try:
        old = texflatten.inline_for_diff(old_dir, old_path.read_text(encoding="utf-8"), old_dir / "main.tex")
        new = texflatten.inline_for_diff(workdir, new_path.read_text(encoding="utf-8"), workdir / "main.tex")
        if old is None or new is None:
            return False
        old_bytes, new_bytes = old.encode("utf-8"), new.encode("utf-8")
    except Exception as exc:  # noqa: BLE001 - fall back to the unflattened diff, never a 500
        logger.warning("diff include inlining skipped: %s", type(exc).__name__)
        return False
    # Encode both before writing either, so a failure cannot leave one side flattened and the other not.
    old_path.write_bytes(old_bytes)
    new_path.write_bytes(new_bytes)
    return True


def run_diff(
    workdir: Path,
    old_source: str | None,
    new_source: str | None,
    engine: str,
    timeout: int,
    add_legend: bool,
    figure_placeholders: bool = False,
) -> CompileResult:
    """Run latexdiff(old,new) -> main.tex, then compile it.

    Pass None for *old_source* / *new_source* when the corresponding
    old.tex / new.tex already exist in *workdir* (e.g. extracted from project
    ZIPs by the caller).

    The *timeout* budget is split: latexdiff (a fast Perl pass) gets a small
    slice, the compile gets the remainder, so the total stays within one
    *timeout* window (avoids exceeding the Modal wall-clock limit).
    """
    if old_source is not None:
        (Path(workdir) / "old.tex").write_text(old_source, encoding="utf-8")
    if new_source is not None:
        (Path(workdir) / "new.tex").write_text(new_source, encoding="utf-8")
    started = time.monotonic()
    diff_timeout = max(10, timeout // 4)

    def _latexdiff(markup: str):
        """(diff text, None) on success, (None, CompileResult) when latexdiff failed or timed out."""
        proc = subprocess.Popen(
            core.build_latexdiff_command("old.tex", "new.tex", markup), cwd=workdir, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, encoding="utf-8", errors="replace", start_new_session=True,
            env=minimal_env(workdir),
        )
        try:
            diff_out, diff_err = proc.communicate(timeout=diff_timeout)
        except subprocess.TimeoutExpired:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            proc.communicate()
            return None, CompileResult(False, None, [], "", timed_out=True)
        if proc.returncode != 0:
            return None, CompileResult(
                False, None,
                [{"file": "latexdiff", "line": 0, "message": diff_err.strip()[:500]}],
                diff_err,
            )
        return diff_out, None

    diff_tex, failed = _latexdiff("UNDERLINE")
    if failed is not None:
        return failed
    if add_legend:
        diff_tex = core.inject_diff_legend(diff_tex)
    res = run_compile(workdir, diff_tex, engine, timeout - diff_timeout, figure_placeholders)
    if not res.ok and not res.timed_out and core.ulem_failure(res.log):
        # ulem (the underline markup) stopped the compile, not the document. Mark the changes with colour instead;
        # if that run does not give a PDF either, the first run's errors are returned unchanged.
        remaining = int(timeout - (time.monotonic() - started))
        if remaining >= _MIN_RETRY_SECONDS:
            alt_tex, alt_failed = _latexdiff("CFONT")
            if alt_failed is None:
                for ext in _BUILD_FILES:
                    (Path(workdir) / f"main.{ext}").unlink(missing_ok=True)
                alt = run_compile(workdir, alt_tex, engine, remaining, figure_placeholders)
                if alt.ok:
                    logger.info("diff ok after the CFONT fallback")
                    alt.notes = list(alt.notes) + [core.CFONT_NOTE]
                    return alt
    if not res.ok:
        # The compile runs on latexdiff's marked-up file, whose lines do not match either upload ("line 44" for a
        # five-line main.tex). Line 0 tells the page to show the message without a line number.
        for err in res.errors:
            if isinstance(err, dict) and err.get("file", "").lstrip("./") == "main.tex":
                err["line"] = 0
    return res


@dataclass
class ConvertResult:
    ok: bool
    docx_bytes: bytes | None
    error: str = ""


def convert_to_manuscript(
    workdir: Path, tex_source: str | None, anonymize: bool,
    style: str = "manuscript",
) -> ConvertResult:
    """pandoc(.tex) -> base.docx, then apply the manuscript post-processor.

    If *tex_source* is given it is written to main.tex first; pass None when
    the file already exists in *workdir* (e.g. extracted from a project ZIP).
    When a .bib file is present in *workdir*, pandoc --bibliography --citeproc
    is used so citations become editable Word references.
    """
    from latextools import docx_format
    from latextools.docx_anonymize import strip_thanks

    work = Path(workdir)
    tex_path = work / "main.tex"
    base_docx = work / "base.docx"
    out_docx = work / "manuscript.docx"

    if tex_source is not None:
        tex_path.write_text(tex_source, encoding="utf-8")

    # pandoc must not follow \\input, \\includegraphics and similar commands to
    # files outside the project. Flatten the safe relative includes ourselves
    # and drop every other file reference (see latextools.texflatten).
    prepared = texflatten.prepare_for_pandoc(
        work, tex_path.read_text(encoding="utf-8", errors="replace"), tex_path
    )
    flat_path = work / "flat.tex"
    flat_tex = strip_thanks(prepared.tex) if anonymize else prepared.tex
    flat_path.write_text(flat_tex, encoding="utf-8")

    bib_args: list[str] = []
    bib_files = sorted(work.glob("*.bib"))
    if bib_files:
        bib_args = ["--bibliography", str(bib_files[0]), "--citeproc"]

    # --sandbox limits pandoc to the files named on the command line. Figures
    # and listings are read from disk, so it can only be used when the project
    # has none; a document that builds command names at run time is always
    # sandboxed (its figures are not embedded).
    # If a sandboxed run fails for a reason that is only about the sandbox
    # (for example the bibliography), the flattened file is converted once more
    # without it; the file references were already checked above.
    if prepared.risky:
        attempts = [True]
    elif not prepared.needs_fs:
        attempts = [True, False]
    else:
        attempts = [False]
    proc = None
    for use_sandbox in attempts:
        base_docx.unlink(missing_ok=True)
        cmd = ["pandoc", str(flat_path), "-o", str(base_docx)]
        if use_sandbox:
            cmd.append("--sandbox")
        cmd += bib_args
        try:
            proc = subprocess.run(
                cmd,
                cwd=workdir, capture_output=True, encoding="utf-8", errors="replace", timeout=60,
                env=minimal_env(workdir),
            )
        except subprocess.TimeoutExpired:
            return ConvertResult(False, None, "Conversion timed out.")
        if proc.returncode == 0 and base_docx.exists():
            break
        if use_sandbox and len(attempts) > 1:
            logger.warning("pandoc --sandbox run failed rc=%s; retrying without it", proc.returncode)
    if proc is None or proc.returncode != 0 or not base_docx.exists():
        return ConvertResult(False, None, (proc.stderr.strip()[:500] if proc else "") or "pandoc failed")

    try:
        docx_format.format_docx(
            str(base_docx), str(out_docx), tex_path=str(flat_path),
            anonymize=anonymize, style=style,
        )
    except Exception as exc:
        return ConvertResult(False, None, f"Post-processing failed: {exc}"[:500])
    return ConvertResult(True, out_docx.read_bytes())
