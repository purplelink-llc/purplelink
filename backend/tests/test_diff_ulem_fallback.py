"""LaTeX Diff: when ulem (the underline markup) stops the compile, the diff is rebuilt with colour markup (2026-12-11).

The live tool logged "Forbidden control sequence found while scanning use of \\UL@word" twice in one day, each a failed
run with no PDF. Colour markup (latexdiff --type=CFONT) does not use ulem."""
from latextools import core, runner

ULEM_LOG = "! Forbidden control sequence found while scanning use of \\UL@word.\n<inserted text> \\par"


class _Proc:
    def __init__(self, cmd):
        self.returncode = 0
        self.pid = 1
        self.cmd = cmd

    def communicate(self, timeout=None):
        typ = [a for a in self.cmd if a.startswith("--type=")][0]
        return "\\documentclass{article}\\begin{document}" + typ + "\\end{document}", ""


def _setup(monkeypatch, results):
    cmds, compiled = [], []
    monkeypatch.setattr(runner.subprocess, "Popen", lambda cmd, **k: (cmds.append(cmd), _Proc(cmd))[1])

    def fake_compile(workdir, tex, engine, timeout, figure_placeholders=False):
        compiled.append(tex)
        return results.pop(0)

    monkeypatch.setattr(runner, "run_compile", fake_compile)
    return cmds, compiled


def _fail(log, msg="Forbidden control sequence found while scanning use of \\UL@word."):
    return runner.CompileResult(False, None, [{"file": "main.tex", "line": 9, "message": msg}], log)


def test_ulem_failure_retries_with_colour_markup_and_adds_a_note(monkeypatch, tmp_path):
    cmds, compiled = _setup(monkeypatch, [_fail(ULEM_LOG), runner.CompileResult(True, b"%PDF", [], "ok")])
    res = runner.run_diff(tmp_path, "old", "new", "pdflatex", 120, add_legend=True)
    assert res.ok and res.pdf_bytes == b"%PDF"
    assert [[a for a in c if a.startswith("--type=")][0] for c in cmds] == ["--type=UNDERLINE", "--type=CFONT"]
    assert core.CFONT_NOTE in res.notes
    assert "CFONT" in compiled[1]


def test_failed_retry_returns_the_first_runs_errors(monkeypatch, tmp_path):
    first = _fail(ULEM_LOG)
    _setup(monkeypatch, [first, _fail("! Some other error.", "Some other error.")])
    res = runner.run_diff(tmp_path, "old", "new", "pdflatex", 120, add_legend=False)
    assert not res.ok
    assert res.errors[0]["message"].startswith("Forbidden control sequence")


def test_other_failures_are_not_retried(monkeypatch, tmp_path):
    cmds, _ = _setup(monkeypatch, [_fail("! Undefined control sequence.\nl.4 \\foo", "Undefined control sequence.")])
    res = runner.run_diff(tmp_path, "old", "new", "pdflatex", 120, add_legend=False)
    assert not res.ok and len(cmds) == 1


def test_ulem_failure_detection():
    assert core.ulem_failure(ULEM_LOG)
    assert core.ulem_failure("! LaTeX Error: Option clash for package ulem.")
    # ulem loading fine is in every successful log and must not count
    assert not core.ulem_failure("Package: ulem 2019/11/18 ulem 0.4 (SPQR)\n! Undefined control sequence.")
    assert not core.ulem_failure("")


def test_markup_argument_is_checked():
    assert "--type=CFONT" in core.build_latexdiff_command("a.tex", "b.tex", "CFONT")
    assert "--type=UNDERLINE" in core.build_latexdiff_command("a.tex", "b.tex")
    try:
        core.build_latexdiff_command("a.tex", "b.tex", "BAD;rm")
    except ValueError:
        pass
    else:
        raise AssertionError("an unknown markup type must be refused")
