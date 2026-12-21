"""/compile, /diff and /convert read uploads through the cap (they used to buffer the whole file before checking its size),
and the public JSON routes read at most 16 KB. Drives the real FastAPI app through TestClient; nothing is compiled or sent."""
import io

import pytest
from fastapi.testclient import TestClient

import app as backend_app
from latextools import core


class _FakeDict:
    def __init__(self):
        self._data = {}

    def get(self, key, default=None):
        return self._data.get(key, default)

    def __setitem__(self, key, value):
        self._data[key] = value


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(backend_app, "rate_dict", _FakeDict())
    return TestClient(backend_app.web.local())


BOUNDARY = "vale-boundary"


def _multipart(fields_files, chunk=64 * 1024):
    """A multipart body as a generator, so the client sends it chunked with no Content-Length."""
    parts = []
    for name, filename, data in fields_files:
        parts.append(f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
                     "Content-Type: application/octet-stream\r\n\r\n".encode() + data + b"\r\n")
    parts.append(f"--{BOUNDARY}--\r\n".encode())
    body = b"".join(parts)

    def gen():
        for i in range(0, len(body), chunk):
            yield body[i:i + chunk]
    return gen()


CHUNKED = {"Content-Type": f"multipart/form-data; boundary={BOUNDARY}"}
OVER = core.MAX_ZIP_UPLOAD_BYTES + 1024 * 1024


@pytest.mark.parametrize("path,files", [
    ("/compile", [("file", "big.zip", b"x" * OVER)]),
    ("/convert", [("file", "big.zip", b"x" * OVER)]),
    ("/diff", [("old", "a.zip", b"x" * OVER), ("new", "b.zip", b"y" * 1024)]),
])
def test_declared_length_over_cap_is_refused(client, path, files):
    """With a Content-Length (the usual browser upload) the request is refused before the body is read."""
    r = client.post(path, files={n: (f, io.BytesIO(d), "application/octet-stream") for n, f, d in files})
    assert r.status_code == 400
    assert "too large" in r.json()["detail"].lower()


@pytest.mark.parametrize("path,files", [
    ("/compile", [("file", "big.zip", b"x" * OVER)]),
    ("/convert", [("file", "big.zip", b"x" * OVER)]),
    ("/diff", [("old", "a.zip", b"x" * OVER), ("new", "b.zip", b"y" * 1024)]),
])
def test_chunked_upload_over_cap_is_refused_while_reading(client, path, files):
    """No Content-Length: the early-out cannot see the size, so the capped reader has to stop it."""
    r = client.post(path, content=_multipart(files), headers=CHUNKED)
    assert r.status_code == 400
    assert "too large" in r.json()["detail"].lower()


@pytest.fixture()
def bytes_read(monkeypatch):
    """Total bytes the handlers pull out of an UploadFile; the old code read the whole file before checking."""
    from starlette.datastructures import UploadFile
    real = UploadFile.read
    seen = {"n": 0}

    async def counting(self, size=-1):
        data = await real(self, size)
        seen["n"] += len(data)
        return data

    monkeypatch.setattr(UploadFile, "read", counting)
    return seen


@pytest.mark.parametrize("path,files", [
    ("/compile", [("file", "big.zip", b"x" * (3 * OVER))]),
    ("/convert", [("file", "big.zip", b"x" * (3 * OVER))]),
])
def test_oversized_upload_is_never_fully_read(client, bytes_read, path, files):
    r = client.post(path, content=_multipart(files), headers=CHUNKED)
    assert r.status_code == 400
    assert bytes_read["n"] <= core.MAX_ZIP_UPLOAD_BYTES + 1024 * 1024, bytes_read

    bytes_read["n"] = 0
    r = client.post(path, files={n: (f, io.BytesIO(d), "application/octet-stream") for n, f, d in files})
    assert r.status_code == 400
    assert bytes_read["n"] == 0, "declared length over the cap must be refused before any read"


def test_small_upload_still_reaches_validation(client):
    """Under the cap the file is read and validated as before (a .txt is refused for its type, not its size)."""
    r = client.post("/compile", files={"file": ("a.txt", io.BytesIO(b"hello"), "text/plain")})
    assert r.status_code == 400
    assert "too large" not in r.json()["detail"].lower()


JSON_ROUTES = ["/feedback", "/lifecycle/trial", "/lifecycle/deadline", "/revision-review/free-claim",
               "/paper-review/invoice", "/paper-review/redeem-session"]


@pytest.mark.parametrize("path", JSON_ROUTES)
def test_oversized_json_is_refused_as_invalid(client, path):
    body = b'{"email":"a@b.co","pad":"' + b"x" * (32 * 1024) + b'"}'
    r = client.post(path, content=body, headers={"Content-Type": "application/json"})
    assert r.status_code == 400


@pytest.mark.parametrize("path", JSON_ROUTES)
def test_oversized_chunked_json_is_refused(client, path):
    def gen():
        yield b'{"email":"a@b.co","pad":"'
        for _ in range(64):
            yield b"x" * 1024
        yield b'"}'
    r = client.post(path, content=gen(), headers={"Content-Type": "application/json"})
    assert r.status_code == 400


@pytest.mark.parametrize("path", ["/lifecycle/trial", "/paper-review/invoice", "/paper-review/redeem-session"])
@pytest.mark.parametrize("body", [b"[1,2]", b'"text"', b"not json"])
def test_non_object_json_is_a_400_not_a_500(client, path, body):
    r = client.post(path, content=body, headers={"Content-Type": "application/json"})
    assert r.status_code == 400
