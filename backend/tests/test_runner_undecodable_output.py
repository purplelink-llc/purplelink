"""TeX output that is not valid UTF-8 must not raise out of the runner (2026-12-11).

pdflatex wraps console lines at 79 columns, so an error about a non-ASCII character can end mid-sequence. The runner
read stdout in strict text mode, so communicate() raised UnicodeDecodeError and the request became an HTTP 500.
"""
from latextools import core, runner

BAD = "printf 'before \\200 after\\n'"   # 0x80 alone is not valid UTF-8


def test_compile_survives_undecodable_stdout(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "build_latexmk_command", lambda engine, name: ["sh", "-c", BAD + "; exit 1"])
    res = runner.run_compile(tmp_path, "x", "pdflatex", timeout=20)
    assert res.ok is False and res.timed_out is False
    assert "�" in res.log          # the bad byte is replaced, the rest of the output is kept


def test_diff_survives_undecodable_latexdiff_output(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "build_latexdiff_command", lambda old, new, markup="UNDERLINE": ["sh", "-c", BAD + " >&2; exit 2"])
    res = runner.run_diff(tmp_path, "old", "new", "pdflatex", 120, add_legend=False)
    assert res.ok is False
    assert "�" in res.errors[0]["message"]


def test_valid_non_ascii_output_is_unchanged(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "build_latexmk_command",
                        lambda engine, name: ["sh", "-c", "printf 'M\\303\\274ller \\346\\235\\261\\n'; exit 1"])
    res = runner.run_compile(tmp_path, "x", "pdflatex", timeout=20)
    assert "Müller 東" in res.log
