"""The TeX images refuse to build unless all three confinement settings took effect (2026-12-09).

The equation and compile routes rely on texmf.cnf, not on the input blocklist: \\csname input\\endcsname gets past a
regex, so shell_escape=f, openin_any=p and openout_any=p must hold in every image that runs user TeX.
"""
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]


def test_texmf_hardening_sets_all_three():
    cnf = (BACKEND / "texmf.cnf").read_text()
    for line in ("shell_escape = f", "openin_any = p", "openout_any = p"):
        assert line in cnf


def test_every_tex_image_verifies_all_three_at_build_time():
    for name in ("app.py", "compile_mcp_app.py"):
        src = (BACKEND / name).read_text()
        for var, val in (("shell_escape", "f"), ("openin_any", "p"), ("openout_any", "p")):
            assert f'kpsewhich -var-value={var})\\" = {val}' in src, (name, var)
