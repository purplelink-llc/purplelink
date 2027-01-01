"""Tests for the notification broker (attention.py) and its wiring in office.py. No phone, no model calls: a fake clock
and a fake `send` stand in, and the Office tests use the same fake CLI as test_office.py."""
import json
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_office import REAL_QUIET, Base, wait  # noqa: E402,F401  (first: it points OFFICE_HOME and friends at a temp dir)
import attention as at  # noqa: E402
import autopilot as ap  # noqa: E402
import office  # noqa: E402


def at_time(h, m=0, day=16):
    return time.mktime((2026, 12, day, h, m, 0, 0, 0, -1))


class Rig:
    """A broker with a fake clock, a fake phone and an in-memory log."""

    def __init__(self, t=None, cfg=None, state=None):
        self.t = t if t is not None else at_time(8, 0)
        self.cfg = {"attn_batch": True, "ask_autoresolve_min": 20, **(cfg or {})}
        self.sent, self.logs, self.saves = [], [], 0
        self.ok = True
        self.state = state if state is not None else {}
        self.b = at.Broker(self.state, lambda: self.cfg, self.send, lambda **kw: self.logs.append(kw),
                           lambda frag: f"https://box/#{frag}", self.save, lambda: self.t)

    def send(self, title, body, priority="high", click=None):
        self.sent.append((title, body, click))
        return self.ok

    def save(self):
        self.saves += 1

    def restart(self):
        return Rig(self.t, self.cfg, state=json.loads(json.dumps(self.b.dump())))

    def why(self):
        return [l.get("why") for l in self.logs if l.get("ev") == "push"]


def ask(rig, n, text=None, kind=None, rec=None, role="alpha"):
    return rig.b.hand(role, role.title(), text or f"Question number {n}?", ask_kind=kind, recommend=rec)


class AppRig(Rig):
    """The same broker with the phone app on."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.app, self.took = [], True
        self.b.app = lambda title, body, frag: self.app.append((title, body, frag)) or self.took
        self.b.waiting = lambda: 3


class NightTests(unittest.TestCase):
    def setUp(self):
        off, at.DEFAULT_QUIET = at.DEFAULT_QUIET, REAL_QUIET
        self.addCleanup(setattr, at, "DEFAULT_QUIET", off)

    def test_quiet_hours(self):
        q = at.is_quiet
        self.assertEqual([q("22:00-08:00", at_time(h)) for h in (21, 22, 3, 7, 8, 12)], [False, True, True, True, False, False])
        self.assertEqual([q("13:00-14:00", at_time(h)) for h in (12, 13, 14)], [False, True, False])
        self.assertFalse(q("off", at_time(3)))
        self.assertEqual(REAL_QUIET, "22:00-08:00")
        self.assertTrue(q("nonsense", at_time(3)))             # unreadable: the default, not a loud night

    def test_only_customers_and_close_deadlines_ring_at_night(self):
        r = Rig(at_time(23))
        self.assertEqual(r.b.urgent("signed-out", "office", "Office signed out", "Sign in again")["action"], "waits")
        self.assertEqual(ask(r, 1, "Approve the plan before 2026-12-20", "ben")["action"], "waits")
        self.assertEqual(r.sent, [])
        ask(r, 2, "A customer was paid but undelivered, resend?", "ben", role="beta")
        ask(r, 3, "Approve the refund text by 11:45pm", "ben", role="gamma")
        self.assertEqual(len(r.sent), 2)

    def test_what_waited_comes_once_in_the_morning(self):
        r = Rig(at_time(23))
        ask(r, 1, "Approve the plan before 2026-12-20", "ben")
        r = r.restart()
        r.t = at_time(8, 30, day=17)
        ask(r, 1, "Approve the plan before 2026-12-20", "ben")  # raised again after the quiet hours: still one alert, at nine
        self.assertEqual(r.sent, [])
        r.t = at_time(9, 1, day=17)
        r.b.tick()
        r.b.tick()
        self.assertEqual(len(r.sent), 1)
        self.assertIn("Approve the plan", r.sent[0][1])


class AppAlertTests(unittest.TestCase):
    SECRET = "Should the Falcon refund for Pat Example go out?"

    def test_the_lock_screen_never_shows_the_question(self):
        r = AppRig(at_time(12))
        ask(r, 1, "The Stripe webhook returns 400: " + self.SECRET, "ben")
        ask(r, 2, self.SECRET, "ben", role="beta")
        ask(r, 3, self.SECRET + " Or not?", "ben", role="gamma")
        r.t = at_time(13, 1)
        r.b.tick()
        self.assertEqual(r.sent, [])                            # the app had both, so ntfy stays silent
        self.assertEqual(r.app, [("Alpha has a question", "3 decisions are waiting.", "card=alpha"),
                                 ("2 questions for you", "From Beta and Gamma. 3 decisions are waiting.", "inbox")])

    def test_one_question_opens_its_card(self):
        r = AppRig(at_time(12))
        ask(r, 1, self.SECRET, "ben")
        r.t = at_time(13, 1)
        r.b.tick()
        self.assertEqual(r.app, [("Alpha has a question", "3 decisions are waiting.", "card=alpha")])

    def test_ntfy_takes_over_when_the_app_cannot(self):
        r = AppRig(at_time(12))
        r.took = False
        ask(r, 1, "The Stripe webhook returns 400", "ben")
        self.assertEqual((len(r.app), len(r.sent)), (1, 1))

        def broken(*a):
            raise OSError("no network")
        r.b.app = broken
        ask(r, 2, "The Stripe webhook returns 500", "ben", role="beta")
        self.assertEqual(len(r.sent), 2)


class ClassifyTests(unittest.TestCase):
    def test_classes(self):
        c = at.classify
        self.assertEqual(c("ask", "Which colour?", "ben", "blue")[0], "digest")
        self.assertEqual(c("ask", "Which colour?", "routine", "blue")[0], "routine")
        self.assertEqual(c("ask", "Which colour?", None, None)[0], "digest")
        self.assertEqual(c("ask", "Post it on LinkedIn?", "routine", "yes, post it")[0], "digest")   # ASK_SCREEN word
        self.assertEqual(c("ask", "Ship the fix?", "routine", "merge and release it")[0], "digest")   # outward verbs
        self.assertEqual(c("ask", "A customer was paid but undelivered, what now?", "ben", "resend")[0], "urgent")
        self.assertEqual(c("ask", "The Stripe webhook returns 400", "ben", None), ("urgent", "customer"))
        self.assertEqual(c("ask", "Licence key emails bounce", "ben", None)[0], "urgent")
        self.assertEqual(c("ask", "Approve the plan by 3pm", "ben", None), ("urgent", "deadline"))
        self.assertEqual(c("ask", "Decide before 2026-12-20", "ben", None)[0], "urgent")
        self.assertEqual(c("ask", "Need an answer today", "ben", None)[0], "urgent")
        self.assertEqual(c("ask", "Need an answer today", None, None)[0], "digest")     # deadline counts only for ben-kind
        self.assertEqual(c("ask", "Which name is nicer, by the way?", "ben", None)[0], "digest")
        self.assertEqual(c("perm", "needs permission: Bash(jq:*)")[0], "digest")
        self.assertEqual(c("draft", "LinkedIn post, approve?")[0], "page")
        self.assertEqual(c("incident", "x")[0], "urgent")

    def test_fingerprint_is_text_and_role(self):
        f = at.fingerprint
        self.assertEqual(f("a", "NEEDS BEN: Which  colour?"), f("a", "which colour"))
        self.assertNotEqual(f("a", "which colour"), f("b", "which colour"))
        self.assertNotEqual(f("a", "which colour"), f("a", "which size"))

    def test_windows(self):
        self.assertEqual(at.parse_windows("13:00, 09:00,bad,25:00"), [(9, 0), (13, 0)])
        self.assertEqual(at.parse_windows(""), [(9, 0), (13, 0), (17, 0), (21, 0)])
        k, _ = at.latest_window("09:00,13:00", at_time(12, 59))
        self.assertEqual(k, "2026-12-16 09:00")
        k, _ = at.latest_window("09:00,13:00", at_time(2, 0))
        self.assertEqual(k, "2026-12-15 13:00")


class BrokerTests(unittest.TestCase):
    def test_twenty_hands_make_one_digest(self):
        r = Rig()
        for i in range(20):
            self.assertEqual(ask(r, i, kind="ben")["action"], "batched")
        self.assertEqual(r.sent, [])                                    # raising a hand never pushes
        r.t = at_time(9, 1)
        out = r.b.tick(live_tokens={it["token"] for it in r.state["items"].values()})
        self.assertEqual(len(r.sent), 1)
        title, body, click = r.sent[0]
        self.assertIn("20 things need you", title)
        self.assertTrue(body.startswith("20 things need you: "))
        self.assertEqual(body.count("Alpha: "), 3)                      # the top three one-liners
        self.assertIn("and 17 more", body)
        self.assertEqual(click, "https://box/#inbox")
        self.assertEqual(out["n"], 20)
        self.assertEqual(r.why(), ["digest"])
        self.assertEqual(sum(1 for l in r.logs if l["ev"] == "push-batched"), 20)
        self.assertTrue(any(l["ev"] == "push-digest" and l["n"] == 20 for l in r.logs))
        self.assertTrue(all(it["notified_at"] for it in r.state["items"].values()))

    def test_repeated_identical_hand_is_not_pushed_again(self):
        r = Rig()
        first = ask(r, 1, "Which colour?", kind="ben")
        again = ask(r, 1, "NEEDS BEN: which  colour", kind="ben")
        self.assertEqual(first["id"], again["id"])
        self.assertEqual(len(r.state["items"]), 1)
        self.assertEqual(r.state["items"][first["id"]]["count"], 2)
        r.t = at_time(9, 1)
        r.b.tick(live_tokens={first["id"]})
        ask(r, 1, "Which colour?", kind="ben")
        r.t = at_time(13, 1)
        self.assertIsNone(r.b.tick(live_tokens={first["id"]}))          # same question, same digest set: nothing
        self.assertEqual(len(r.sent), 1)

    def test_urgent_ask_pushes_immediately_once(self):
        r = Rig()
        a = ask(r, 1, "Approve the price page by 3pm today?", kind="ben")
        self.assertEqual(a["action"], "push")
        self.assertEqual(r.why(), ["urgent:deadline"])
        for _ in range(3):                                              # identical again: no second push
            self.assertEqual(ask(r, 1, "Approve the price page by 3pm today?", kind="ben")["action"], "duplicate")
        self.assertEqual(len(r.sent), 1)
        b = ask(r, 2, "Stripe webhook fails for a paid order", kind="ben")   # a changed incident escalates once
        self.assertEqual(b["action"], "push")
        self.assertEqual(ask(r, 2, "Stripe webhook fails for a paid order", kind="ben")["action"], "duplicate")
        self.assertEqual(r.why(), ["urgent:deadline", "urgent:customer"])
        # an urgent item does not also ride in the digest
        r.t = at_time(9, 1)
        r.b.tick(live_tokens={a["id"], b["id"]})
        self.assertEqual(len(r.sent), 2)

    def test_system_urgent_once_per_episode(self):
        r = Rig()
        r.b.urgent("signed-out", "office", "Office signed out", "Workers are paused.", click_frag="inbox")
        r.b.urgent("signed-out", "office", "Office signed out", "Workers are paused.", click_frag="inbox")
        self.assertEqual(len(r.sent), 1)
        self.assertEqual(r.why(), ["urgent:signed-out"])
        r.b.reconcile(set())                                            # signed back in: the episode is over
        r.b.urgent("signed-out", "office", "Office signed out", "Workers are paused.", click_frag="inbox")
        self.assertEqual(len(r.sent), 2)                                # a new episode is news

    def test_incident_from_health_is_urgent(self):
        r = Rig()
        inc = {"i1": {"id": "i1", "title": "Claude CLI keeps failing", "status": "open"},
               "i0": {"id": "i0", "title": "old", "status": "closed"}}
        r.b.tick(live_tokens=set(), incidents=inc)
        r.b.tick(live_tokens=set(), incidents=inc)
        self.assertEqual(len(r.sent), 1)
        self.assertEqual(r.why(), ["urgent:incident"])
        r.b.tick(live_tokens=set(), incidents={})                       # closed: resolved quietly
        self.assertTrue(all(it.get("resolved") for it in r.state["items"].values()))

    def test_routine_ask_is_never_pushed_and_open_ones_get_promoted(self):
        r = Rig(t=at_time(8, 55))
        a = ask(r, 1, "Use tabs or spaces in the notes?", kind="routine", rec="spaces")
        self.assertEqual((a["cls"], a["action"]), ("routine", "silent"))
        r.t = at_time(9, 5)
        self.assertIsNone(r.b.tick(live_tokens={a["id"]}))
        self.assertEqual(r.sent, [])
        # the auto-answer settles it: resolved, still never pushed
        self.assertTrue(r.b.resolve("alpha", "Use tabs or spaces in the notes?", "auto"))
        self.assertEqual(r.state["items"][a["id"]]["resolved"]["how"], "auto")
        r.t = at_time(13, 5)
        self.assertIsNone(r.b.tick(live_tokens=set()))
        self.assertEqual(r.sent, [])
        # but a routine ask nobody settled (auto-answer off or refused) joins the digest
        r2 = Rig(cfg={"ask_autoresolve_min": None})
        b = ask(r2, 2, "Tabs or spaces?", kind="routine", rec="spaces")
        r2.t = at_time(9, 1)
        r2.b.tick(live_tokens={b["id"]})
        self.assertEqual(len(r2.sent), 1)

    def test_outward_recommendation_stays_for_ben(self):
        r = Rig()
        a = ask(r, 1, "Publish the draft?", kind="routine", rec="yes, publish it")
        self.assertEqual(a["cls"], "digest")
        ok, _ = ap.can_autoresolve("routine", "Publish the draft?", "yes, publish it")
        self.assertFalse(ok)
        ok, _ = ap.can_autoresolve("routine", "Which blog title?", "merge and release it")
        self.assertFalse(ok)
        ok, _ = ap.can_autoresolve("routine", "Which blog title?", "the first one")
        self.assertTrue(ok)

    def test_outward_drafts_are_page_only(self):
        r = Rig()
        a = r.b.hand("social", "Sam", "LinkedIn post waiting for approval", source="draft")
        self.assertEqual((a["cls"], a["action"]), ("page", "silent"))
        r.t = at_time(9, 1)
        self.assertIsNone(r.b.tick(live_tokens={a["id"]}))
        self.assertEqual(r.sent, [])

    def test_empty_or_unchanged_window_sends_nothing(self):
        r = Rig()
        r.t = at_time(9, 1)
        self.assertIsNone(r.b.tick(live_tokens=set()))                  # empty
        a = ask(r, 1, kind="ben")
        r.t = at_time(13, 1)
        self.assertEqual(r.b.tick(live_tokens={a["id"]})["n"], 1)
        r.t = at_time(17, 1)
        self.assertIsNone(r.b.tick(live_tokens={a["id"]}))              # unchanged
        b = ask(r, 2, kind="ben")
        ask(r, 3, kind="ben")
        r.t = at_time(17, 5)
        self.assertIsNone(r.b.tick(live_tokens={a["id"], b["id"]}))     # same window already handled
        r.t = at_time(21, 1)
        r.b.tick(live_tokens={a["id"], b["id"], ask(r, 3, kind="ben")["id"]})
        self.assertEqual(len(r.sent), 2)                                # a new question: one more digest
        self.assertIn("3 things", r.sent[1][0])
        # fewer questions than last time is not news
        r.t = at_time(9, 1, day=17)
        self.assertIsNone(r.b.tick(live_tokens={a["id"]}))
        self.assertEqual(len(r.sent), 2)

    def test_window_slept_through_is_skipped_and_failed_send_retries_next_window(self):
        r = Rig(t=at_time(2, 0))
        a = ask(r, 1, kind="ben")
        r.t = at_time(2, 5)
        self.assertIsNone(r.b.tick(live_tokens={a["id"]}))              # 21:00 was 5 h ago: no 02:05 buzz
        self.assertEqual(r.sent, [])
        r.ok = False
        r.t = at_time(9, 2)
        out = r.b.tick(live_tokens={a["id"]})
        self.assertFalse(out["ok"])
        self.assertFalse(r.state["items"][a["id"]]["notified_at"])      # not marked as told
        r.ok = True
        r.t = at_time(13, 2)
        self.assertTrue(r.b.tick(live_tokens={a["id"]})["ok"])
        self.assertEqual(len(r.sent), 2)

    def test_restart_keeps_dedup(self):
        r = Rig()
        a = ask(r, 1, "Approve by 5pm today?", kind="ben")              # urgent, pushed
        b = ask(r, 2, "Which colour?", kind="ben")                      # digest
        r.t = at_time(9, 1)
        r.b.tick(live_tokens={a["id"], b["id"]})
        self.assertEqual(len(r.sent), 2)
        r2 = r.restart()
        self.assertEqual(ask(r2, 1, "Approve by 5pm today?", kind="ben")["action"], "duplicate")
        ask(r2, 2, "Which colour?", kind="ben")
        r2.t = at_time(9, 30)
        self.assertIsNone(r2.b.tick(live_tokens={a["id"], b["id"]}))    # this window was already handled
        r2.t = at_time(13, 1)
        self.assertIsNone(r2.b.tick(live_tokens={a["id"], b["id"]}))    # same set as the last digest
        self.assertEqual(r2.sent, [])

    def test_reopened_question_keeps_identity(self):
        r = Rig()
        a = ask(r, 1, "Which colour?", kind="ben")
        r.t = at_time(9, 1)
        r.b.tick(live_tokens={a["id"]})
        r.b.reconcile(set())
        self.assertTrue(r.state["items"][a["id"]]["resolved"])
        again = ask(r, 1, "Which colour?", kind="ben")
        self.assertEqual(again["id"], a["id"])
        self.assertIsNone(r.state["items"][a["id"]]["resolved"])
        r.t = at_time(13, 1)
        self.assertIsNone(r.b.tick(live_tokens={a["id"]}))
        self.assertEqual(len(r.sent), 1)

    def test_attn_batch_off_pushes_every_hand_with_a_why(self):
        r = Rig(cfg={"attn_batch": False})
        ask(r, 1, kind="ben")
        ask(r, 2, kind="routine", rec="x")
        self.assertEqual(len(r.sent), 2)
        self.assertEqual(r.why(), ["legacy", "legacy"])
        r.t = at_time(9, 1)
        self.assertIsNone(r.b.tick(live_tokens=set()))
        self.assertEqual(len(r.sent), 2)

    def test_summary_and_age(self):
        r = Rig()
        ask(r, 1, kind="ben")
        r.t += 600
        s = r.b.summary()
        self.assertEqual(s["open"]["digest"], 1)
        self.assertEqual(s["oldest_ben_age_s"], 600)
        self.assertEqual(s["windows"], "09:00,13:00,17:00,21:00")
        json.dumps(s)


class OfficeWiringTests(Base):
    def setUp(self):
        super().setUp()
        self.pushed, self._push = [], ap.push
        ap.push = lambda t, b, priority="high", click=None: self.pushed.append((t, b, priority, click)) or True

    def tearDown(self):
        ap.push = self._push
        super().tearDown()

    def log_events(self, ev):
        return [json.loads(l) for l in self.o.log_path.read_text().splitlines() if f'"ev": "{ev}"' in l]

    def test_ordinary_hand_waits_for_the_window_then_one_digest(self):
        o = self.o
        self.assertTrue(o.cfg.get("attn_batch", True))
        for i in range(6):
            w = o.workers["alpha"]
            w.waiting_ben = f"Question {i}?"
            o._push_hand("alpha", "Ada", w.waiting_ben)
        self.assertEqual(self.pushed, [])
        o.broker.clock = lambda: at_time(9, 1)
        # one worker holds one open question at a time: keep all six open through the items' own tokens
        live = {it["token"] for it in o.attn["items"].values()}
        o.broker.tick(live_tokens=live)
        self.assertEqual(len(self.pushed), 1)
        self.assertIn("6 things need you", self.pushed[0][1])
        self.assertEqual(self.pushed[0][3], None)                       # no phone link set up
        whys = [e["why"] for e in self.log_events("push")]
        self.assertEqual(whys, ["digest"])

    def test_routine_auto_answer_makes_no_push(self):
        o = self.o
        o.cfg["ask_autoresolve_min"] = 0
        sent = []
        o.assign = lambda rid, text, origin=None, wake=False, **kw: sent.append((rid, text))
        w = o.workers["alpha"]
        w.waiting_ben, w.ask_kind, w.recommend, w.ask_t = "Tabs or spaces?", "routine", "spaces", time.time() - 3600
        o._push_hand("alpha", "Ada", w.waiting_ben)
        o.autoresolve_asks()
        self.assertEqual(len(sent), 1)
        self.assertEqual(self.pushed, [])
        item = o.attn["items"][at.fingerprint("alpha", "Tabs or spaces?")]
        self.assertEqual(item["resolved"]["how"], "auto")
        self.assertEqual([e for e in self.log_events("push")], [])

    def test_outward_recommendation_is_not_auto_answered(self):
        o = self.o
        o.cfg["ask_autoresolve_min"] = 0
        sent = []
        o.assign = lambda rid, text, origin=None, wake=False, **kw: sent.append((rid, text))
        w = o.workers["alpha"]
        w.waiting_ben, w.ask_kind, w.recommend, w.ask_t = "Which post goes live?", "routine", "release it today", time.time() - 3600
        o._push_hand("alpha", "Ada", w.waiting_ben)
        o.autoresolve_asks()
        self.assertEqual(sent, [])                                      # still Ben's
        self.assertEqual(o.attn["items"][at.fingerprint("alpha", w.waiting_ben)]["cls"], "digest")

    def test_signed_out_is_one_urgent_push_with_a_why(self):
        o = self.o
        o.enter_signed_out("no token")
        o.signed_out = None
        o.signout_push_t = 0                                            # even if the old gap allowed another one
        o.enter_signed_out("no token")                                  # same episode key still open in attn
        self.assertEqual(len(self.pushed), 1)
        self.assertEqual([e["why"] for e in self.log_events("push")], ["urgent:signed-out"])

    def test_restart_keeps_attn_and_never_repushes(self):
        o = self.o
        w = o.workers["alpha"]
        w.waiting_ben, w.ask_kind = "Approve the price change by 3pm today?", "ben"
        o._push_hand("alpha", "Ada", w.waiting_ben)
        self.assertEqual(len(self.pushed), 1)
        o.save()
        o2 = office.Office(o.roles, home=o.home)
        w2 = o2.workers["alpha"]
        self.assertEqual(w2.waiting_ben, w.waiting_ben)
        o2.attn_tick()                                                  # re-registers nothing, pushes nothing
        o2._push_hand("alpha", "Ada", w2.waiting_ben)
        self.assertEqual(len(self.pushed), 1)
        self.assertEqual(set(o2.attn["items"]), set(o.attn["items"]))
        self.assertEqual([i["notified_at"] for i in o2.attn["items"].values()], [i["notified_at"] for i in o.attn["items"].values()])

    def test_attn_tick_registers_questions_found_open_after_an_upgrade(self):
        o = self.o
        o.workers["alpha"].waiting_ben = "Which colour?"
        o.workers["alpha"].ask_kind = "ben"
        self.assertEqual(o.attn["items"], {})
        t = time.mktime((2026, 12, 1, 3, 0, 0, 0, 0, -1))
        o.broker.clock = lambda: t                    # 03:00: no digest window is open, whenever this test runs
        o.attn_tick()
        self.assertEqual(len(o.attn["items"]), 1)
        self.assertEqual(self.pushed, [])

    def quiet(self, hours, at=13):
        """The last run ended `hours` ago and it is `at` o'clock now."""
        lt = list(time.localtime())
        lt[3:6], t = [at, 0, 0], None
        t = time.mktime(tuple(lt[:8]) + (-1,))
        real, office.now = office.now, lambda: t
        self.addCleanup(setattr, office, "now", real)
        for w in self.o.workers.values():
            w.last_end = t - hours * 3600
        return t

    def test_a_long_quiet_stretch_is_told_once_with_the_reason(self):
        self.o.cfg["self_start"] = False
        t = self.quiet(11)
        self.assertIsNone(self.o.idle_tick())
        self.quiet(13, at=3)
        self.assertIsNone(self.o.idle_tick())                      # never at night
        self.quiet(13)
        self.o.workers["beta"].held = True
        self.o.workers["beta"].inbox.append("what are you on hold for?")
        self.o.idle_tick()
        self.assertEqual(len(self.pushed), 1)
        self.assertIn("nothing has run for 13 hours", self.pushed[0][0])
        self.assertIn("On hold with a message waiting", self.pushed[0][1])
        self.assertIn("Self-starts are off", self.pushed[0][1])
        self.o.idle_tick()
        self.assertEqual(len(self.pushed), 1)
        o2 = office.Office(self.o.roles, home=self.o.home)         # a restart does not tell him again
        self.assertEqual(o2.idle_told, self.o.idle_told)
        for w in self.o.workers.values():                          # something ran: the next stretch is a new one
            w.last_end = office.now() - 60
        self.o.idle_tick()
        self.assertIsNone(self.o.idle_told)

    def test_ready_work_that_does_not_start_is_told_after_three_hours(self):
        self.quiet(4)
        self.assertIsNone(self.o.idle_tick())
        self.o.backlog_add("alpha", "Draw the map")
        self.o.idle_tick()
        self.assertIn("Ready but not started", self.pushed[0][1])

    def test_a_pause_or_a_zero_setting_is_not_an_alarm(self):
        self.quiet(50)
        self.o.cfg["idle_alarm_h"] = 0
        self.assertIsNone(self.o.idle_tick())
        self.o.cfg["idle_alarm_h"] = 12
        (self.o.home / "PAUSE").write_text("")
        self.assertIsNone(self.o.idle_tick())
        self.assertEqual(self.pushed, [])

    def test_snapshot_has_attn(self):
        snap = self.o.snapshot()
        self.assertEqual(snap["attn"]["open"]["digest"], 0)
        json.dumps(snap["attn"])

    def test_old_state_without_attn_loads(self):
        o = self.o
        o.save()
        st = json.loads((o.home / "state.json").read_text())
        st.pop("attn")
        (o.home / "state.json").write_text(json.dumps(st))
        o2 = office.Office(o.roles, home=o.home)
        self.assertEqual(o2.attn["items"], {})


if __name__ == "__main__":
    unittest.main()
