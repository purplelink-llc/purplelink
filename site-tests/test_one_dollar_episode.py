"""One Dollar daily Short: event classifier, motif choice, anti-repetition, number guards, and the poster's duplicate and
simulation guards. No network, no render, no posting (the poster's steps are stubbed)."""
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
VIDEO = REPO / "video"
EP = str(VIDEO / "src/onedollar/episode.js")


def node(expr):
    js = f"import * as m from {json.dumps(EP)}; console.log(JSON.stringify({expr}));"
    return json.loads(subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True, check=True).stdout)


def snap(date, v, c, refunds=0):
    gross = c * 100
    fees = round((c + refunds) * 33)
    return {"date": date, "visitors": v, "contributors": c, "grossCents": gross, "feesCents": fees, "netCents": gross - fees, "refunds": refunds}


def raw(s):
    return {"mode": "live", "visitors": s["visitors"], "live": {k: s[k] for k in ("contributors", "grossCents", "feesCents", "netCents", "refunds")}}


def classify(date, today, prior):
    return node(f"(() => {{ const c = m.buildContext({json.dumps(date)}, m.pickStats({json.dumps(raw(today))}), {json.dumps(prior)}); return m.classify(c); }})()")


def day(n):
    import datetime
    return (datetime.date(2026, 12, 16) + datetime.timedelta(days=n - 1)).isoformat()


@unittest.skipUnless(shutil.which("node"), "node not installed")
class Classifier(unittest.TestCase):
    def test_day_one_is_a_baseline_never_zeros(self):
        self.assertEqual(classify(day(1), snap(day(1), 2, 1), [])["id"], "first_recorded_gift")
        self.assertEqual(classify(day(1), snap(day(1), 2, 0), [])["id"], "baseline")

    def test_gift_two_is_the_first_stranger_gift_only_when_contributors_above_one(self):
        prior = [snap(day(1), 2, 1)]
        self.assertEqual(classify(day(2), snap(day(2), 5, 2), prior)["id"], "first_stranger_gift")
        self.assertEqual(classify(day(2), snap(day(2), 5, 1), prior)["id"], "ordinary")   # visitors only
        self.assertEqual(classify(day(2), snap(day(2), 2, 1), prior)["id"], "quiet")
        # a later gift is an ordinary new gift: the first stranger was already announced
        later = [snap(day(1), 2, 1), snap(day(2), 5, 2)]
        self.assertEqual(classify(day(3), snap(day(3), 6, 3), later)["id"], "new_gift")

    def test_owner_gift_after_zero_is_never_a_stranger(self):
        prior = [snap(day(1), 2, 0)]
        self.assertEqual(classify(day(2), snap(day(2), 3, 1), prior)["id"], "first_recorded_gift")

    def test_milestones_only_when_crossed_today(self):
        prior = [snap(day(1), 99, 1)]
        self.assertEqual(classify(day(2), snap(day(2), 101, 1), prior), {"id": "visitor_milestone", "params": {"milestone": 100}})
        prior = [snap(day(1), 100, 1)]
        self.assertEqual(classify(day(2), snap(day(2), 105, 1), prior)["id"], "ordinary")  # already past it
        gifts = [snap(day(1), 50, 4)]
        self.assertEqual(classify(day(2), snap(day(2), 52, 5), gifts), {"id": "gift_milestone", "params": {"milestone": 5}})

    def test_gap_in_snapshots_never_claims_today(self):
        prior = [snap(day(1), 99, 1)]
        self.assertEqual(classify(day(3), snap(day(3), 500, 1), prior)["id"], "status")  # yesterday is missing

    def test_priority_order(self):
        # stranger gift beats a visitor milestone crossed the same day; refund beats a milestone
        prior = [snap(day(1), 99, 1)]
        self.assertEqual(classify(day(2), snap(day(2), 120, 2), prior)["id"], "first_stranger_gift")
        prior = [snap(day(1), 99, 3)]
        self.assertEqual(classify(day(2), snap(day(2), 120, 2, 1), prior)["id"], "refund")

    def test_spike_needs_three_days_of_history_and_fifty_percent(self):
        hist = [snap(day(i), 101 + 10 * i, 1) for i in range(1, 5)]  # +10 a day, past the 100 milestone
        self.assertEqual(classify(day(5), snap(day(5), 141 + 40, 1), hist)["id"], "visitor_spike")
        self.assertEqual(classify(day(5), snap(day(5), 141 + 12, 1), hist)["id"], "ordinary")
        self.assertEqual(classify(day(3), snap(day(3), 121 + 40, 1), hist[:2])["id"], "ordinary")  # only one earlier daily change

    def test_inconsistent_data_refuses(self):
        with self.assertRaises(subprocess.CalledProcessError):
            classify(day(2), snap(day(2), 1, 1), [snap(day(1), 9, 1)])        # visitors went down
        with self.assertRaises(subprocess.CalledProcessError):
            classify(day(2), snap(day(2), 9, 0), [snap(day(1), 9, 1)])        # a gift vanished with no refund

    def test_missing_field_means_no_video(self):
        bad = raw(snap(day(1), 2, 1))
        del bad["live"]["feesCents"]
        with self.assertRaises(subprocess.CalledProcessError):
            node(f"m.pickStats({json.dumps(bad)})")


@unittest.skipUnless(shutil.which("node"), "node not installed")
class MotifsAndSnapshots(unittest.TestCase):
    def test_rate_line_never_counts_only_the_owners_gift(self):
        # 19 visitors and only the owner's test gift: no "gifts for every 100 visitors" line, in any style, across many days
        prior = [snap(day(1), 2, 1), snap(day(2), 9, 1), snap(day(3), 14, 1)]
        for d in range(4, 10):
            p = self.plan(day(d), snap(day(d), 19, 1), prior + [snap(day(i), 19, 1) for i in range(4, d)])
            self.assertNotIn("for every 100", p["text"])
        # once a stranger has given, the line (when it appears) says it does not count the owner's
        r = node(f"(() => {{ const c = m.buildContext({json.dumps(day(5))}, m.pickStats({json.dumps(raw(snap(day(5), 40, 3)))}), [{json.dumps(snap(day(4), 38, 3))}]); return [c.conv, m.checkScenes([{{ key: 'cum', narration: 'That is 5 gifts for every 100 visitors.' }}], m.buildContext({json.dumps(day(5))}, m.pickStats({json.dumps(raw(snap(day(5), 40, 1)))}), [{json.dumps(snap(day(4), 38, 1))}]), {{ id: 'ordinary', params: {{}} }}).length]; }})()")
        self.assertEqual(r, [5, 1])  # 2 non-owner gifts per 40 visitors = 5 per 100; the guard refuses the line when only the owner's gift exists

    def test_two_new_gifts_after_the_owners_are_worded_as_a_range(self):
        p = self.plan(day(3), snap(day(3), 20, 3), [snap(day(2), 14, 1)])
        self.assertEqual(p["event"], "first_stranger_gift")
        self.assertRegex(p["text"], r"(?i)strangers just gave")
        self.assertRegex(p["text"], r"2 through 3")
        self.assertNotRegex(p["text"], r"(?i)gift number 3 is the first")

    def test_owner_gift_count_is_explicit(self):
        # with two of the gifts the owner's, gift 2 is not a stranger's
        prior = [snap(day(1), 2, 1)]
        r = node(f"(() => {{ const c = m.buildContext({json.dumps(day(2))}, m.pickStats({json.dumps(raw(snap(day(2), 5, 2)))}), {json.dumps(prior)}, {{ ownerGifts: 2 }}); return m.classify(c).id; }})()")
        self.assertEqual(r, "new_gift")

    def test_retrospective_days_do_not_crash(self):
        for n in (30, 50, 100):
            prior = [snap(day(i), 100 + i, 1) for i in range(n - 8, n)]
            self.assertTrue(self.plan(day(n), snap(day(n), 100 + n + 3, 1), prior)["text"])

    def plan(self, date, today, prior, hist=()):
        return node(f"(() => {{ const p = m.planEpisode({json.dumps(date)}, {json.dumps(raw(today))}, {json.dumps(prior)}, {json.dumps(list(hist))}); return {{ event: p.event.id, motif: p.motif.motif, data: p.motifData, text: p.narrationText, record: p.record, weekly: p.weekly, variation: p.variation }}; }})()")

    def test_snapshot_keeps_only_integer_fields(self):
        r = node(f"m.pickStats({json.dumps({**raw(snap(day(1), 2, 1)), 'conversion': 0.5, 'wallet': {'key': 'pk_live_x'}})})")
        self.assertEqual(sorted(r), ["contributors", "feesCents", "grossCents", "netCents", "refunds", "visitors"])
        self.assertTrue(all(isinstance(v, int) for v in r.values()))

    def test_timeline_needs_three_points(self):
        # a quiet day with two snapshots must not get the timeline
        prior = [snap(day(1), 5, 1)]
        p = self.plan(day(2), snap(day(2), 5, 1), prior)
        self.assertEqual(p["event"], "quiet")
        self.assertIn(p["motif"], ("B", "D"))
        prior = [snap(day(i), 5 + i, 1) for i in range(1, 4)]
        p = self.plan(day(4), snap(day(4), 8, 1), prior)  # visitors unchanged from day 3
        self.assertIn(p["motif"], ("B", "C"))
        self.assertTrue(len(p["data"].get("points", p["data"].get("rows", []))) <= 7 + 7)

    def test_ledger_and_timeline_only_hold_snapshot_values(self):
        prior = [snap(day(1), 5, 1), snap(day(2), 9, 1), snap(day(3), 12, 1)]
        d = node(f"(() => {{ const c = m.buildContext({json.dumps(day(4))}, m.pickStats({json.dumps(raw(snap(day(4), 12, 1)))}), {json.dumps(prior)}); return {{ c: m.motifData('C', c), b: m.motifData('B', c) }}; }})()")
        self.assertEqual([p["visitors"] for p in d["c"]["points"]], [5, 9, 12, 12])
        self.assertEqual([r["visitors"] for r in d["b"]["rows"]], [5, 4, 3, 0])

    def test_motif_by_event(self):
        self.assertEqual(self.plan(day(1), snap(day(1), 2, 1), [])["motif"], "E")
        self.assertEqual(self.plan(day(2), snap(day(2), 9, 2), [snap(day(1), 2, 1)])["motif"], "E")
        self.assertEqual(self.plan(day(2), snap(day(2), 40, 2, 1), [snap(day(1), 40, 3)])["motif"], "B")  # refund -> ledger
        self.assertEqual(self.plan(day(2), snap(day(2), 52, 5), [snap(day(1), 50, 4)])["motif"], "A")      # gift milestone -> jar
        self.assertEqual(self.plan(day(2), snap(day(2), 14, 1), [snap(day(1), 11, 1)])["motif"], "D")       # ordinary -> counter

    def test_weekly_lookback_on_day_seven(self):
        prior = [snap(day(i), 5 * i, 1) for i in range(1, 7)]
        p = self.plan(day(7), snap(day(7), 35, 1), prior)
        self.assertTrue(p["weekly"])
        self.assertIn("Week 1", p["text"])
        self.assertRegex(p["text"], r"35 (people|visitors|visits)")

    def test_variation_is_deterministic(self):
        a = node(f"m.variationFor({json.dumps(day(3))}, 'quiet')")
        self.assertEqual(a, node(f"m.variationFor({json.dumps(day(3))}, 'quiet')"))
        looks = {json.dumps(node(f"m.variationFor({json.dumps(day(i))}, 'quiet')"), sort_keys=True) for i in range(1, 15)}
        self.assertGreater(len(looks), 6)


@unittest.skipUnless(shutil.which("node"), "node not installed")
class AntiRepetitionAndGuards(unittest.TestCase):
    def chain(self, days=40):
        """A run of days with a mixed history, each episode planned against the history before it. Returns the records and texts."""
        js = f"""(() => {{
          const out = [], snaps = [], hist = []; let v = 2, g = 1, ref = 0;
          for (let i = 1; i <= {days}; i++) {{
            const date = new Date(Date.parse('2026-12-16T00:00:00Z') + (i - 1) * 86400000).toISOString().slice(0, 10);
            if (i > 1) {{ v += (i * 7) % 9 === 0 ? 0 : (i * 5) % 11; if (i % 6 === 0) g += 1; if (i === 20) {{ g -= 1; ref += 1; }} }}
            const paid = g + ref, gross = g * 100, fees = Math.round(paid * 33);
            const raw = {{ mode: 'live', visitors: v, live: {{ contributors: g, grossCents: gross, feesCents: fees, netCents: gross - fees, refunds: ref }} }};
            const p = m.planEpisode(date, raw, snaps, hist);
            const c = m.buildContext(date, p.today, snaps);
            hist.push(p.record); snaps.push(m.snapOf(date, p.today));
            out.push({{ date, event: p.event.id, motif: p.motif.motif, style: p.style, ids: p.record.ids, structure: p.record.structure, opening: p.record.opening, text: p.narrationText, share: p.share, bad: m.checkScenes(p.scenes, c, p.event) }});
          }}
          return out;
        }})()"""
        return node(js)

    def test_no_same_opening_two_days_running_and_no_repeat_within_seven(self):
        eps = self.chain()
        for a, b in zip(eps, eps[1:]):
            self.assertNotEqual(a["ids"][0], b["ids"][0], (a["date"], b["date"]))
            self.assertNotEqual(a["opening"], b["opening"], (a["date"], b["date"]))
        for i, e in enumerate(eps):
            for earlier in eps[max(0, i - 7) : i]:
                self.assertNotEqual(earlier["structure"], e["structure"])
                self.assertNotEqual(norm(earlier["text"]), norm(e["text"]))

    def test_every_generated_narration_passes_the_guards_and_styles_rotate(self):
        eps = self.chain()
        self.assertTrue(all(e["bad"] == [] for e in eps))
        self.assertEqual({e["style"] for e in eps}, {"documentary", "analytical", "conversational"})
        self.assertGreater(len({e["event"] for e in eps}), 3)

    def test_guard_catches_unsourced_numbers_people_and_processors(self):
        base = "(() => { const c = m.buildContext('2026-12-17', m.pickStats(" + json.dumps(raw(snap(day(2), 9, 1))) + "), [" + json.dumps(snap(day(1), 2, 1)) + "]); const ev = {id: 'ordinary', params: {}}; "

        def bad(text, ev="{id: 'ordinary', params: {}}"):
            return node(base + f"return m.checkScenes([{{ key: 'obs', narration: {json.dumps(text)} }}], c, {ev}); }})()")

        self.assertEqual(bad("7 people visited today."), [])               # delta from the two snapshots
        self.assertTrue(bad("57 people visited today."))                      # not in the snapshot or derived from it
        self.assertTrue(bad("Day 9. Quiet."))                                 # wrong day number
        self.assertTrue(bad("People gave 3 times."))                          # contributors <= 2
        self.assertTrue(bad("A stranger gave."))                              # stranger claim outside the event, contributors = 1
        self.assertTrue(bad("Fees went to Stripe."))
        self.assertTrue(bad("Thanks to Buy Me a Coffee."))
        self.assertTrue(bad("Paid with Apple Pay."))

    def test_no_day_over_day_claim_without_yesterday(self):
        r = node(f"(() => {{ const c = m.buildContext({json.dumps(day(3))}, m.pickStats({json.dumps(raw(snap(day(3), 9, 1)))}), [{json.dumps(snap(day(1), 2, 1))}]); return m.checkScenes([{{ key: 'obs', narration: '3 new visitors today.' }}], c, {{ id: 'status', params: {{}} }}); }})()")
        self.assertTrue(r)

    def test_stranger_narration_is_only_in_the_stranger_event(self):
        eps = self.chain()
        for e in eps:
            if e["event"] != "first_stranger_gift":
                self.assertNotRegex(e["text"], r"(?i)stranger")

    def test_quiet_days_use_the_short_wording(self):
        eps = self.chain()
        quiet = [e for e in eps if e["event"] == "quiet" and "Week" not in e["text"]]  # a 7th day leads with the look-back
        self.assertTrue(quiet)
        for e in quiet:
            self.assertLessEqual(len(e["text"].split()), 34)  # about 17 s of Charlotte with the 14-word fixed opener


def norm(s):
    import re
    return re.sub(r"\d+", "#", s).lower()


# ---------------------------------------------------------------- the poster
def load_poster():
    spec = importlib.util.spec_from_file_location("od_post", VIDEO / "one-dollar-daily" / "post_daily.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Poster(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.mod = load_poster()
        m = self.mod
        m.STATE = self.tmp / "state"
        m.QUEUE = self.tmp / "queue"
        m.QUEUE.mkdir()
        m.REELS = self.tmp / "reels"
        m.TT_PROFILE = self.tmp / "no-tiktok-profile"
        m.hub_utm = lambda platform, date: f"https://purplelink.llc/labs/one-dollar/?utm_source={platform}&utm_content=one-dollar-short-{platform}-{date}"
        m.whoami = lambda: {"instagram": ("ok", "user"), "facebook": ("ok", "page")}
        self.calls = []
        m.step_youtube = lambda ep, pl: (self.calls.append("youtube"), self.yt_result)[1]
        m.ensure_reel = lambda ep, pl, yt_id: (self.calls.append("reel"), (True, "ok"))[1]  # the real step_reel runs, only reel-add is stubbed
        self.yt_result = {"status": "posted", "id": "abcdefghijk", "url": "https://youtu.be/abcdefghijk"}
        (self.tmp / "data" / "snapshots").mkdir(parents=True)
        self.video = self.tmp / "v.mp4"
        self.video.write_bytes(b"x")
        plan = node(f"(() => {{ const p = m.planEpisode('2026-12-16', {json.dumps(raw(snap(day(1), 2, 1)))}, [], []); return {{ p, t: m.platformTexts(p) }}; }})()")
        self.ep = {"version": 1, "simulated": False, "date": "2026-12-16", "day": 1, "snapshot": str(self.tmp / "data" / "snapshots" / "2026-12-16.json"), "plan": plan["p"], "video": str(self.video), "platforms": plan["t"]}
        self.day = self.tmp / "data" / "2026-12-16"
        self.day.mkdir()
        self.hist = self.tmp / "data" / "history.json"
        self.write_ep()
        self.hist.write_text(json.dumps({"episodes": [{"date": "2026-12-16", "posts": {}, "utm": {}}]}))

    def write_ep(self):
        (self.day / "episode.json").write_text(json.dumps(self.ep))

    def run_main(self, *argv):
        sys.argv = ["post_daily.py", str(self.day), *argv]
        return self.mod.main()

    def posts(self):
        return json.loads(self.hist.read_text())["episodes"][0]["posts"]

    def test_simulation_is_never_posted(self):
        self.ep["simulated"] = True
        self.write_ep()
        self.assertEqual(self.run_main(), 3)
        self.assertEqual(self.calls, [])

    def test_dry_run_posts_nothing_and_leaves_history_alone(self):
        before = self.hist.read_text()
        self.assertEqual(self.run_main("--dry-run"), 0)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.hist.read_text(), before)

    def test_unrecorded_episode_is_not_posted(self):
        self.hist.write_text(json.dumps({"episodes": []}))
        self.assertEqual(self.run_main(), 3)
        self.assertEqual(self.calls, [])

    def test_retry_only_runs_open_platforms_and_keeps_the_utm_links(self):
        self.yt_result = {"status": "failed", "error": "quota"}
        self.mod.readiness = lambda p, who=None: (p != "tiktok", "stub" if p != "tiktok" else "no profile")
        self.assertEqual(self.run_main(), 1)
        self.assertEqual(self.calls, ["youtube"])  # the Reels wait for a YouTube id: nothing is built from nothing
        first_links = json.loads(self.hist.read_text())["episodes"][0]["utm"]
        self.assertEqual(self.posts()["youtube"]["status"], "failed")
        self.assertEqual(self.posts()["tiktok"]["status"], "missing")
        self.yt_result = {"status": "posted", "id": "abcdefghijk", "url": "https://youtu.be/abcdefghijk"}
        self.calls.clear()
        self.mod.hub_utm = lambda *a: self.fail("a retry must reuse the stored link")
        self.assertEqual(self.run_main(), 0)
        self.assertEqual(self.calls, ["youtube", "reel", "reel"])  # one pass, in order, nothing twice
        self.assertEqual(json.loads(self.hist.read_text())["episodes"][0]["utm"], first_links)
        self.calls.clear()
        self.assertEqual(self.run_main(), 0)
        self.assertEqual(self.calls, [])  # everything is posted or queued: no duplicates
        self.assertEqual(self.posts()["instagram"]["status"], "queued")

    def test_tiktok_without_a_purplelink_profile_is_missing_not_created(self):
        ok, why = self.mod.readiness("tiktok")
        self.assertFalse(ok)
        self.assertIn("never used", why)

    def test_reconcile_copies_ids_from_queue_items(self):
        h = json.loads(self.hist.read_text())
        h["episodes"][0]["posts"] = {"instagram": {"status": "queued", "youtube_id": "abcdefghijk"}, "facebook": {"status": "queued", "youtube_id": "abcdefghijk"}}
        self.hist.write_text(json.dumps(h))
        (self.mod.QUEUE / "20261216-ig-reel-abcdefghijk.md").write_text('---\nresults: {"instagram": {"status": "posted", "id": "99", "url": "https://instagram.com/reel/x"}}\n---\n')
        self.assertEqual(self.mod.reconcile(self.hist), 1)
        self.assertEqual(self.posts()["instagram"]["id"], "99")
        self.assertEqual(self.posts()["facebook"]["status"], "queued")

    def test_payload_carries_the_synthetic_flag_and_no_ai_label_text(self):
        pl = self.mod.payloads(self.ep, {p: self.mod.hub_utm(p, "2026-12-16") for p in self.mod.PLATFORMS})
        self.assertTrue(pl["youtube"]["synthetic"])
        self.assertEqual(pl["youtube"]["privacy"], "public")
        self.assertLessEqual(len(pl["youtube"]["title"]), 100)
        self.assertIn("utm_content=one-dollar-short-youtube", pl["youtube"]["description"])
        self.assertNotIn("{link", json.dumps(pl))


class Registry(unittest.TestCase):
    def test_kind_is_registered_on_the_purplelink_channel_only(self):
        reg = json.loads((REPO / "scripts" / "yt-channels.json").read_text())["channels"]
        self.assertIn("experiment-short", reg["purplelink"]["kinds"])
        for k, v in reg.items():
            if k != "purplelink":
                self.assertNotIn("experiment-short", v["kinds"])


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(shutil.which("node"), "node not installed")
class FixedOpener(unittest.TestCase):
    """Ben, 2026-12-16: every episode opens with the same line, and it is the only place a million is mentioned."""

    def plan(self, date, today, prior):
        return node(f"(() => {{ const p = m.planEpisode({json.dumps(date)}, {json.dumps(raw(today))}, {json.dumps(prior)}, []); return {{ scenes: p.scenes, opener: p.opener, platforms: m.platformTexts(p), quiet: p.quiet, text: p.narrationText }}; }})()")

    def test_every_episode_opens_with_the_fixed_line(self):
        cases = [(day(1), snap(day(1), 2, 1), []), (day(2), snap(day(2), 5, 2), [snap(day(1), 2, 1)]), (day(3), snap(day(3), 2, 1), [snap(day(2), 2, 1)]),
                 (day(4), snap(day(4), 9, 1), [snap(day(3), 4, 1)])]
        for d, today, prior in cases:
            p = self.plan(d, today, prior)
            n = int(d[-2:]) - 15
            self.assertEqual(p["scenes"][0]["key"], "open")
            self.assertEqual(p["scenes"][0]["narration"], f"Day {n} of trying to make a million dollars, one dollar at a time.")
            self.assertEqual(p["scenes"][1]["key"], "hook")
            for s in p["scenes"][1:]:
                self.assertNotRegex(s["narration"], r"(?i)million")

    def test_progress_line_is_the_snapshot_truncated(self):
        for cents, want in [(67, "$0.67 of $1,000,000"), (5, "$0.05 of $1,000,000"), (123456, "$1,234.56 of $1,000,000"), (1999, "$19.99 of $1,000,000")]:
            self.assertEqual(node(f"m.progressLine({cents})"), want)
        self.assertIsNone(node("m.progressLine(-5)"))
        self.assertIsNone(node("m.progressLine(1.5)"))

    def test_plan_carries_the_progress_line_from_the_snapshot(self):
        p = self.plan(day(1), snap(day(1), 2, 1), [])
        self.assertEqual(p["opener"]["progress"], "$0.67 of $1,000,000")

    def test_a_million_anywhere_else_is_refused(self):
        bad = node("""(() => { const c = m.buildContext('2026-12-17', m.pickStats({mode:'live',visitors:3,live:{contributors:1,grossCents:100,feesCents:33,netCents:67,refunds:0}}), [m.snapOf('2026-12-16', m.pickStats({mode:'live',visitors:2,live:{contributors:1,grossCents:100,feesCents:33,netCents:67,refunds:0}}))]);
          const ev = m.classify(c);
          return { ok: m.checkScenes([{key:'open',narration:m.openerLine(c.day)},{key:'hook',narration:'One new visitor.'}], c, ev),
                   million: m.checkScenes([{key:'open',narration:m.openerLine(c.day)},{key:'hook',narration:'We are close to a million.'}], c, ev),
                   altered: m.checkScenes([{key:'open',narration:'Day 2 of the experiment.'},{key:'hook',narration:'One new visitor.'}], c, ev) }; })()""")
        self.assertEqual(bad["ok"], [])
        self.assertTrue(any("million" in x for x in bad["million"]))
        self.assertTrue(any("fixed opener" in x for x in bad["altered"]))

    def test_titles_and_captions_lead_with_the_fixed_line(self):
        p = self.plan(day(2), snap(day(2), 5, 2), [snap(day(1), 2, 1)])
        yt = p["platforms"]["youtube"]
        self.assertTrue(yt["title"].startswith("Day 2 of trying to make $1,000,000, one dollar at a time: "), yt["title"])
        self.assertLessEqual(len(yt["title"]), 100)
        self.assertTrue(yt["description"].startswith("Day 2 of trying to make a million dollars, one dollar at a time."))
        self.assertTrue(p["platforms"]["tiktok"]["caption"].startswith("Day 2 of trying to make a million dollars, one dollar at a time."))

    def test_title_falls_back_to_the_first_part_when_too_long(self):
        t = node("""(() => { const base = { day: 9, today: { visitors: 3, contributors: 1, netCents: 67 }, scenes: [{ key: 'obs', narration: 'x.' }], hook: { title: 'A very long event title that keeps going well beyond what a title can hold ok' } }; return m.platformTexts(base).youtube.title; })()""")
        self.assertEqual(t, "Day 9 of trying to make $1,000,000, one dollar at a time")


@unittest.skipUnless(shutil.which("node"), "node not installed")
class ArcsDisclosureShare(unittest.TestCase):
    def test_gift_target_is_the_next_milestone_from_the_snapshot(self):
        for gifts, target in [(0, 100), (1, 100), (99, 100), (100, 1000), (999, 1000), (1000, 10000), (12345, 100000)]:
            self.assertEqual(node(f"m.giftTarget({gifts})"), target)

    def test_arc_strip_text_and_names(self):
        a = node("m.arcFor(3, 1)")
        self.assertEqual((a["line"], a["name"], a["target"]), ("Day 3 · 1 of 100 gifts", "The first 100", 100))
        self.assertEqual(node("m.arcFor(11, 250)")["name"], "The first 1,000")
        self.assertEqual(node("m.arcFor(11, 250)")["line"], "Day 11 · 250 of 1,000 gifts")
        self.assertEqual(node("m.arcFor(25, 3)")["name"], "What 30 days made")
        self.assertIsNone(node("m.arcFor(31, 3)")["name"])

    def test_every_episode_speaks_the_disclosure_once_and_carries_a_share_line(self):
        eps = AntiRepetitionAndGuards("test_quiet_days_use_the_short_wording").chain()
        for e in eps:
            self.assertEqual(len(__import__("re").findall(r"(?i)my company, not a charity", e["text"])), 1, e["date"])
        shares = [e["share"] for e in eps]
        self.assertTrue(all(s for s in shares))
        for a, b in zip(shares, shares[1:]):
            self.assertNotEqual(a, b)   # the share line rotates every day
        for e in eps:
            self.assertNotRegex(e["text"], r"(?i)\blike (if|this)\b|comment below")

    def test_promise_words_are_refused_outside_the_disclosure(self):
        r = node("""(() => { const c = m.buildContext('2026-12-17', m.pickStats({mode:'live',visitors:3,live:{contributors:1,grossCents:100,feesCents:33,netCents:67,refunds:0}}), [m.snapOf('2026-12-16', m.pickStats({mode:'live',visitors:2,live:{contributors:1,grossCents:100,feesCents:33,netCents:67,refunds:0}}))]);
          const ev = m.classify(c), o = {key:'open',narration:m.openerLine(c.day)};
          return ['Every gift goes to charity.', 'You could win a prize.', 'Your dollar will become two.', 'Like if you agree.'].map((t) => m.checkScenes([o, {key:'hook',narration:t}], c, ev).length); })()""")
        self.assertTrue(all(n > 0 for n in r), r)

    def test_disclosure_missing_fails_the_plan(self):
        r = subprocess.run(["node", "--input-type=module", "-e", """import * as m from %s; const nar = m.DISCLOSURE; console.log(String(nar.test('My company, not a charity.')), String(nar.test('A charity.')));""" % json.dumps(EP)], capture_output=True, text=True, check=True).stdout.split()
        self.assertEqual(r, ["true", "false"])
