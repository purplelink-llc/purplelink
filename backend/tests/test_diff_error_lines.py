"""LaTeX Diff: a compile error's line number points into latexdiff's generated file, not into either upload, so
it is dropped for main.tex (2026-12-09: a five-line main.tex was reported as failing at "line 44")."""
from latextools import runner


class _Proc:
    returncode = 0
    pid = 1

    def communicate(self, timeout=None):
        return "\\documentclass{article}\\begin{document}x\\end{document}", ""


def _run(monkeypatch, tmp_path, errors, ok=False):
    monkeypatch.setattr(runner.subprocess, "Popen", lambda *a, **k: _Proc())
    monkeypatch.setattr(runner, "run_compile",
                        lambda *a, **k: runner.CompileResult(ok, b"%PDF" if ok else None, errors, "log"))
    return runner.run_diff(tmp_path, "old", "new", "pdflatex", 120, add_legend=False)


def test_main_tex_lines_are_dropped_but_included_files_keep_theirs(monkeypatch, tmp_path):
    res = _run(monkeypatch, tmp_path, [
        {"file": "./main.tex", "line": 44, "message": "File not found: sections/intro.tex."},
        {"file": "main.tex", "line": 12, "message": "Undefined control sequence."},
        {"file": "./sections/results.tex", "line": 7, "message": "Missing $ inserted."},
        {"file": "latexdiff", "line": 0, "message": "x"},
    ])
    assert [e["line"] for e in res.errors] == [0, 0, 7, 0]
    assert res.errors[0]["message"] == "File not found: sections/intro.tex."


def test_success_is_untouched(monkeypatch, tmp_path):
    res = _run(monkeypatch, tmp_path, [], ok=True)
    assert res.ok and res.errors == []
