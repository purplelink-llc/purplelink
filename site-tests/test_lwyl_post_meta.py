"""video/lwyl-daily/post_meta.py: posts only to the pinned Lift While You Lose Page and Instagram account, always with
Meta's AI label, and blocks (exit 2) without a config or on any identity mismatch. Meta is faked; nothing is sent."""
import importlib.util, json, sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("lwyl_post_meta", ROOT / "video" / "lwyl-daily" / "post_meta.py")
pm = importlib.util.module_from_spec(spec); sys.modules["lwyl_post_meta"] = pm; spec.loader.exec_module(pm)

PIN = {"page_id": "111", "page_name": "Lift While You Lose", "ig_user_id": "222", "ig_username": "liftwhileyoulose", "token": "T"}


class FakeMeta:
    def __init__(self, page="Lift While You Lose", user="liftwhileyoulose"):
        self.page, self.user, self.calls = page, user, []

    def __call__(self, method, url, token, data=None, body=None, headers=None, timeout=60):
        self.calls.append((method, url, dict(data or {})))
        if url.endswith("/111?fields=name"):
            return {"name": self.page}
        if url.endswith("/222?fields=username"):
            return {"username": self.user}
        if url.endswith("/222/media"):
            return {"id": "C1"}
        if "ig-api-upload" in url or url == "https://up.example/x":
            return {"success": True}
        if "fields=status_code" in url:
            return {"status_code": "FINISHED"}
        if url.endswith("/media_publish"):
            return {"id": "M1"}
        if url.endswith("/111/video_reels") and (data or {}).get("upload_phase") == "start":
            return {"video_id": "V1", "upload_url": "https://up.example/x"}
        if url.endswith("/111/video_reels"):
            return {"success": True}
        return {"error": f"unexpected {url}"}


@pytest.fixture
def setup(tmp_path, monkeypatch):
    cfg = tmp_path / "meta-page.json"
    cfg.write_text(json.dumps(PIN))
    monkeypatch.setattr(pm, "CONFIG", cfg)
    mp4 = tmp_path / "v.mp4"; mp4.write_bytes(b"0" * 100)
    cap = tmp_path / "c.txt"; cap.write_text("Education, not medical advice.")
    return cfg, mp4, cap


def run(monkeypatch, fake, mp4, cap, *extra):
    monkeypatch.setattr(pm, "_call", fake)
    return pm.main(["--mp4", str(mp4), "--caption-file", str(cap), *extra])


def test_posts_both_with_the_ai_label(setup, monkeypatch):
    _, mp4, cap = setup
    fake = FakeMeta()
    assert run(monkeypatch, fake, mp4, cap) == 0
    ig = [d for m, u, d in fake.calls if u.endswith("/222/media")][0]
    fb = [d for m, u, d in fake.calls if u.endswith("/111/video_reels") and d.get("upload_phase") == "finish"][0]
    assert ig["is_ai_generated"] == "true" and ig["media_type"] == "REELS"
    assert fb["is_ai_generated"] == "true"


def test_no_config_blocks(setup, monkeypatch, tmp_path):
    cfg, mp4, cap = setup
    cfg.unlink()
    fake = FakeMeta()
    assert run(monkeypatch, fake, mp4, cap) == 2
    assert not any(m == "POST" for m, _, _ in fake.calls)


@pytest.mark.parametrize("page,user", [("RubbleFront", "liftwhileyoulose"), ("Lift While You Lose", "rubblefront_game")])
def test_wrong_account_blocks_and_posts_nothing_there(setup, monkeypatch, page, user):
    _, mp4, cap = setup
    fake = FakeMeta(page=page, user=user)
    assert run(monkeypatch, fake, mp4, cap) == 2


def test_dry_run_sends_nothing(setup, monkeypatch):
    _, mp4, cap = setup
    fake = FakeMeta()
    assert run(monkeypatch, fake, mp4, cap, "--dry-run") == 0
    assert not any(m == "POST" for m, _, _ in fake.calls)


def test_brand_and_config_are_lwyl_not_rubblefront():
    assert pm.BRAND == "liftwhileyoulose"
    assert pm.CONFIG == Path.home() / ".purplelink" / "lwyl" / "meta-page.json"
