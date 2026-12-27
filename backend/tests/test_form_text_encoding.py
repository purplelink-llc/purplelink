"""Form text is read as UTF-8 whatever charset the request header names (RFC 7578), and every image that serves web
requests pins the same starlette, so the version tested here is the version that runs."""
import re
from pathlib import Path

import pytest
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.testclient import TestClient

BACKEND = Path(__file__).resolve().parent.parent


async def _echo(request):
    async with request.form() as form:
        return JSONResponse({k: v for k, v in form.items()})


@pytest.mark.parametrize("charset", ["", "; charset=utf-8", "; charset=utf-16", "; charset=punycode"])
def test_form_text_is_utf8_whatever_the_header_says(charset):
    body = '--b\r\nContent-Disposition: form-data; name="text"\r\n\r\nnaïve 中文\r\n--b--\r\n'.encode()
    client = TestClient(Starlette(routes=[Route("/", _echo, methods=["POST"])]))
    r = client.post("/", content=body, headers={"content-type": f"multipart/form-data; boundary=b{charset}"})
    assert r.status_code == 200
    assert r.json() == {"text": "naïve 中文"}


def test_every_web_image_pins_the_tested_starlette():
    tested = re.search(r"^starlette==(\S+)$", (BACKEND / "requirements-dev.txt").read_text(), re.M).group(1)
    for name in ("app.py", "citation_mcp_app.py", "compile_mcp_app.py"):
        assert re.findall(r'"starlette==([^"]+)"', (BACKEND / name).read_text()) == [tested], name


def test_a_field_name_ending_in_a_backslash_keeps_the_filename_after_it():
    from python_multipart.multipart import parse_options_header

    value, params = parse_options_header(rb'form-data; name="a\\"; filename="paper.tex"')
    assert value == b"form-data"
    assert params[b"filename"] == b"paper.tex"
