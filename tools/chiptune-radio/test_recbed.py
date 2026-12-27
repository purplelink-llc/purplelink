"""The recorded ambience beds, with made-up recordings in a temporary folder (the real ones are not in the repository)."""
import hashlib
import json
from pathlib import Path
import wave

import numpy as np
import pytest

import longform as lf
import recbed
import themes

SR = recbed.SR


def _write(path, seconds, seed, level=0.1):
    x = (np.random.default_rng(seed).normal(0, level, (int(seconds * SR), 2)).clip(-1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(x.tobytes())
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def recordings(tmp_path, monkeypatch):
    keys = [l.recording for l in themes.get("keeper").recorded]
    recs = {k: {"file": k + ".wav", "sha256": _write(tmp_path / (k + ".wav"), 100, i), "highpass": 45, "regions": [[1, 50], [55, 99]]} for i, k in enumerate(keys)}
    manifest = tmp_path / "recordings.json"
    manifest.write_text(json.dumps({"recordings": recs}))
    monkeypatch.setattr(recbed, "MANIFEST", manifest)
    monkeypatch.setenv(recbed.ENV, str(tmp_path))
    return tmp_path


def test_the_committed_manifest_names_every_layer_and_no_local_path():
    recs = json.loads(recbed.MANIFEST.read_text())["recordings"]
    for layer in themes.get("keeper").recorded + themes.get("traveler").recorded:
        e = recs[layer.recording]
        assert len(e["sha256"]) == 64 and not e["file"].startswith(("/", "~")) and e["regions"]
        assert all(b - a >= layer.window[0] + layer.xfade for a, b in e["regions"])
    assert "/Users/" not in recbed.MANIFEST.read_text() and "/Volumes/" not in recbed.MANIFEST.read_text()


def test_a_missing_or_changed_recording_stops_the_render(recordings, monkeypatch):
    (recordings / "campfire.wav").write_bytes((recordings / "fire-close.wav").read_bytes())
    with pytest.raises(recbed.RecordingError, match="sha256"):
        recbed.locate("campfire")
    (recordings / "campfire.wav").unlink()
    with pytest.raises(recbed.RecordingError, match="not in"):
        recbed.Bed(themes.get("keeper").recorded)
    monkeypatch.delenv(recbed.ENV)
    with pytest.raises(recbed.RecordingError, match="set HEARTHSIDE_RECORDINGS"):
        recbed.locate("fire-close")


def _track(seed=3, lull=False):
    audio = np.random.default_rng(1).normal(0, 0.1, (2, 100 * SR)).astype(np.float32)
    return recbed.Track(audio, [[1, 50], [55, 99]], recbed.Layer("x", -20.0, (8.0, 16.0), 2.0, lull), seed, 1.0)


@pytest.mark.parametrize("lull", [False, True])
def test_windows_stay_inside_the_regions_and_nothing_returns_before_the_rest_is_heard(lull):
    t = _track(lull=lull)
    t._extend(600 * SR)
    for _, src, n, _r in t.plan:
        assert any(a <= src and src + n <= b for a, b in ((SR, 50 * SR), (55 * SR, 99 * SR)))
    for r in range(t.round):
        spans = sorted((s, s + n) for _, s, n, k in t.plan if k == r)
        assert all(spans[i + 1][0] >= spans[i][1] - t.x for i in range(len(spans) - 1))
    for (_, s, n, _a), (_, s2, n2, _b) in zip(t.plan, t.plan[1:]):
        assert min(s + n, s2 + n2) - max(s, s2) <= 0                         # never the material just played
    assert t.first_repeat(600) > 60 and len({n for _, _, n, _r in t.plan}) > 3


def test_the_shuffle_is_the_same_in_any_block_size_and_the_crossfades_hold_the_level():
    a, b = _track(), _track()
    whole = a.block(0, 90 * SR)
    parts = np.concatenate([b.block(p * SR, min(7, 90 - p) * SR) for p in range(0, 90, 7)], axis=1)
    assert np.array_equal(whole, parts)
    rms = np.sqrt((whole[:, SR:89 * SR] ** 2).reshape(2, 88, SR).mean(axis=(0, 2)))
    assert rms.min() > 0.09 and rms.max() < 0.115
    assert not np.array_equal(whole, _track(seed=4).block(0, 90 * SR))


def test_the_keeper_mix_puts_the_music_under_the_recordings_and_limits_the_peaks(recordings, tmp_path, monkeypatch):
    monkeypatch.setattr(lf.ambience, "Bed", lambda *a, **k: pytest.fail("a synthesised bed was built over the recordings"))
    assert "-aac_pns" in lf.mux_cmd(tmp_path, {"input_i": -20.0}, 1.0, tmp_path / "a.mp4", oversample=True)
    assert "-aac_pns" not in lf.mux_cmd(tmp_path, {"input_i": -20.0}, 1.0, tmp_path / "a.mp4")
    th = themes.get("keeper")(seed=4, seconds=20.0, options={"bg": "code"})
    work = tmp_path / "work"
    work.mkdir()
    stats = lf.build_audio(th, lf.plan_tracks(type(th), 20.0, 4), 20.0, work, True, 1, False)
    assert [u["recording"] for u in stats["recordings"]] == [l.recording for l in th.recorded]
    assert stats["music_under_bed_db"] == 14.0 and stats["peak"] <= 10 ** (th.premaster_ceiling_db / 20) + 0.01
    assert abs(float(lf.measure_loudness(work / "audio.pcm")["input_i"]) + 19.5) < 1.0
    with pytest.raises(ValueError, match="recordings"):
        lf.build_audio(th, [], 20.0, work, False, 1, False, sound="ocean")


def test_a_dip_turns_down_only_its_own_moment():
    x = np.ones((2, 44100), np.float32)
    recbed.dip(x, 44100, 0.5, 6.0, 0.03, 0.03)
    assert abs(float(x[0, 22050]) - 10 ** (-6 / 20)) < 1e-4
    assert np.all(x[:, :int(0.43 * 44100)] == 1.0) and np.all(x[:, int(0.57 * 44100):] == 1.0)


def test_a_spike_is_turned_down_where_it_is(tmp_path):
    pcm = tmp_path / "a.pcm"
    np.full((44100, 2), 16000, "<i2").tofile(pcm)
    lf.tame_spikes(pcm, [(0.5, 0.0)], -1.5)
    x = np.fromfile(pcm, "<i2").reshape(-1, 2)
    assert abs(int(x[22050, 0]) - 16000 * 10 ** (-1.5 / 20)) < 2 and x[0, 0] == 16000 and x[-1, 1] == 16000


def test_recorded_theme_keeps_its_limiter_when_only_small_overshoots_remain(tmp_path, monkeypatch):
    """A few tenths over -2 dBTP is normal crackle after AAC: it must not pull the whole file down, and only places near -1 are turned down."""
    (tmp_path / "audio.json").write_text(json.dumps({"loudnorm": {"input_i": "-22"}, "limit_db": -2.5, "oversample_limiter": True}))
    peaks, asked, limits = [-0.5, -1.4], [], []
    monkeypatch.setattr(lf, "mux_cmd", lambda work, meas, length, part, **kw: (limits.append(kw["limit_db"]), ["true", str(part)])[1])
    monkeypatch.setattr(lf.subprocess, "run", lambda cmd, **kw: Path(cmd[-1]).write_bytes(b""))
    monkeypatch.setattr(lf, "true_peak", lambda path: peaks.pop(0))
    monkeypatch.setattr(lf, "find_spikes", lambda path, ceiling: (asked.append(ceiling), [(1.0, -0.5)])[1])
    monkeypatch.setattr(lf, "tame_spikes", lambda pcm, spikes, target: None)
    lf.mux_stage(tmp_path, 10.0, tmp_path / "out.mp4")
    assert asked == [-1.5] and limits == [-2.5, -2.5] and not peaks
