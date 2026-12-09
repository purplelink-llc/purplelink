"""Word to LaTeX: a document with images comes back as a .zip holding the .tex and its media folder (2026-12-09).

Before, pandoc wrote \\includegraphics{media/rId10.png} but the user only got the .tex, so it never compiled.
"""
import io
import shutil
import subprocess
import zipfile

import pytest

from latextools import core
from latextools.safe_exec import run_pandoc_sandboxed

needs_pandoc = pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc not installed")

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082"
)


def _docx(tmp_path, with_image):
    md = tmp_path / "in.md"
    body = "# Results\n\nAccuracy rose 5% & recall too.\n"
    if with_image:
        (tmp_path / "fig.png").write_bytes(PNG)
        body += "\n![Model accuracy](fig.png)\n"
    md.write_text(body, encoding="utf-8")
    out = tmp_path / "input.docx"
    subprocess.run(["pandoc", str(md), "-o", str(out)], cwd=tmp_path, check=True)
    return out


def _convert(workdir):
    tex = workdir / "output.tex"
    proc = run_pandoc_sandboxed(["pandoc", "input.docx", "-o", str(tex), "--wrap=none", "--standalone",
                                 "--extract-media=."], cwd=workdir, timeout=60)
    assert proc.returncode == 0, proc.stderr
    return core.word_to_latex_payload(workdir, tex)


@needs_pandoc
def test_document_with_an_image_is_a_zip_with_the_media(tmp_path):
    src = _docx(tmp_path, with_image=True)
    work = tmp_path / "work"
    work.mkdir()
    shutil.copy(src, work / "input.docx")
    body, mtype, name = _convert(work)
    assert (mtype, name) == ("application/zip", "converted.zip")
    z = zipfile.ZipFile(io.BytesIO(body))
    names = z.namelist()
    assert "converted.tex" in names
    media = [n for n in names if n.startswith("media/")]
    assert media
    tex = z.read("converted.tex").decode()
    assert all(m in tex for m in media)   # every packed image is the one the .tex names


@needs_pandoc
def test_document_without_images_is_still_a_tex(tmp_path):
    src = _docx(tmp_path, with_image=False)
    work = tmp_path / "work"
    work.mkdir()
    shutil.copy(src, work / "input.docx")
    body, mtype, name = _convert(work)
    assert (mtype, name) == ("text/plain; charset=utf-8", "converted.tex")
    assert b"\\documentclass" in body and b"5\\%" in body


def test_symlinks_in_media_are_not_packed(tmp_path):
    (tmp_path / "media").mkdir()
    (tmp_path / "media" / "a.png").write_bytes(PNG)
    secret = tmp_path / "secret.txt"
    secret.write_text("x")
    (tmp_path / "media" / "link.png").symlink_to(secret)
    tex = tmp_path / "output.tex"
    tex.write_text("\\documentclass{article}")
    body, mtype, _ = core.word_to_latex_payload(tmp_path, tex)
    assert mtype == "application/zip"
    assert sorted(zipfile.ZipFile(io.BytesIO(body)).namelist()) == ["converted.tex", "media/a.png"]
