"""Affiliate line on the daily how-to tutorial (scripts/howto_affiliate.py, scripts/howto-publish.py).

Off by default, fail closed without the YouTube tracking codes, never a non-approved program, never the site's
Amazon tag, a disclosure in the first two lines whenever a link is present, and never anything on the Short."""
import copy
import importlib.util
import json
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import howto_affiliate as A  # noqa: E402
from digest import affiliates as aff  # noqa: E402  (howto_affiliate put backend/ on the path)

_spec = importlib.util.spec_from_file_location("howto_publish_aff", ROOT / "scripts" / "howto-publish.py")
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)
_gspec = importlib.util.spec_from_file_location("gate_aff", ROOT / "scripts" / "howto_gate.py")
G = importlib.util.module_from_spec(_gspec)
_gspec.loader.exec_module(G)

REAL = A.load_config()
TRACK = {"amazon_tag": "ytexample-21", "impact_subid": "youtube", "cj_sid": "youtube"}  # test values, not real IDs
SB = {
    "id": "howto-demo-slug", "app": "legroom", "page": "https://purplelink.llc/legroom/",
    "scenes": [
        {"type": "hook", "title": "Disk full on Mac?", "sub": "Here is why."},
        {"type": "cause", "text": "Caches pile up."},
        {"type": "steps", "lines": ["$ du -sh ~/Library/Caches"]},
        {"type": "app", "name": "Legroom", "line": "Shows what takes the space."},
    ],
    "sources": ["https://example.org/a"],
}
AFF_HOSTS = ("amazon.com", "setapp.sjv.io", "tkqlhce.com", "kqzyfj.com", "parallels.com")


def cfg(**tracking):
    c = copy.deepcopy(REAL)
    c["tracking"] = {**c["tracking"], **tracking}
    return c


@pytest.fixture
def on(tmp_path):
    f = tmp_path / "AFFILIATE_ON"
    f.write_text("")
    return f


def sb_with(key, app="legroom"):
    s = copy.deepcopy(SB)
    s["app"] = app
    if key:
        s["affiliate"] = key
    return s


# matching

def test_explicit_map(on):
    want = {"windows-on-mac": "parallels", "external-ssd": "amazon", "usb-c-hub": "amazon",
            "mechanical-keyboard": "amazon", "istat-menus": "setapp"}
    for key, program in want.items():
        got = A.line_for(sb_with(key), cfg(**TRACK), on)
        assert got and got["program"] == program and got["offer"] == key


def test_no_match_is_the_default(on):
    assert A.line_for(sb_with(None), cfg(**TRACK), on) is None
    for app in ("moderntex", "legroom", "panely", "keyfeel", "batterymeter"):
        assert A.line_for(sb_with(None, app), cfg(**TRACK), on) is None


def test_unknown_key_gives_nothing_and_the_gate_rejects_it(on):
    assert A.line_for(sb_with("vpn-for-wifi"), cfg(**TRACK), on) is None
    good = json.loads((ROOT / "video" / "storyboards" / "howto" / "latexmk-command-not-found.json").read_text())
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "sb.json"
        p.write_text(json.dumps({**good, "affiliate": "vpn-for-wifi"}))
        assert any("affiliate" in e for e in G.check(p, offline=True, rebuild=True))
        p.write_text(json.dumps({**good, "affiliate": "external-ssd"}))
        assert not any("affiliate" in e for e in G.check(p, offline=True, rebuild=True))


def test_by_app_map_is_used(on):
    c = cfg(**TRACK)
    c["by_app"] = {"panely": "usb-c-hub"}
    assert A.line_for(sb_with(None, "panely"), c, on)["offer"] == "usb-c-hub"


def test_offer_never_competes_with_our_own_app(on):
    assert A.line_for(sb_with("istat-menus", "batterymeter"), cfg(**TRACK), on) is None


# programs

def test_every_offer_names_a_live_approved_program():
    for key, offer in REAL["offers"].items():
        p = A._program(offer["program"])
        assert p is not None and p.status == "approved", key


def test_rejected_or_applied_programs_never_link(on):
    for pid in ("1password", "proton", "pcloud", "updf", "raycast"):
        c = cfg(**TRACK)
        c["offers"]["x"] = {"program": pid, "url": "https://example.com/", "text": "x"}
        assert A.line_for(sb_with("x"), c, on) is None, pid
    demoted = tuple(aff.Program(**{**p.__dict__, "status": "rejected"}) if p.id == "amazon" else p
                    for p in aff.REGISTRY)
    assert A.line_for(sb_with("external-ssd"), cfg(**TRACK), on, demoted) is None


def test_network_without_youtube_subid_never_links(on):
    c = cfg(**TRACK)
    c["offers"]["edit"] = {"program": "wordvice", "url": "https://wordvice.com/", "text": "x"}
    assert A.line_for(sb_with("edit"), c, on) is None


# tracking codes

def test_fail_closed_without_youtube_ids(on):
    assert all(v == "" for k, v in REAL["tracking"].items() if k != "TODO")  # repo ships unset
    for key in REAL["offers"]:
        assert A.line_for(sb_with(key), REAL, on) is None, key


def test_never_falls_back_to_the_site_amazon_tag(on):
    site = next(p.tag for p in aff.REGISTRY if p.id == "amazon")
    assert A.line_for(sb_with("external-ssd"), cfg(amazon_tag=site), on) is None
    assert A.line_for(sb_with("external-ssd"), cfg(amazon_tag="TODO"), on) is None
    got = A.line_for(sb_with("external-ssd"), cfg(**TRACK), on)
    assert site not in got["url"] and "tag=ytexample-21" in got["url"]


def test_subids_are_added_per_network(on):
    assert A.line_for(sb_with("istat-menus"), cfg(**TRACK), on)["url"].endswith("/5114?subId1=youtube")
    pl = A.line_for(sb_with("windows-on-mac"), cfg(**TRACK), on)["url"]
    assert pl.startswith("https://www.tkqlhce.com/click-101903253-15733336?sid=youtube&url=https%3A%2F%2F")
    assert A.line_for(sb_with("istat-menus"), cfg(**{**TRACK, "impact_subid": ""}), on) is None
    assert A.line_for(sb_with("windows-on-mac"), cfg(**{**TRACK, "cj_sid": ""}), on) is None


# switch

def test_off_by_default(tmp_path):
    assert not A.switched_on(tmp_path / "AFFILIATE_ON")
    for key in REAL["offers"]:
        assert A.line_for(sb_with(key), cfg(**TRACK), tmp_path / "AFFILIATE_ON") is None
    assert A.SWITCH == Path.home() / ".purplelink" / "howto" / "AFFILIATE_ON"


# descriptions

def _descs(monkeypatch, affiliate, arm="A"):
    monkeypatch.setattr(H, "trend_tags", lambda sb, short: "#macos")
    return H.descriptions(SB, "https://youtu.be/abcdefghijk", arm, None, affiliate)


@pytest.mark.parametrize("arm", ["A", "B"])
@pytest.mark.parametrize("key", ["external-ssd", "windows-on-mac", "istat-menus"])
def test_disclosure_above_the_fold_and_own_link_first(monkeypatch, on, arm, key):
    a = A.line_for(sb_with(key), cfg(**TRACK), on)
    long_d, _ = _descs(monkeypatch, a, arm)
    top = "\n".join(long_d.splitlines()[:2])
    assert "Disclosure:" in top and "affiliate link" in top
    if a["program"] == "amazon":
        assert "As an Amazon Associate I earn from qualifying purchases" in top
    assert long_d.count("(paid link)") == 2  # once in the disclosure, once on the line itself
    assert long_d.index("purplelink.llc/legroom/") < long_d.index(a["url"])
    assert long_d.count(a["url"]) == 1


def test_no_disclosure_without_a_link(monkeypatch):
    long_d, _ = _descs(monkeypatch, None)
    assert "Disclosure" not in long_d and "(paid link)" not in long_d


def test_shorts_never_get_links(monkeypatch, on):
    for key in REAL["offers"]:
        a = A.line_for(sb_with(key), cfg(**TRACK), on)
        _, short_d = _descs(monkeypatch, a)
        assert "(paid link)" not in short_d and "Disclosure" not in short_d and "Amazon" not in short_d
        assert not any(h in short_d for h in AFF_HOSTS), key
