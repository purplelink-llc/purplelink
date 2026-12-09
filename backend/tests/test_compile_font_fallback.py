"""LaTeX to PDF: a document that names a Windows or macOS font through fontspec compiles with an installed font of
the same metrics instead of failing (2026-12-09: \\setmainfont{Times New Roman} on XeLaTeX stopped with
'The font "Times New Roman" cannot be found')."""
from pathlib import Path

from latextools import core, runner

DOC = "\\documentclass{article}\\usepackage{fontspec}\n\\setmainfont{Times New Roman}\n\\setsansfont[Scale=0.9]{ Arial }\n\\begin{document}Hi\\end{document}"
LOG_TNR = 'Package fontspec Error: The font "Times New Roman" cannot be found.'


def test_missing_fonts_read_through_log_line_wraps():
    log = 'Package fontspec Error: The font "Times New Ro\nman" cannot be\nfound.\nThe font "Arial" cannot be found.'
    assert core.missing_system_fonts(log) == ["Times New Roman", "Arial"]
    assert core.missing_system_fonts("Undefined control sequence.") == []


def test_substitution_replaces_only_braced_names():
    out = core.substitute_system_fonts(DOC + " Arial is a font.", ["Times New Roman", "Arial"])
    assert "\\setmainfont{TeX Gyre Termes}" in out and "\\setsansfont[Scale=0.9]{Arimo}" in out
    assert out.endswith(" Arial is a font.")


def test_unknown_font_or_no_change_gives_none():
    assert core.substitute_system_fonts(DOC, ["Times New Roman", "Proxima Nova"]) is None
    assert core.substitute_system_fonts(DOC, []) is None
    assert core.substitute_system_fonts("\\fontspec{Calibri Light}", ["Calibri"]) is None


def _fake(monkeypatch, results):
    calls = []

    def once(workdir, tex, engine, timeout):
        if tex is not None:
            (Path(workdir) / "main.tex").write_text(tex, encoding="utf-8")
        calls.append((Path(workdir) / "main.tex").read_text(encoding="utf-8"))
        return results[len(calls) - 1]

    monkeypatch.setattr(runner, "_compile_once", once)
    return calls


def _fail(log):
    return runner.CompileResult(False, None, [{"file": "main.tex", "line": 2, "message": log}], log)


OK = runner.CompileResult(True, b"%PDF", [], "")


def test_font_repair_then_pdf(monkeypatch, tmp_path):
    calls = _fake(monkeypatch, [_fail(LOG_TNR), OK])
    res = runner.run_compile(tmp_path, DOC, "xelatex", 60, figure_placeholders=True)
    assert res.ok and len(calls) == 2 and "{TeX Gyre Termes}" in calls[1]


def test_font_repair_then_figure_placeholders(monkeypatch, tmp_path):
    fig = "! LaTeX Error: File `fig1.png' not found."
    calls = _fake(monkeypatch, [_fail(LOG_TNR), _fail(fig), OK])
    res = runner.run_compile(tmp_path, DOC, "xelatex", 60, figure_placeholders=True)
    assert res.ok and len(calls) == 3
    assert "{TeX Gyre Termes}" in calls[2] and "DeclareDocumentCommand{\\includegraphics}" in calls[2]


def test_failed_repair_returns_the_first_errors(monkeypatch, tmp_path):
    first = _fail(LOG_TNR)
    _fake(monkeypatch, [first, _fail("Undefined control sequence.")])
    assert runner.run_compile(tmp_path, DOC, "xelatex", 60) is first


def test_unknown_font_is_not_retried(monkeypatch, tmp_path):
    calls = _fake(monkeypatch, [_fail('The font "Proxima Nova" cannot be found.')])
    assert not runner.run_compile(tmp_path, DOC, "xelatex", 60).ok and len(calls) == 1
