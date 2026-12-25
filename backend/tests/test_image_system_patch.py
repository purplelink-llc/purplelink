"""Every image we serve takes Debian's security updates for the packages Modal's base image ships.
app.py and the two MCP apps are separate Modal apps, so each spells the step out; they must not drift apart."""
import re
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent


def _block(text):
    return re.search(r'^SYSTEM_PATCH_DATE = "\d{4}-\d{2}-\d{2}"\nSYSTEM_PATCH = \(\n.*?^\)$', text, re.S | re.M).group(0)


def test_every_served_image_takes_system_updates():
    texts = {n: (BACKEND / n).read_text() for n in ("app.py", "compile_mcp_app.py", "citation_mcp_app.py")}
    assert len({_block(t) for t in texts.values()}) == 1
    assert "apt-get upgrade -y" in _block(texts["app.py"])
    for name, text in texts.items():
        images = re.findall(r"^\w*image = \(\n.*?^\)$", text, re.S | re.M)
        assert len(images) == text.count("modal.Image.debian_slim("), name
        for image in images:
            # Once, and after the Python packages.
            before, found, after = image.partition(".run_commands(SYSTEM_PATCH)")
            assert found and ".run_commands(SYSTEM_PATCH)" not in after and ".pip_install(" not in after, name


def test_the_pdf_structure_converter_is_an_exact_version():
    assert re.search(r'pip_install\("opendataloader-pdf==[\d.]+"\)', (BACKEND / "app.py").read_text())
