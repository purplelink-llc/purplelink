"""Rate-limit and preview-counter Dict calls run off the event loop.

modal.Dict's plain get/set block for a network round trip. The free endpoints are async handlers, so before this
change every rate check (a get and a set per counter) and the preview counter (a get, a set and a Volume write) froze
the container's event loop: one slow Dict call stalled every other request in flight. Production logged Modal's
AsyncUsageWarning at durable_dict.py:87/102/124 and core.check_limits_and_increment.
"""
import ast
import asyncio
import pathlib
import time

import httpx
import pytest

pytest.importorskip("fastapi")

APP = pathlib.Path(__file__).resolve().parents[1] / "app.py"
SYNC_FORMS = {"_enforce_rate_limit", "_buddy_ip_ok", "_count_preview", "check_limits_and_increment",
              "check_and_increment"}


def _sync_calls_in_async_handlers():
    found = []

    def walk(node, fn):
        for child in ast.iter_child_nodes(node):
            scope = child if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)) else fn
            if isinstance(child, ast.Call) and isinstance(fn, ast.AsyncFunctionDef):
                f = child.func
                name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None
                if name in SYNC_FORMS:
                    found.append(f"{fn.name}:{child.lineno}:{name}")
            walk(child, scope)

    walk(ast.parse(APP.read_text()), None)
    return found


def test_no_async_handler_calls_a_blocking_rate_or_counter_form():
    assert _sync_calls_in_async_handlers() == []


DELAY = 0.1


class SlowDict(dict):
    """A dict whose get and set block like a modal.Dict round trip."""

    def get(self, key, default=None):
        time.sleep(DELAY)
        return super().get(key, default)

    def __setitem__(self, key, value):
        time.sleep(DELAY)
        super().__setitem__(key, value)


BROWSER_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) "
              "Version/18.1 Safari/605.1.15")


async def overlapping_previews(backend_app, n: int):
    """n preview POSTs at once (non-PDF bodies: rate checks, then a 400, then the counter), and a CORS preflight sent
    while they run. Returns (wall seconds, preflight seconds, responses)."""
    app = backend_app.web.local()
    transport = httpx.ASGITransport(app=app, client=("203.0.113.7", 1234))
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as http:
        async def post():
            # A browser UA: the counter skips HTTP libraries such as httpx's default UA (test_preview_count_bots.py).
            r = await http.post("/paper-review/preview", files={"file": ("x.pdf", b"not a pdf", "application/pdf")},
                                headers={"user-agent": BROWSER_UA})
            return r.status_code, r.json()

        t0 = time.perf_counter()
        due = t0 + 0.5  # inside the posts' Dict time, fixed before any task runs

        async def preflight():
            # Timed from when it was due to go out, so time spent waiting for a blocked loop counts (the task itself
            # may not even start until the loop is free).
            await asyncio.sleep(max(0.0, due - time.perf_counter()))
            await http.options("/paper-review/preview", headers={
                "Origin": "https://purplelink.llc", "Access-Control-Request-Method": "POST"})
            return time.perf_counter() - due

        *responses, preflight_s = await asyncio.gather(*(post() for _ in range(n)), preflight())
        return time.perf_counter() - t0, preflight_s, responses


@pytest.fixture
def slow_app(monkeypatch):
    import app as backend_app
    monkeypatch.setattr(backend_app, "rate_dict", SlowDict())
    monkeypatch.setattr(backend_app, "preview_counts_dict", SlowDict())
    monkeypatch.setattr(backend_app, "PREVIEW_HOURLY_LIMIT", 100)
    monkeypatch.setattr(backend_app, "PREVIEW_DAILY_LIMIT", 100)
    return backend_app


def test_overlapping_requests_do_not_stall_the_loop_and_counts_stay_exact(slow_app):
    n = 4
    wall, preflight_s, responses = asyncio.run(overlapping_previews(slow_app, n))
    # Each request makes 3 gets + 3 sets on the rate counters and 1 get + 1 set on the counter: 0.8 s of Dict time.
    # With the calls on the loop the preflight waited for all of it (about n * 0.8 s); now it answers at once.
    assert preflight_s < 0.3, preflight_s
    assert len({repr(r) for r in responses}) == 1 and responses[0][0] == 400
    # The rate checks still run one at a time, so no increment is lost.
    assert sorted(slow_app.rate_dict.values()) == [n, n, n]
    assert sum(slow_app.preview_counts_dict.values()) == n
