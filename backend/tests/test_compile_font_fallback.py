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


# ---- the notice sent with a repaired PDF (2026-12-09: a researcher whose venue requires Times must know the PDF
# uses TeX Gyre Termes; the figure placeholder boxes were silent too)

def test_font_repair_returns_a_note(monkeypatch, tmp_path):
    _fake(monkeypatch, [_fail(LOG_TNR), OK_FRESH()])
    res = runner.run_compile(tmp_path, DOC, "xelatex", 60)
    assert res.notes == [
        "Times New Roman is not installed on our server, so this PDF uses TeX Gyre Termes, which has the same "
        "letter widths. Compiled on your own computer, the document will use Times New Roman."]


def test_font_and_figure_repairs_each_add_a_note(monkeypatch, tmp_path):
    fig = "! LaTeX Error: File `fig1.png' not found."
    _fake(monkeypatch, [_fail(LOG_TNR), _fail(fig), OK_FRESH()])
    res = runner.run_compile(tmp_path, DOC, "xelatex", 60, figure_placeholders=True)
    assert len(res.notes) == 2 and "TeX Gyre Termes" in res.notes[0]
    assert res.notes[1].startswith("1 figure was not in the upload") and "fig1.png" in res.notes[1]


def test_no_note_without_a_repair_or_when_the_repair_fails(monkeypatch, tmp_path):
    _fake(monkeypatch, [OK_FRESH()])
    assert runner.run_compile(tmp_path, DOC, "xelatex", 60).notes == []
    first = _fail(LOG_TNR)
    _fake(monkeypatch, [first, _fail("Undefined control sequence.")])
    res = runner.run_compile(tmp_path, DOC, "xelatex", 60)
    assert res is first and res.notes == []


def test_figure_note_lists_at_most_five_names():
    note = core.figure_placeholder_note([f"f{i}.png" for i in range(7)])
    assert note.startswith("7 figures were") and "f4.png and 2 more" in note and "f5.png" not in note


def test_notes_header_is_ascii_json_and_capped():
    import json
    h = core.compile_notes_header(["café 東.png\r\nX-Evil: 1", "x" * 3000])
    assert h.isascii() and "\r" not in h and "\n" not in h
    assert json.loads(h) == ["café 東.png\r\nX-Evil: 1"]


def test_pdf_response_carries_the_notes_header(monkeypatch):
    import json

    from fastapi.testclient import TestClient

    import app as backend_app

    monkeypatch.setattr(backend_app, "rate_dict", {})
    note = core.font_substitution_note("Arial")
    monkeypatch.setattr(runner, "run_compile",
                        lambda *a, **k: runner.CompileResult(True, b"%PDF-1.5 x", [], "", notes=[note]))
    client = TestClient(backend_app.web.local())
    r = client.post("/compile", files={"file": ("main.tex", DOC.encode(), "text/plain")}, data={"engine": "xelatex"},
                    headers={"Origin": "https://purplelink.llc"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/pdf")
    assert json.loads(r.headers["x-compile-notes"]) == [note]
    assert "X-Compile-Notes" in r.headers.get("access-control-expose-headers", "")

    monkeypatch.setattr(runner, "run_compile", lambda *a, **k: runner.CompileResult(True, b"%PDF-1.5 x", [], ""))
    r = client.post("/compile", files={"file": ("main.tex", DOC.encode(), "text/plain")}, data={"engine": "xelatex"})
    assert r.status_code == 200 and "x-compile-notes" not in r.headers


def OK_FRESH():
    return runner.CompileResult(True, b"%PDF", [], "")
