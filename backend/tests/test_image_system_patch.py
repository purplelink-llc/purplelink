"""The images that open uploaded documents take Debian's security updates for the packages Modal's base image ships.
app.py and compile_mcp_app.py are separate Modal apps, so each spells the step out; they must not drift apart."""
import re
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent


def _block(text):
    return re.search(r'^SYSTEM_PATCH_DATE = "\d{4}-\d{2}-\d{2}"\nSYSTEM_PATCH = \(\n.*?^\)$', text, re.S | re.M).group(0)


def test_document_images_take_system_updates():
    app, mcp = (BACKEND / "app.py").read_text(), (BACKEND / "compile_mcp_app.py").read_text()
    assert _block(app) == _block(mcp)
    assert "apt-get upgrade -y" in _block(app)
    # Every image that installs document tools or a JRE is patched, after its Python packages.
    assert app.count(".run_commands(SYSTEM_PATCH)") == 2
    assert mcp.count(".run_commands(SYSTEM_PATCH)") == 1


def test_the_pdf_structure_converter_is_an_exact_version():
    assert re.search(r'pip_install\("opendataloader-pdf==[\d.]+"\)', (BACKEND / "app.py").read_text())
