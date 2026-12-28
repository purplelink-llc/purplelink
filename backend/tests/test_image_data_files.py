"""Every non-Python data file in latextools must be shipped into the Modal image.

add_local_python_source copies .py files only, so a data file read at run time
(prose_rules.json, score_checklist.json) needs its own add_local_file line in app.py.
score_checklist.json was missing until 2026-12-12, which broke AI-SCoRe in production.
"""
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]


def test_every_latextools_data_file_is_added_to_the_image():
    app_src = (BACKEND / "app.py").read_text(encoding="utf-8")
    data_files = sorted(
        p.name for p in (BACKEND / "latextools").iterdir()
        if p.is_file() and p.suffix not in {".py", ".pyc"} and not p.name.startswith(".")
    )
    assert data_files, "expected at least one data file in latextools"
    missing = [
        name for name in data_files
        if f'.add_local_file("latextools/{name}", "/root/latextools/{name}")' not in app_src
    ]
    assert not missing, f"data files not shipped into the Modal image: {missing}"
