from pathlib import Path

import pytest


def pytest_configure(config):
    config.addinivalue_line("markers", "real_stores: inspects the app's own store objects without writing to them")


@pytest.fixture
def fixtures_dir() -> Path:
    return Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def _isolate_usage_ledger(monkeypatch):
    """Keep `.local()` pipeline tests out of the production cost ledger.

    app.usage_ledger_dict is a real store (Dict plus durable Volume), and the pipeline tests
    stub the job/token dicts but not this one, so every run used to write
    zero-token records into paper-review-usage-ledger and made real per-job
    Anthropic cost look like $0.00 in the profit view.
    """
    try:
        import app as backend_app
    except Exception:
        return
    monkeypatch.setattr(backend_app, "usage_ledger_dict", {})
    monkeypatch.setattr(backend_app, "preview_counts_dict", {})


class MemDict(dict):
    """In-memory stand-in for the modal.Dict calls app.py makes, including `.aio`."""

    @staticmethod
    def _method(fn):
        async def aio(*a, **k):
            return fn(*a, **k)

        def call(*a, **k):
            return fn(*a, **k)
        call.aio = aio
        return call

    def __init__(self):
        super().__init__()

        def put(key, value, *, skip_if_exists=False):
            if skip_if_exists and key in self:
                return False
            self[key] = value
            return True
        self.put = self._method(put)
        self.get = self._method(super().get)
        self.pop = self._method(super().pop)


@pytest.fixture(autouse=True)
def _isolate_paid_job_stores(monkeypatch, request):
    """Keep tests out of the live purchase, job and claim stores.

    A pipeline test that patched the jobs but not the claims wrote "reissue:tok-..." keys into the live
    claims store (2026-12-21). A test may still set its own fakes on top of these. `real_stores` marks a test that
    inspects the store objects themselves and never writes to them.
    """
    if request.node.get_closest_marker("real_stores"):
        return
    try:
        import app as backend_app
    except Exception:
        return
    for name in ("paper_tokens_dict", "paper_token_index_dict", "paper_jobs_dict", "paper_token_claims_dict"):
        monkeypatch.setattr(backend_app, name, MemDict())


class MemVolume:
    """In-memory stand-in for the modal.Volume calls DurableDict makes."""

    class _Entry:
        def __init__(self, path):
            self.path = path

    class _Batch:
        def __init__(self, files):
            self._files = files

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def put_file(self, fileobj, path):
            self._files[path] = fileobj.read()

    def __init__(self):
        self.files = {}

    def read_file(self, path):
        if path not in self.files:
            raise FileNotFoundError(path)
        yield self.files[path]

    def listdir(self, prefix):
        return [self._Entry(p) for p in sorted(self.files) if p.startswith(prefix + "/")]

    def remove_file(self, path):
        if path not in self.files:
            raise FileNotFoundError(path)
        del self.files[path]

    def batch_upload(self, force=False):
        return self._Batch(self.files)


@pytest.fixture(autouse=True)
def _isolate_durable_volume(monkeypatch):
    """Keep tests off the production paper-review-durable Volume: give each
    DurableDict store in app.py an in-memory volume. Tests that swap a whole
    store for a fake dict are unaffected."""
    try:
        import app as backend_app
    except Exception:
        return
    for name in ("paper_tokens_dict", "lifecycle_optout_dict", "referral_dict",
                 "customer_lifecycle_dict", "usage_ledger_dict", "feedback_dict"):
        store = getattr(backend_app, name, None)
        if hasattr(store, "_volume"):
            monkeypatch.setattr(store, "_volume", MemVolume())
    # Stores built per call (_buddy_claims) read the module's volume.
    monkeypatch.setattr(backend_app, "durable_volume", MemVolume())
