"""Free LaTeX tools: plain messages for four inputs that gave a blank error, a misleading one or a junk result
(2026-12-11 baseline of /compile and /convert on the live TeX Live image)."""
import pytest

from latextools import core, runner


def test_utf16_with_bom_is_read_as_utf16():
    src = "\\documentclass{article}\\begin{document}Caf\u00e9 \u6771\\end{document}"
    assert core.decode_tex_upload(src.encode("utf-16")) == src
    assert core.decode_tex_upload(src.encode("utf-16-be").join([b"\xfe\xff", b""])) == src


def test_binary_data_is_refused_not_converted_to_junk():
    with pytest.raises(core.ValidationError, match="binary data"):
        core.decode_tex_upload(bytes(range(256)) * 4)
    with pytest.raises(core.ValidationError, match="binary data"):
        core.decode_tex_upload(b"\\documentclass{article}\x00\x01")


def test_ordinary_utf8_latin1_and_crlf_decode_as_before():
    assert core.decode_tex_upload("Müller 東京".encode()) == "Müller 東京"
    assert core.decode_tex_upload(b"a\r\nb") == "a\r\nb"
    assert core.decode_tex_upload("café".encode("latin-1")) == "caf\ufffd"   # unreadable byte replaced, not refused


MISSING_END_LOG = (
    "LaTeX Font Info:    ... okay on input line 1.\n)\n! Emergency stop.\n<*> main.tex\n             \n"
    "Here is how much of TeX's memory you used:\n\n!  ==> Fatal error occurred, no output PDF file produced!\n"
)


def test_missing_end_document_gives_a_message_not_an_empty_list():
    errors = core.parse_latex_log(MISSING_END_LOG)
    assert [e["message"] for e in errors] == [core.MISSING_END_MESSAGE]
    assert "\\end{document}" in errors[0]["message"]


def test_replacement_character_error_says_the_file_is_not_utf8():
    log = "./main.tex:5: LaTeX Error: Unicode character \ufffd (U+FFFD)\n\nSee the LaTeX manual.\n"
    errors = core.parse_latex_log(log)
    assert errors[0]["message"] == core.NOT_UTF8_MESSAGE
    # a real unsupported character keeps its own message (and its XeLaTeX hint)
    other = core.parse_latex_log("./main.tex:5: LaTeX Error: Unicode character \u6771 (U+6771)\n")
    assert "U+6771" in other[0]["message"]


def test_a_failed_compile_always_carries_a_message(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "build_latexmk_command", lambda engine, name: ["sh", "-c", "exit 1"])
    res = runner.run_compile(tmp_path, "x", "pdflatex", timeout=20)
    assert not res.ok
    assert res.errors and res.errors[0]["message"] == core.NO_ERROR_LINE_MESSAGE
