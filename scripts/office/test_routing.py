"""Tests for routing.py and its call sites: the capability registry, router validation, proposal owners and
ASK/HANDOFF targets. A fake `claude` stands in for the CLI (see test_office.py); nothing touches the real office home."""
import json
import os
import sys
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_office as T  # noqa: E402  (sets the OFFICE_* temp environment before office is imported)
import autopilot as ap  # noqa: E402
import office  # noqa: E402
import routing as R  # noqa: E402

BRIEFS = {
    "scholar": ("Oskar", "Academic research", "You are Oskar. You write and review papers and grant text.\n"
                "Draft only. Never send email or post anything."),
    "growth": ("Juno", "Growth and marketing", "You are Juno, growth and marketing: audiences, outreach, directories, "
               "Outbound Veil marketing and launch plans. Draft only. Never post, send or spend."),
    "channels": ("Bo", "Channels and long-form", "You are Bo, the channels worker for YouTube and Instagram: titles, "
                 "thumbnails, descriptions and upload checklists for videos. Draft and fix on a branch; never upload, "
                 "post or change channel settings."),
    "docs": ("Dot", "Documentation", "You are Dot. You write help pages and docs for the apps."),
}


def roles_dir():
    d = T.TMP / "routing-roles"
    d.mkdir(exist_ok=True)
    for rid, (name, title, brief) in BRIEFS.items():
        (d / f"{rid}.md").write_text(f"---\nid: {rid}\nname: {name}\ntitle: {title}\nhue: 100\ncwd: {T.TMP}\n"
                                     f"tools: Read, Bash(ls:*)\nshifts: S {rid}\nqueue_jobs: j-{rid}\n---\n{brief}\n")
    return d


def registry():
    return R.build_registry(office.load_roles(roles_dir()))


class RegistryTests(unittest.TestCase):
    def test_never_is_derived_from_the_brief_and_draft_only(self):
        reg = registry()
        self.assertEqual(set(reg["channels"]["never"]), {"upload", "post"})
        self.assertEqual(set(reg["growth"]["never"]), {"post", "send", "spend", "publish", "merge", "signup"})
        self.assertIn("send", reg["scholar"]["never"])
        self.assertEqual(reg["docs"]["never"], [])
        self.assertIn("bo", reg["channels"]["aliases"])
        self.assertIn("long-form", reg["channels"]["aliases"])
        self.assertIn("youtube", reg["channels"]["keywords"])

    def test_frontmatter_can_and_never(self):
        roles = {"x": {"id": "x", "name": "Xan", "title": "Poster", "brief": "Draft only. Never post.",
                       "never": "merge, upload", "can": "post"}}
        w = R.build_registry(roles)["x"]
        self.assertIn("merge", w["never"])
        self.assertIn("upload", w["never"])
        self.assertNotIn("post", w["never"])         # an explicit can: lifts a derived ban, not a stated never:

    def test_conditional_rules_are_not_bans(self):
        self.assertEqual(R.derive_never("Never ship a release unless the task says so."), set())

    def test_task_caps_reads_instructions_not_topics(self):
        self.assertEqual(R.task_caps("Upload the 3 videos to YouTube"), {"upload"})
        self.assertEqual(R.task_caps("Write the copy and post it to Bluesky"), {"post"})
        self.assertEqual(R.task_caps("Prepare titles and a checklist for uploading 3 videos. Do not upload them."), set())
        self.assertEqual(R.task_caps("Draft the reply. Never post, send or publish it."), set())
        self.assertEqual(R.task_caps("Review the post and send feedback to Ben"), set())
        self.assertEqual(R.task_caps("Draft a post-mortem of the launch"), set())


class ValidationTests(unittest.TestCase):
    ROLES = {rid: v[0] for rid, v in BRIEFS.items()}

    def parse(self, payload):
        return ap.parse_routing(json.dumps(payload), self.ROLES, registry())

    def test_bo_upload_becomes_prep_plus_a_step_for_ben(self):
        r = self.parse({"status": "ok", "ben_steps": ["Upload the 3 videos to YouTube"],
                        "assignments": [{"role": "channels", "task": "Write titles, descriptions and an upload "
                                         "checklist for the 3 videos", "why": "owns the channel"}]})
        self.assertEqual([x["role"] for x in r["routes"]], ["channels"])
        self.assertEqual(r["ben_steps"], ["Upload the 3 videos to YouTube"])
        self.assertEqual((r["status"], r["rejected"]), ("ok", []))

    def test_upload_task_for_bo_is_dropped_with_a_reason(self):
        r = self.parse({"assignments": [{"role": "channels", "task": "Upload the 3 videos to YouTube", "why": "videos"}]})
        self.assertEqual(r["routes"], [])
        self.assertEqual(r["status"], "no_eligible_worker")           # a valid empty answer, not an error
        self.assertEqual(r["rejected"][0]["role"], "channels")
        self.assertIn("never upload", r["rejected"][0]["why"])
        self.assertTrue(any("channels" in d for d in r["dropped"]))
        r = self.parse({"ben_steps": ["Upload them"], "assignments": [
            {"role": "channels", "task": "Upload the 3 videos to YouTube", "why": ""}]})
        self.assertEqual(r["status"], "ben_only")

    def test_never_list_beats_similarity(self):
        reg = registry()
        text = "Upload the new YouTube videos with titles, thumbnails and descriptions to the channels"
        self.assertGreater(R.score(reg, "channels", text), R.score(reg, "docs", text))
        self.assertFalse(R.eligible(reg, "channels", text))
        self.assertNotIn("channels", [rid for _, rid in R.candidates(reg, text)])
        self.assertIsNone(R.unique_match(reg, text))

    def test_no_eligible_worker_returns_cleanly(self):
        r = self.parse({"status": "no_eligible_worker", "assignments": []})
        self.assertEqual((r["routes"], r["status"]), ([], "no_eligible_worker"))
        r = self.parse({"status": "needs_input", "question": "Which product is Veil for?", "assignments": []})
        self.assertEqual((r["status"], r["question"]), ("needs_input", "Which product is Veil for?"))
        self.assertEqual(self.parse({"status": "nonsense", "assignments": []})["status"], "ok")
        # without a registry nothing is validated (old callers)
        old = ap.parse_routing(json.dumps({"assignments": [{"role": "channels", "task": "Upload it", "why": ""}]}),
                               self.ROLES)
        self.assertEqual(len(old["routes"]), 1)

    def test_resolve_owner_precedence(self):
        reg = registry()
        text = "Plan Outbound Veil marketing outreach and find audiences"
        # Ben's explicit pick wins when eligible, and errors when not
        self.assertEqual(R.resolve_owner(reg, text, pick="docs")["owner"], "docs")
        bad = R.resolve_owner(reg, "Upload the video to YouTube", pick="channels")
        self.assertIsNone(bad["owner"])
        self.assertIn("never list", bad["error"])
        # the project owner beats the recipient
        projects = {"veil": {"id": "veil", "name": "Outbound Veil", "members": ["growth", "docs"], "owner": "docs"}}
        r = R.resolve_owner(reg, text, recipient="growth", projects=projects)
        self.assertEqual((r["owner"], r["by"]), ("docs", "project"))
        # the named recipient, if able
        r = R.resolve_owner(reg, text, recipient="docs", proposer="scholar")
        self.assertEqual((r["owner"], r["by"]), ("docs", "recipient"))
        # the proposer gets no preference: Oskar proposing Veil marketing for himself resolves to Juno
        r = R.resolve_owner(reg, text, proposer="scholar", recipient=None)
        self.assertEqual((r["owner"], r["by"]), ("growth", "match"))
        # an ineligible recipient is skipped (no silent send)
        r = R.resolve_owner(reg, "Upload the video to YouTube", recipient="channels")
        self.assertIsNone(r["owner"])
        self.assertEqual(r["why"], "pick an owner")

    def test_links_to_unknown_names(self):
        reg = registry()
        for name in ("manager", "game-designer"):
            self.assertEqual(R.check_link(reg, name, "do it")[0], "unknown")
        self.assertEqual(R.check_link(reg, "Juno", "do it"), ("ok", "growth"))
        self.assertEqual(R.check_link(reg, "growth", "do it"), ("ok", "growth"))
        self.assertEqual(R.check_link(reg, "channels", "Upload the video")[0], "blocked")
        self.assertEqual(R.check_link(reg, "channels", "Is the video ready to upload?", "ask")[0], "ok")


class OfficeRoutingTests(T.Base):
    def setUp(self):
        T.write_fake()
        os.environ.pop("FAKE_SRC", None)
        home = T.TMP / f"home-routing-{self._testMethodName}"
        self.o = office.Office(office.load_roles(roles_dir()), home=home)
        self.o.cfg["self_start"] = False

    def events(self, ev):
        return [json.loads(l) for l in (self.o.home / "log.jsonl").read_text().splitlines() if f'"{ev}"' in l]

    def route(self, payload):
        os.environ["FAKE_VERDICT"] = json.dumps(payload)
        try:
            return self.o.route_idea("upload three videos to the channel")
        finally:
            os.environ.pop("FAKE_VERDICT")

    def finish(self, rid, reply):
        w = self.o.workers[rid]
        n = len(self.o.done)
        self.o.assign(rid, f"SAY[{reply}]SAY")
        self.assertTrue(T.wait(lambda: len(self.o.done) > n and not w.running))

    def test_router_prompt_and_roster_carry_never_lists(self):
        self.assertIn("channels | Bo |", self.o.roster())
        self.assertIn("never: post, upload", self.o.roster())
        self.assertIn("ben_steps", office.ROUTER_PROMPT)
        self.assertNotIn("Never answer that nothing fits", office.ROUTER_PROMPT)

    def test_idea_bo_upload_prepares_and_hands_the_upload_to_ben(self):
        idea = self.route({"status": "ok", "ben_steps": ["Upload the 3 videos to YouTube"], "assignments": [
            {"role": "channels", "task": "Write titles, descriptions and an upload checklist", "why": "channels"}]})
        self.assertEqual([x["role"] for x in idea["routes"]], ["channels"])
        self.assertEqual(idea["ben_steps"], ["Upload the 3 videos to YouTube"])
        self.assertEqual(idea["answer"], "ok")

    def test_idea_with_only_a_banned_task_is_a_clean_empty_answer_and_logged(self):
        idea = self.route({"assignments": [{"role": "channels", "task": "Upload the 3 videos to YouTube", "why": ""}]})
        self.assertEqual((idea["routes"], idea["answer"]), ([], "no_eligible_worker"))
        self.assertIn("never upload", idea["none"])
        self.assertEqual(self.events("route-reject")[0]["role"], "channels")
        with self.assertRaises(ValueError):
            self.o.send_idea(idea["id"], [])
        idea = self.route({"status": "needs_input", "question": "Which channel?", "assignments": []})
        self.assertEqual((idea["answer"], idea["none"]), ("needs_input", "Which channel?"))

    def test_legacy_bare_none_is_still_an_error(self):
        with self.assertRaises(ValueError):
            self.route({"assignments": [], "none": "a level designer"})

    def test_oskar_veil_proposal_resolves_to_juno_and_is_not_auto_approved(self):
        self.finish("scholar", "ok\\nPROPOSE: Outbound Veil outreach :: Find audiences and directories for Outbound "
                               "Veil marketing outreach")
        p = self.o.snapshot()["proposals"][0]
        self.assertEqual((p["from_role"], p["owner"]), ("scholar", "growth"))     # not Oskar, though he proposed it
        self.assertTrue(p["owner_why"])
        self.assertEqual(p["status"], "pending")
        self.assertIn("belongs to Juno", p["held_why"])
        self.assertFalse(self.o.backlog("scholar"))                              # nothing went to the proposer
        self.assertEqual(self.events("proposal-owner")[-1]["owner"], "growth")
        self.o.proposal_action("approve", p["id"])
        self.assertEqual(self.o.proposals[-1]["role"], "growth")
        w = self.o.workers["growth"]
        self.assertTrue(T.wait(lambda: w.runs and not w.running))
        self.assertIn("Outbound Veil", w.last_result["task"])
        self.assertTrue(any(e.get("phase") == "approve" and e["owner"] == "growth" for e in self.events("proposal-owner")))

    def test_proposal_with_no_owner_asks_ben_to_pick_and_cannot_bypass_validation(self):
        self.finish("scholar", "ok\\nPROPOSE [channels]: Put the video up :: Upload the launch video to YouTube")
        p = self.o.snapshot()["proposals"][0]
        self.assertIsNone(p["owner"])
        self.assertEqual(p["owner_why"], "pick an owner")
        with self.assertRaises(ValueError) as e:
            self.o.proposal_action("approve", p["id"])                    # no silent send to the recipient
        self.assertIn("pick an owner", str(e.exception))
        with self.assertRaises(ValueError) as e:
            self.o.proposal_action("approve", p["id"], "channels")        # nor Ben's pick of a barred worker
        self.assertIn("never list", str(e.exception))
        self.assertEqual(self.o.proposals[-1]["status"], "pending")
        self.assertEqual(self.o.workers["channels"].runs, 0)
        self.o.proposal_action("approve", p["id"], "docs")                # an eligible pick goes through
        self.assertEqual(self.o.proposals[-1]["role"], "docs")

    def test_unknown_ask_and_handoff_targets_are_never_queued(self):
        self.finish("scholar", "done\\nASK manager: should I carry on?\\nHANDOFF game-designer: design the level")
        d = self.o.done[-1]
        self.assertEqual(len(d["links"]), 2)
        self.assertTrue(all("refused" in x and "no worker called" in x for x in d["links"]))
        self.assertTrue(all(not self.o.backlog(rid) for rid in self.o.roles))
        self.assertTrue(all(w.runs == 1 or w.runs == 0 for w in self.o.workers.values()))
        self.assertEqual(len(self.events("route-reject")), 2)
        self.assertEqual(len([t for t in self.o.links if t["state"] == "waiting"]), 0)

    def test_handoff_that_needs_a_banned_action_is_refused_but_non_partner_known_targets_keep_proposing(self):
        self.finish("scholar", "done\\nHANDOFF channels: Upload the paper video to YouTube")
        self.assertIn("refused", self.o.done[-1]["links"][0])
        self.assertIn("never upload", self.o.done[-1]["links"][0])
        self.assertFalse(self.o.backlog("channels"))
        self.finish("scholar", "done\\nHANDOFF growth: Collect the outreach directories for Veil")
        self.assertIn("proposal", self.o.done[-1]["links"][0])            # known, not a partner: Ben gets a proposal
        self.assertTrue(any(p["title"].startswith("HANDOFF from Oskar") for p in self.o.proposals))


if __name__ == "__main__":
    unittest.main()
