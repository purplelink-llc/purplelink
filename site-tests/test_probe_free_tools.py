"""scripts/probe_free_tools.py: summary, threshold and pacing logic on recorded responses. No live calls."""
import base64
import contextlib
import copy
import io
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import probe_free_tools as P  # noqa: E402

FIXTURE = json.loads((ROOT / "site-tests" / "fixtures" / "probe_free_tools" / "live-2026-12-03.json").read_text())
LIVE = FIXTURE["responses"]
LOOKUP_TOOLS = ("bib-validator", "bib-builder", "citation-check")
CLASSIFY = {name: (classify, expected) for name, _url, _build, classify, expected in P.TOOLS}


def _body(rec):
    if "json" in rec:
        return json.dumps(rec["json"]).encode()
    return base64.b64decode(rec["head_b64"])


def classify(tool, rec=None, status=None, ctype=None, body=None):
    rec = rec if rec is not None else LIVE[tool]
    fn, expected = CLASSIFY[tool]
    return fn(rec["status"] if status is None else status,
              rec["content_type"] if ctype is None else ctype,
              _body(rec) if body is None else body, expected)


def with_json(tool, mutate):
    rec = copy.deepcopy(LIVE[tool])
    mutate(rec["json"])
    return rec


class RecordedLiveRun(unittest.TestCase):
    def test_every_tool_answered_every_item_on_the_recorded_run(self):
        for tool in P.TOOL_NAMES:
            with self.subTest(tool=tool):
                c = classify(tool)
                self.assertIsNone(c["error"])
                self.assertEqual((c["answered"], c["unchecked"], c["errors"]), (CLASSIFY[tool][1], 0, 0))

    def test_the_fake_reference_is_answered_as_not_found_by_every_lookup_tool(self):
        self.assertIn(P.FAKE_DOI, P.PROBE_BIB)
        self.assertIn(P.FAKE_DOI, P.PROBE_IDS)
        for tool in LOOKUP_TOOLS:
            with self.subTest(tool=tool):
                self.assertEqual(classify(tool)["not_found"], 1)
        fake = next(e for e in LIVE["bib-validator"]["json"]["entries"] if e["doi"] == P.FAKE_DOI)
        self.assertIs(fake["doi_ok"], False)
        fake = next(e for e in LIVE["bib-builder"]["json"]["entries"] if e["id"] == P.FAKE_DOI)
        self.assertEqual(fake["status"], "not_found")
        fake = LIVE["citation-check"]["json"]["result"]["structuredContent"]["results"][-1]
        self.assertIn(fake["status"], ("not_found", "likely_hallucinated"))

    def test_not_found_never_counts_toward_the_threshold(self):
        s = [P.summarize(t, 200, 0.5, classify(t)) for t in LOOKUP_TOOLS]
        self.assertTrue(all(x["not_found"] == 1 for x in s))
        self.assertEqual(P.verdict(s, 0), (0, []))

    def test_recorded_run_passes_the_strictest_threshold(self):
        s = [P.summarize(t, LIVE[t]["status"], 0.5, classify(t)) for t in P.TOOL_NAMES]
        self.assertEqual(P.verdict(s, 0), (0, []))


class Degraded(unittest.TestCase):
    def test_validate_bib_crossref_not_run_is_unchecked(self):
        rec = with_json("bib-validator", lambda d: d["entries"][0].update(crossref_confidence=None))
        self.assertEqual(classify("bib-validator", rec)["unchecked"], 1)

    def test_validate_bib_doi_check_not_finished_is_unchecked(self):
        rec = with_json("bib-validator", lambda d: d["entries"][1].update(doi_ok=None))
        self.assertEqual(classify("bib-validator", rec)["unchecked"], 1)

    def test_validate_bib_dead_doi_and_poor_match_are_answers(self):
        def mutate(d):
            d["entries"][0].update(doi_ok=False, doi_status=404)
            d["entries"][1].update(crossref_confidence=0.2)
        c = classify("bib-validator", with_json("bib-validator", mutate))
        self.assertEqual((c["answered"], c["not_found"], c["unchecked"], c["errors"]), (3, 3, 0, 0))

    def test_validate_bib_missing_entry_counts_as_unchecked(self):
        rec = with_json("bib-validator", lambda d: d["entries"].pop())
        self.assertEqual(classify("bib-validator", rec)["unchecked"], 1)

    def test_bib_builder_error_is_an_error_and_not_found_is_an_answer(self):
        def mutate(d):
            d["entries"][0].update(status="error", bib=None)
            d["entries"][1].update(status="not_found", bib=None)
        c = classify("bib-builder", with_json("bib-builder", mutate))
        self.assertEqual((c["answered"], c["not_found"], c["unchecked"], c["errors"]), (3, 2, 0, 1))

    def test_citation_check_statuses(self):
        def mutate(d):
            d["result"]["structuredContent"]["results"][0]["status"] = "lookup_incomplete"
            d["result"]["structuredContent"]["results"][1]["status"] = "lookup_failed"
        c = classify("citation-check", with_json("citation-check", mutate))
        self.assertEqual((c["answered"], c["not_found"], c["unchecked"], c["errors"]), (1, 1, 1, 1))

    def test_citation_check_tool_error_and_jsonrpc_error_are_errors(self):
        rec = with_json("citation-check", lambda d: d["result"].update(isError=True))
        self.assertEqual(classify("citation-check", rec)["error"], "tool returned isError")
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "error": {"code": -32602, "message": "Unknown tool"}}).encode()
        self.assertIn("Unknown tool", classify("citation-check", body=body)["error"])

    def test_rate_limited_and_server_errors_are_errors_for_every_tool(self):
        for tool in P.TOOL_NAMES:
            for status in (429, 500, 502):
                with self.subTest(tool=tool, status=status):
                    c = classify(tool, status=status, ctype="application/json", body=b'{"error":"rate_limited"}')
                    self.assertEqual(c["error"], f"HTTP {status}")
                    self.assertEqual(c["answered"], 0)

    def test_file_tools_reject_a_json_error_served_with_200(self):
        for tool in ("latex-to-pdf", "equation-renderer"):
            with self.subTest(tool=tool):
                c = classify(tool, ctype="application/json", body=b'{"error":"compile_failed"}')
                self.assertIsNotNone(c["error"])

    def test_unparseable_json_is_an_error(self):
        for tool in ("bib-validator", "bib-builder", "citation-check"):
            with self.subTest(tool=tool):
                self.assertEqual(classify(tool, body=b"<html>gateway</html>")["error"], "unexpected response")


class Threshold(unittest.TestCase):
    def s(self, **kw):
        base = {"tool": "bib-validator", "status": 200, "latency_ms": 10, "answered": 2, "not_found": 0,
                "unchecked": 0, "errors": 0, "error": None}
        return {**base, **kw}

    def test_missing_items_are_summed_and_compared_per_tool(self):
        one_each = self.s(answered=0, unchecked=1, errors=1)
        self.assertEqual(P.verdict([one_each], 1)[0], 1)
        self.assertEqual(P.verdict([one_each], 2), (0, []))

    def test_threshold_is_per_tool_not_summed_across_tools(self):
        a, b = self.s(tool="bib-builder", unchecked=1), self.s(tool="citation-check", errors=1)
        self.assertEqual(P.verdict([a, b], 1), (0, []))

    def test_errors_fail_whatever_the_threshold(self):
        code, reasons = P.verdict([self.s(status=429, error="HTTP 429", answered=0)], 99)
        self.assertEqual((code, reasons), (1, ["bib-validator: HTTP 429"]))
        self.assertEqual(P.verdict([self.s(status=0, error="TimeoutError: timed out")], 99)[0], 1)

    def test_failure_reason_names_tool_and_counts(self):
        _code, reasons = P.verdict([self.s(unchecked=2)], 0)
        self.assertEqual(reasons, ["bib-validator: 2 unchecked + 0 errors > 0"])

    def test_many_not_found_answers_still_pass(self):
        self.assertEqual(P.verdict([self.s(answered=3, not_found=3)], 0), (0, []))


class FakeClock:
    def __init__(self):
        self.t, self.sleeps, self.starts = 100.0, [], []

    def clock(self):
        return self.t

    def sleep(self, s):
        self.sleeps.append(s)
        self.t += s


class Run(unittest.TestCase):
    def fake_post(self, clk, fast=0.2, fail=()):
        def post(url, body, ctype):
            clk.starts.append(clk.t)
            name = next(t[0] for t in P.TOOLS if t[1] == url)
            if name in fail:
                raise TimeoutError("timed out")
            clk.t += fast
            rec = LIVE[name]
            return rec["status"], rec["content_type"], _body(rec)
        return post

    def test_requests_start_at_least_one_second_apart(self):
        clk = FakeClock()
        out = P.run(P.TOOL_NAMES, post=self.fake_post(clk), clock=clk.clock, sleep=clk.sleep)
        self.assertEqual([s["tool"] for s in out], P.TOOL_NAMES)
        gaps = [b - a for a, b in zip(clk.starts, clk.starts[1:])]
        self.assertTrue(all(g >= P.MIN_INTERVAL_SECONDS - 1e-9 for g in gaps), gaps)

    def test_no_extra_wait_after_a_slow_request(self):
        clk = FakeClock()
        P.run(P.TOOL_NAMES, post=self.fake_post(clk, fast=3.0), clock=clk.clock, sleep=clk.sleep)
        self.assertEqual(clk.sleeps, [0.0] * (len(P.TOOL_NAMES) - 1))

    def test_unreachable_tool_is_an_error_and_the_rest_still_run(self):
        clk = FakeClock()
        out = P.run(P.TOOL_NAMES, post=self.fake_post(clk, fail=("bib-builder",)), clock=clk.clock, sleep=clk.sleep)
        bad = next(s for s in out if s["tool"] == "bib-builder")
        self.assertEqual((bad["status"], bad["error"]), (0, "TimeoutError: timed out"))
        self.assertEqual(sum(1 for s in out if s["error"] is None), len(P.TOOL_NAMES) - 1)

    def test_only_selects_tools(self):
        clk = FakeClock()
        out = P.run(["citation-check"], post=self.fake_post(clk), clock=clk.clock, sleep=clk.sleep)
        self.assertEqual([s["tool"] for s in out], ["citation-check"])

    def test_main_prints_json_and_exits_by_verdict(self):
        canned = [P.summarize("bib-builder", 200, 0.1, {**P._empty(), "answered": 2, "unchecked": 1})]
        real_run = P.run
        try:
            P.run = lambda names: canned
            for flag, code in (("0", 1), ("1", 0)):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    self.assertEqual(P.main(["--max-missing", flag]), code)
                self.assertEqual(json.loads(buf.getvalue())["ok"], code == 0)
        finally:
            P.run = real_run

    def test_refuses_hosts_that_are_not_ours(self):
        with self.assertRaises(ValueError):
            P._post("https://api.crossref.org/works", b"", "application/json")


class UserAgentIsSkippedByEveryCounter(unittest.TestCase):
    """The probe's user agent must match each bot filter in netlify/, so it can never become a visit or a download."""

    def regex_literal(self, rel, name):
        src = (ROOT / rel).read_text()
        m = re.search(r"const " + name + r" = /(.+?)/([a-z]*);", src)
        self.assertIsNotNone(m, f"{name} not found in {rel}")
        return re.compile(m.group(1), re.I if "i" in m.group(2) else 0)

    def test_ua_names_the_probe_and_says_bot(self):
        self.assertIn("purplelink-probe bot", P.USER_AGENT)

    def test_literal_filters_match(self):
        for rel, name in (("netlify/functions/track.mjs", "BOT_RE"), ("netlify/functions/signal.mjs", "BOT_RE"),
                          ("netlify/lib/visitor.mjs", "BOT_UA"), ("netlify/lib/download-counts.mjs", "CRAWLER_UA")):
            with self.subTest(file=rel):
                self.assertRegex(P.USER_AGENT, self.regex_literal(rel, name))

    def test_wallpaper_filter_matches(self):
        src = (ROOT / "netlify/functions/wallpaper-download.mjs").read_text()
        m = re.search(r"const BOT_UA = new RegExp\((.+?),\s*\"i\",?\s*\)", src, re.S)
        self.assertIsNotNone(m)
        pattern = "".join(re.findall(r'"((?:[^"\\]|\\.)*)"', m.group(1)))
        self.assertRegex(P.USER_AGENT, re.compile(pattern, re.I))


if __name__ == "__main__":
    unittest.main()
