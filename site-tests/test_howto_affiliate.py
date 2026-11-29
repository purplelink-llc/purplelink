"""Affiliate line on the daily how-to tutorial (scripts/howto_affiliate.py, scripts/howto-publish.py).

Off by default, fail closed without the YouTube tracking codes, never a non-approved program, never the site's
Amazon tag, a disclosure in the first two lines whenever a link is present, and never anything on the Short."""
import copy
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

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


def sb_with(key, app="legroom"):
    s = copy.deepcopy(SB)
    s["app"] = app
    if key:
        s["affiliate"] = key
    return s


class HowtoAffiliate(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.on = self.tmp / "AFFILIATE_ON"
        self.on.write_text("")
        self._tags = H.trend_tags
        H.trend_tags = lambda sb, short: "#macos"

    def tearDown(self):
        H.trend_tags = self._tags
        self._tmp.cleanup()

    def descs(self, affiliate, arm="A"):
        return H.descriptions(SB, "https://youtu.be/abcdefghijk", arm, None, affiliate)

    # matching

    def test_explicit_map(self):
        want = {"windows-on-mac": "parallels", "external-ssd": "amazon", "usb-c-hub": "amazon",
                "mechanical-keyboard": "amazon", "istat-menus": "setapp"}
        self.assertEqual(set(want), set(REAL["offers"]))
        for key, program in want.items():
            got = A.line_for(sb_with(key), cfg(**TRACK), self.on)
            self.assertTrue(got, key)
            self.assertEqual((got["program"], got["offer"]), (program, key))

    def test_no_match_is_the_default(self):
        self.assertIsNone(A.line_for(sb_with(None), cfg(**TRACK), self.on))
        for app in ("moderntex", "legroom", "panely", "keyfeel", "batterymeter"):
            self.assertIsNone(A.line_for(sb_with(None, app), cfg(**TRACK), self.on), app)

    def test_unknown_key_gives_nothing_and_the_gate_rejects_it(self):
        self.assertIsNone(A.line_for(sb_with("vpn-for-wifi"), cfg(**TRACK), self.on))
        good = json.loads((ROOT / "video" / "storyboards" / "howto" / "latexmk-command-not-found.json").read_text())
        p = self.tmp / "sb.json"
        p.write_text(json.dumps({**good, "affiliate": "vpn-for-wifi"}))
        self.assertTrue(any("affiliate" in e for e in G.check(p, offline=True, rebuild=True)))
        p.write_text(json.dumps({**good, "affiliate": ["external-ssd"]}))
        self.assertTrue(any("affiliate" in e for e in G.check(p, offline=True, rebuild=True)))
        p.write_text(json.dumps({**good, "affiliate": "external-ssd"}))
        self.assertFalse(any("affiliate" in e for e in G.check(p, offline=True, rebuild=True)))

    def test_by_app_map_is_used(self):
        c = cfg(**TRACK)
        c["by_app"] = {"panely": "usb-c-hub"}
        self.assertEqual(A.line_for(sb_with(None, "panely"), c, self.on)["offer"], "usb-c-hub")

    def test_offer_never_competes_with_our_own_app(self):
        self.assertIsNone(A.line_for(sb_with("istat-menus", "batterymeter"), cfg(**TRACK), self.on))

    # programs

    def test_every_offer_names_a_live_approved_program(self):
        for key, offer in REAL["offers"].items():
            p = A._program(offer["program"])
            self.assertTrue(p is not None and p.status == "approved", key)

    def test_rejected_or_applied_programs_never_link(self):
        for pid in ("1password", "proton", "pcloud", "updf", "raycast"):
            c = cfg(**TRACK)
            c["offers"]["x"] = {"program": pid, "url": "https://example.com/", "text": "x"}
            self.assertIsNone(A.line_for(sb_with("x"), c, self.on), pid)
        demoted = tuple(aff.Program(**{**p.__dict__, "status": "rejected"}) if p.id == "amazon" else p
                        for p in aff.REGISTRY)
        self.assertIsNone(A.line_for(sb_with("external-ssd"), cfg(**TRACK), self.on, demoted))

    def test_network_without_youtube_subid_never_links(self):
        c = cfg(**TRACK)
        c["offers"]["edit"] = {"program": "wordvice", "url": "https://wordvice.com/", "text": "x"}
        self.assertIsNone(A.line_for(sb_with("edit"), c, self.on))

    # tracking codes

    def test_fail_closed_without_youtube_ids(self):
        blank = json.loads(json.dumps(REAL))
        blank["tracking"] = {k: ("" if k != "TODO" else v) for k, v in REAL["tracking"].items()}
        for key in blank["offers"]:
            self.assertIsNone(A.line_for(sb_with(key), blank, self.on), key)

    def test_shipped_codes_are_valid_and_youtube_only(self):
        t = REAL["tracking"]
        site = next(p.tag for p in aff.REGISTRY if p.id == "amazon")
        self.assertNotEqual(t["amazon_tag"], site)
        self.assertTrue(t["amazon_tag"] == "" or A._AMAZON_TAG.match(t["amazon_tag"]))
        for k in ("impact_subid", "cj_sid"):
            self.assertTrue(t[k] == "" or A._SUBID.match(t[k]), k)

    def test_never_falls_back_to_the_site_amazon_tag(self):
        site = next(p.tag for p in aff.REGISTRY if p.id == "amazon")
        self.assertIsNone(A.line_for(sb_with("external-ssd"), cfg(amazon_tag=site), self.on))
        self.assertIsNone(A.line_for(sb_with("external-ssd"), cfg(amazon_tag="TODO"), self.on))
        got = A.line_for(sb_with("external-ssd"), cfg(**TRACK), self.on)
        self.assertNotIn(site, got["url"])
        self.assertIn("tag=ytexample-21", got["url"])

    def test_subids_are_added_per_network(self):
        self.assertTrue(A.line_for(sb_with("istat-menus"), cfg(**TRACK), self.on)["url"].endswith("/5114?subId1=youtube"))
        pl = A.line_for(sb_with("windows-on-mac"), cfg(**{**TRACK, "cj_pid": ""}), self.on)["url"]
        self.assertTrue(pl.startswith("https://www.tkqlhce.com/click-101903253-15733336?sid=youtube&url=https%3A%2F%2F"))
        self.assertIsNone(A.line_for(sb_with("istat-menus"), cfg(**{**TRACK, "impact_subid": ""}), self.on))
        self.assertIsNone(A.line_for(sb_with("windows-on-mac"), cfg(**{**TRACK, "cj_sid": ""}), self.on))

    def test_cj_youtube_property_replaces_site_pid(self):
        pl = A.line_for(sb_with("windows-on-mac"), cfg(**{**TRACK, "cj_pid": "12345678"}), self.on)["url"]
        self.assertTrue(pl.startswith("https://www.tkqlhce.com/click-12345678-15733336?sid=youtube&url=https%3A%2F%2F"))
        self.assertNotIn("101903253", pl)
        for bad in ("abc", "12", "1234567890123", "123 45"):
            self.assertIsNone(A.line_for(sb_with("windows-on-mac"), cfg(**{**TRACK, "cj_pid": bad}), self.on), bad)

    def test_shipped_cj_pid_is_not_the_site_pid(self):
        pid = REAL["tracking"].get("cj_pid", "")
        if pid:
            self.assertRegex(pid, r"^\d{5,12}$")
            self.assertNotEqual(pid, "101903253")

    # switch

    def test_off_by_default(self):
        off = self.tmp / "missing" / "AFFILIATE_ON"
        self.assertFalse(A.switched_on(off))
        for key in REAL["offers"]:
            self.assertIsNone(A.line_for(sb_with(key), cfg(**TRACK), off), key)
        self.assertEqual(A.SWITCH, Path.home() / ".purplelink" / "howto" / "AFFILIATE_ON")

    # descriptions

    def test_disclosure_above_the_fold_and_own_link_first(self):
        for arm in ("A", "B"):
            for key in ("external-ssd", "windows-on-mac", "istat-menus"):
                with self.subTest(arm=arm, key=key):
                    a = A.line_for(sb_with(key), cfg(**TRACK), self.on)
                    long_d, _ = self.descs(a, arm)
                    top = "\n".join(long_d.splitlines()[:2])
                    self.assertIn("Disclosure:", top)
                    self.assertIn("affiliate link", top)
                    if a["program"] == "amazon":
                        self.assertIn("As an Amazon Associate I earn from qualifying purchases", top)
                    self.assertEqual(long_d.count("(paid link)"), 2)  # the disclosure and the line itself
                    self.assertLess(long_d.index("purplelink.llc/legroom/"), long_d.index(a["url"]))
                    self.assertEqual(long_d.count(a["url"]), 1)

    def test_no_disclosure_without_a_link(self):
        long_d, _ = self.descs(None)
        self.assertNotIn("Disclosure", long_d)
        self.assertNotIn("(paid link)", long_d)

    def test_shorts_never_get_links(self):
        for key in REAL["offers"]:
            a = A.line_for(sb_with(key), cfg(**TRACK), self.on)
            self.assertTrue(a, key)
            _, short_d = self.descs(a)
            for bad in ("(paid link)", "Disclosure", "Amazon", *AFF_HOSTS):
                self.assertNotIn(bad, short_d, key)


if __name__ == "__main__":
    unittest.main()
