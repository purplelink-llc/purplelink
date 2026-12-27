"""A declared query parameter is read correctly, and at a steady cost each, when a request carries many others."""
import time

from fastapi import FastAPI
from fastapi.testclient import TestClient

api = FastAPI()


@api.get("/s")
async def _status(token: str = ""):
    return {"token": token}


def _best(client, n):
    url = "/s?token=t&" + "&".join(f"k{i}=1" for i in range(n))
    times = []
    for _ in range(5):
        start = time.perf_counter()
        r = client.get(url)
        times.append(time.perf_counter() - start)
        assert r.json() == {"token": "t"}
    return min(times)


def test_time_grows_in_line_with_the_parameter_count():
    client = TestClient(api)
    _best(client, 10)
    # Eight times the parameters should take about eight times as long; 25 leaves room for a busy machine.
    assert _best(client, 8000) < 25 * _best(client, 1000)
