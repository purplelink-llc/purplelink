"""LaTeX Diff: with two project zips, an edit inside an \\input or \\include file is marked (2026-12-09).

Before, latexdiff only saw the two main files. Both read \\input{sections/intro}, so a changed intro came out
with nothing marked. The includes are now inlined from each version's own project, and nothing else is touched.
"""
from pathlib import Path

from latextools import runner, texflatten

MAIN = r"""\documentclass{article}
\begin{document}
\input{sections/intro}
\include{results}
\input{glyphtounicode}
\includegraphics{fig.png}
\bibliography{refs}
% \input{sections/commented}
\end{document}
"""


def _project(root: Path, intro: str, results: str = "Accuracy was 91 percent.") -> None:
    (root / "sections").mkdir(parents=True)
    (root / "sections" / "intro.tex").write_text(intro, encoding="utf-8")
    (root / "results.tex").write_text(results, encoding="utf-8")
    (root / "sections" / "commented.tex").write_text("SHOULD NOT APPEAR", encoding="utf-8")
    (root / "main.tex").write_text(MAIN, encoding="utf-8")


def test_each_version_inlines_its_own_files(tmp_path):
    work, old = tmp_path, tmp_path / "_old"
    _project(work, "Phishing costs rose sharply.")
    _project(old, "Phishing costs rose.")
    (work / "new.tex").write_text(MAIN, encoding="utf-8")
    (work / "old.tex").write_text(MAIN, encoding="utf-8")
    assert runner.inline_project_includes(work, old) is True
    new_tex = (work / "new.tex").read_text()
    old_tex = (work / "old.tex").read_text()
    assert "Phishing costs rose sharply." in new_tex and "sharply" not in old_tex
    assert "\\input{sections/intro}" not in new_tex
    # \include keeps its page breaks
    assert "\\clearpage\nAccuracy was 91 percent.\n\\clearpage" in new_tex
    # What cannot or should not be inlined stays exactly as written
    for kept in ("\\input{glyphtounicode}", "\\includegraphics{fig.png}", "\\bibliography{refs}",
                 "% \\input{sections/commented}"):
        assert kept in new_tex and kept in old_tex
    assert "SHOULD NOT APPEAR" not in new_tex


def test_paths_outside_the_project_are_never_read(tmp_path):
    secret = tmp_path / "secret.tex"
    secret.write_text("TOP SECRET", encoding="utf-8")
    root = tmp_path / "proj"
    root.mkdir()
    (root / "link.tex").symlink_to(secret)
    text = "\\input{../secret}\n\\input{" + str(secret) + "}\n\\input{link}\n"
    out = texflatten.inline_for_diff(root, text, root / "main.tex")
    assert out == text and "TOP SECRET" not in out


def test_endinput_stops_the_included_file_only(tmp_path):
    (tmp_path / "a.tex").write_text("Kept text.\n\\endinput  tail\nDropped text.\n", encoding="utf-8")
    out = texflatten.inline_for_diff(tmp_path, "\\input{a}\nAfter the input.\n")
    assert "Kept text." in out and "tail" in out and "Dropped text." not in out
    assert "\\endinput" not in out and "After the input." in out
    # a commented \endinput does nothing
    (tmp_path / "b.tex").write_text("One % \\endinput\nTwo\n", encoding="utf-8")
    assert "Two" in texflatten.inline_for_diff(tmp_path, "\\input{b}")


def test_includeonly_is_respected(tmp_path):
    for n in ("a", "b"):
        (tmp_path / f"{n}.tex").write_text(f"Chapter {n.upper()}.", encoding="utf-8")
    text = "\\includeonly{a}\n\\begin{document}\n\\include{a}\n\\include{b}\n\\end{document}\n"
    out = texflatten.inline_for_diff(tmp_path, text)
    assert "Chapter A." in out and "Chapter B." not in out and "\\include{b}" in out


def test_nesting_cycles_bare_input_import_and_subfile(tmp_path):
    (tmp_path / "ch").mkdir()
    (tmp_path / "ch" / "one.tex").write_text("One. \\input{ch/two}", encoding="utf-8")
    (tmp_path / "ch" / "two.tex").write_text("Two. \\input{ch/one}", encoding="utf-8")   # cycle back to one
    (tmp_path / "ch" / "sub.tex").write_text(
        "\\documentclass[main]{subfiles}\n\\begin{document}\nSub body.\n\\end{document}\n", encoding="utf-8")
    (tmp_path / "bare.tex").write_text("Bare.", encoding="utf-8")
    out = texflatten.inline_for_diff(
        tmp_path, "\\input{ch/one}\n\\import{ch/}{sub}\n\\subfile{ch/sub}\n\\input bare.tex\n")
    assert out.count("One.") == 1 and "Two." in out and "\\input{ch/one}" in out   # the cycle stops, kept as written
    assert out.count("Sub body.") == 2 and "subfiles" in out                         # \import inlines the whole file
    assert "Bare." in out


def test_too_large_falls_back_to_the_upload(tmp_path, monkeypatch):
    monkeypatch.setattr(texflatten, "MAX_TOTAL_BYTES", 50)
    work, old = tmp_path, tmp_path / "_old"
    _project(work, "x" * 100)
    _project(old, "short")
    (work / "new.tex").write_text(MAIN, encoding="utf-8")
    (work / "old.tex").write_text(MAIN, encoding="utf-8")
    assert runner.inline_project_includes(work, old) is False
    assert (work / "new.tex").read_text() == MAIN and (work / "old.tex").read_text() == MAIN


def _latin1_case(tmp_path, latin1_main: bool):
    work, old = tmp_path, tmp_path / "_old"
    _project(work, "Phishing costs rose sharply.")
    _project(old, "Phishing costs rose.")
    if latin1_main:
        main = MAIN.replace("\\begin{document}", "\\begin{document}\nR\u00e9sum\u00e9 des co\u00fbts.").encode("latin-1")
    else:
        main = MAIN.encode("utf-8")
        (work / "results.tex").write_bytes("Pr\u00e9cision 91 pour cent.".encode("latin-1"))
    (work / "new.tex").write_bytes(main)
    (work / "old.tex").write_bytes(main)
    return work, old, main


def test_latin1_included_file_leaves_both_sides_as_uploaded(tmp_path):
    work, old, main = _latin1_case(tmp_path, latin1_main=False)
    assert runner.inline_project_includes(work, old) is False
    assert (work / "new.tex").read_bytes() == main
    assert (work / "old.tex").read_bytes() == main


def test_latin1_main_leaves_both_sides_as_uploaded(tmp_path):
    work, old, main = _latin1_case(tmp_path, latin1_main=True)
    assert runner.inline_project_includes(work, old) is False
    assert (work / "new.tex").read_bytes() == main
    assert (work / "old.tex").read_bytes() == main


def test_any_inliner_error_falls_back(tmp_path, monkeypatch):
    work, old = tmp_path, tmp_path / "_old"
    _project(work, "a")
    _project(old, "b")
    (work / "new.tex").write_text(MAIN, encoding="utf-8")
    (work / "old.tex").write_text(MAIN, encoding="utf-8")

    def boom(*a, **k):
        raise RuntimeError("parser bug")

    monkeypatch.setattr(texflatten, "inline_for_diff", boom)
    assert runner.inline_project_includes(work, old) is False
    assert (work / "new.tex").read_text(encoding="utf-8") == MAIN
