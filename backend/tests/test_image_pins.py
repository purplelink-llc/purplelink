"""The Modal image's Python packages are pinned exactly (so a dependency scan sees the versions that ship), and
requirements-dev.txt, which mirrors them for CI, agrees with app.py on every package both list."""
import re
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
MUST_PIN = ["bibtexparser", "pdfplumber", "pdf2image", "pypdf", "feedparser"]


def _specs(text):
    """name -> spec for lines like "name==1.2.3" or name>=1,<2 (quotes and extras stripped)."""
    out = {}
    for line in text.splitlines():
        m = re.match(r"""\s*["']?([A-Za-z0-9_.\-]+)(?:\[[^\]]*\])?(\S*)""", line)
        if not m:
            continue
        spec = re.split(r"""["'\s#]""", m.group(2))[0]
        if spec.startswith(("==", ">=", "<=", "<", ">")):
            out.setdefault(m.group(1).lower(), spec.rstrip(","))
    return out


def test_scanned_packages_are_pinned_exactly():
    files = [BACKEND / "app.py", BACKEND / "citation_mcp_app.py", BACKEND / "digest" / "app.py", BACKEND / "requirements-dev.txt"]
    for f in files:
        specs = _specs(f.read_text())
        for name in MUST_PIN:
            if name in specs:
                assert specs[name].startswith("=="), f"{f.name}: {name} is {specs[name]}, pin it with =="


def test_requirements_dev_matches_app_image():
    app = _specs((BACKEND / "app.py").read_text())
    dev = _specs((BACKEND / "requirements-dev.txt").read_text())
    assert {"bibtexparser", "pdfplumber", "pdf2image", "pypdf"} <= set(app), "app.py image list not parsed"
    for name in MUST_PIN:
        if name in app and name in dev:
            assert app[name] == dev[name], f"{name}: app.py {app[name]} vs requirements-dev.txt {dev[name]}"
    assert all(n in dev for n in ["bibtexparser", "pdfplumber", "pdf2image", "pypdf", "feedparser"])


def test_mcp_images_pin_every_package_they_install():
    for name in ["citation_mcp_app.py", "compile_mcp_app.py"]:
        text = (BACKEND / name).read_text()
        installs = re.findall(r"\.pip_install\((.*?)\n    \)", text, re.S)
        assert len(installs) == text.count(".pip_install(") == 1, name
        packages = re.findall(r'^\s*"([^"]+)",', installs[0], re.M)
        assert len(packages) > 20, name
        assert all(re.fullmatch(r"[A-Za-z0-9_.\-]+==[\w.]+", p) for p in packages), name
        # The full set, not only the direct ones: these arrive through mcp and httpx.
        assert {"starlette", "python-multipart", "certifi", "anyio", "uvicorn", "pydantic"} <= {p.split("==")[0] for p in packages}, name
