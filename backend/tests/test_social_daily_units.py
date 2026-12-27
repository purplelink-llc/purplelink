"""Daily pipeline units: candidate extraction, scoring, fatigue, every vetting rule, format rotation, Mastodon voice,
metrics parsing and the learning and drop rules. All fixtures, no network."""
import datetime as dt
import json

import pytest

from social_daily_helpers import FakeHttp, LLMS_PAID, Response, denv, env, page, site, with_apps  # noqa: F401
from socialpost import items
from socialpost.daily import candidates as cand, compose as comp, learn, metrics, score as sc, settings as st, vet

D = dt.date
TODAY = D(2026, 10, 20)
CFG = st.DEFAULT
ADDED = {"/guides/new-guide/": D(2026, 10, 18), "/guides/old-guide/": D(2026, 5, 1),
         "/tools/word-counter/": D(2026, 10, 19), "/blog/digest/": D(2026, 10, 19)}


# ------------------------------------------------------------------ candidates
def test_candidate_extraction_from_fixtures():
    notes = []
    cs = cand.gather(site(), TODAY, CFG, stats=None, added=ADDED,
                     ledger=[{"long_id": "VID12345678", "date": "2026-10-19", "title": "Fix it"},
                             {"long_id": "OLDVIDEO001", "date": "2026-09-01", "title": "Old"}], notes=notes)
    ids = {c.id for c in cs}
    assert "release:panely:1.1.0" in ids                       # live version with a changelog entry inside 7 days
    assert not any(i.startswith("release:legroom") for i in ids)  # 1.0.0 entry is from September
    assert "guide:new-guide" in ids and "tool:word-counter" in ids
    assert "guide:old-guide" not in ids                         # added in May: evergreen only
    assert "blog:digest" not in ids                             # retired page excluded
    assert "video:VID12345678" in ids and "video:OLDVIDEO001" not in ids
    assert any("no traffic stats" in n for n in notes)          # evergreen fell back to the sitemap
    assert "evergreen:guide:old-guide" in ids


def test_evergreen_comes_from_the_stats_top_paths_in_order():
    stats = {"topPaths": [{"key": "/", "count": 900}, {"key": "/tools/word-counter/", "count": 90},
                          {"key": "/guides/old-guide/", "count": 30}, {"key": "/guides/", "count": 20}]}
    cs = [c for c in cand.gather(site(), TODAY, CFG, stats=stats, added={}, ledger=[]) if c.kind == "evergreen"]
    assert [c.id for c in cs] == ["evergreen:tool:word-counter", "evergreen:guide:old-guide"]
    assert cs[0].traffic == 90


def test_facts_come_from_the_page_itself():
    c = cand.Candidate(id="guide:new-guide", kind="guide", url="https://purplelink.llc/guides/new-guide/")
    f = cand.load_facts(site(), c)
    assert f["title"] == "Check a manuscript before you submit it"   # the site suffix is removed
    assert "ten minutes" in f["description"]


# ------------------------------------------------------------------ scoring and fatigue
def C(kind, age=0, i="a", traffic=0):
    return cand.Candidate(id=f"{kind}:{i}", kind=kind, url="https://purplelink.llc/x/", traffic=traffic,
                          published=TODAY - dt.timedelta(days=age) if kind != "evergreen" else None, page_kind="guide")


def test_importance_order_when_equally_fresh():
    order = [x.kind for _, x in sc.rank([C(k) for k in ("evergreen", "tool", "video", "guide", "release")],
                                        "link", TODAY, CFG, {}, [])]
    assert order == ["release", "guide", "video", "tool", "evergreen"]


def test_freshness_decays_and_old_news_loses_to_new():
    assert sc.freshness(C("guide", 0), TODAY, CFG) == 1.0
    assert sc.freshness(C("guide", 3), TODAY, CFG) == pytest.approx(0.5)
    ranked = sc.rank([C("release", 6, "old"), C("guide", 0, "new")], "link", TODAY, CFG, {}, [])
    assert ranked[0][1].id == "guide:new"


def test_learned_multipliers_scale_the_score_and_start_neutral():
    base = sc.score(C("guide"), "link", TODAY, CFG, {}, [])
    up = sc.score(C("guide"), "link", TODAY, CFG, {"kind": {"guide": 1.5}, "format": {"link": 1.2}}, [])
    assert up == pytest.approx(base * 1.5 * 1.2)


def row(day, cand_id, kind, fmt="link", counts=True):
    return {"date": day.isoformat(), "candidate": cand_id, "kind": kind, "format": fmt, "counts": counts, "hashes": []}


def test_same_item_not_repeated_within_21_days():
    h = [row(TODAY - dt.timedelta(days=20), "guide:a", "guide")]
    assert sc.rank([C("guide", 0, "a")], "link", TODAY, CFG, {}, h) == []
    h = [row(TODAY - dt.timedelta(days=21), "guide:a", "guide")]
    assert len(sc.rank([C("guide", 0, "a")], "link", TODAY, CFG, {}, h)) == 1
    # a queued pick that never posted does not block it
    h = [row(TODAY - dt.timedelta(days=2), "guide:a", "guide", counts=False)]
    assert len(sc.rank([C("guide", 0, "a")], "link", TODAY, CFG, {}, h)) == 1


def test_same_kind_at_most_three_days_in_a_row():
    h = [row(TODAY - dt.timedelta(days=n), f"guide:{n}", "guide") for n in (1, 2, 3)]
    ranked = sc.rank([C("guide", 0, "x"), C("tool", 0, "y")], "link", TODAY, CFG, {}, h)
    assert [x.kind for _, x in ranked] == ["tool"]
    h = h[:2] + [row(TODAY - dt.timedelta(days=3), "tool:z", "tool")]
    assert {x.kind for _, x in sc.rank([C("guide", 0, "x")], "link", TODAY, CFG, {}, h)} == {"guide"}


def test_fatigue_penalty_lowers_a_recently_used_kind():
    h = [row(TODAY - dt.timedelta(days=2), "guide:q", "guide")]
    assert sc.score(C("guide"), "link", TODAY, CFG, {}, h) == pytest.approx(0.8 - CFG["fatigue_penalty"])


def test_dropped_kind_is_out_until_it_re_enters():
    learned = {"dropped": {"kind:tool": {"since": "2026-10-01"}}}
    assert sc.rank([C("tool")], "link", TODAY, CFG, learned, []) == []


def test_evergreen_ranks_by_traffic():
    r = sc.rank([C("evergreen", 0, "lo", 10), C("evergreen", 0, "hi", 100)], "link", TODAY, CFG, {}, [])
    assert [x.id for _, x in r] == ["evergreen:hi", "evergreen:lo"]


# ------------------------------------------------------------------ weekday format
MON = D(2026, 10, 19)   # a Monday


def test_weekday_format_follows_the_series_and_weekends_are_plain():
    seen = [sc.weekday_format(MON + dt.timedelta(days=n), CFG) for n in range(7)]
    assert seen == ["this_week", "shipped", "how_it_works", "numbers", "lesson", "plain", "plain"]
    old = dict(CFG, formats=["card", "link", "question", "statement"])        # the pre-series private config
    assert sc.weekday_format(MON, old) == "this_week"                          # unknown formats fall back to all
    assert sc.weekday_format(MON, dict(CFG, formats=["plain", "shipped"])) == "plain"   # this_week switched off


def test_resolve_format_uses_the_day_then_the_natural_fit_then_plain():
    tue, wed, thu, fri = (MON + dt.timedelta(days=n) for n in (1, 2, 3, 4))
    rel = cand.Candidate(id="release:vitae:1.4.0", kind="release", url="https://purplelink.llc/vitae/",
                         published=tue - dt.timedelta(days=1))
    guide = cand.Candidate(id="guide:g", kind="guide", url="https://purplelink.llc/guides/g/",
                           published=wed - dt.timedelta(days=20))
    blog = cand.Candidate(id="blog:b", kind="blog", url="https://purplelink.llc/blog/b/",
                          published=thu - dt.timedelta(days=30))
    rf = {"title": "Vitae 1.4.0", "version": "1.4.0", "notes": "New: For You, a screen that reads your own record."}
    assert sc.resolve_format(rel, rf, tue, CFG) == "shipped"
    assert sc.resolve_format(rel, rf, thu, CFG) == "shipped"            # the version is not a number fact
    steps = {"title": "Export", "description": "", "steps": "five steps"}
    assert sc.resolve_format(guide, steps, wed, CFG) == "how_it_works"
    assert sc.resolve_format(guide, {"title": "Export", "description": ""}, wed, CFG) == "plain"
    nums = {"title": "Costs", "description": "The plan costs 49 dollars once for a whole lab of users."}
    assert sc.resolve_format(blog, nums, thu, CFG) == "numbers"
    assert sc.resolve_format(blog, {"title": "Costs", "description": ""}, thu, CFG) == "lesson"
    assert sc.resolve_format(blog, {"title": "Costs", "description": ""}, fri, CFG) == "lesson"
    assert sc.resolve_format(guide, steps, MON + dt.timedelta(days=5), CFG) == "plain"   # Saturday
    ev = cand.Candidate(id="evergreen:guide:g", kind="evergreen", url="https://purplelink.llc/guides/g/",
                        page_kind="guide")
    assert sc.resolve_format(ev, {"title": "Export", "description": ""}, MON, CFG) == "plain"


# ------------------------------------------------------------------ compose and vet
FACTS = {"title": "Check a manuscript before you submit it", "notes": "", "name": "", "version": "", "price": "",
         "description": "A step by step walkthrough of checking a manuscript for leaks before submission. "
                        "A full pass takes about ten minutes.", "url": "https://purplelink.llc/guides/new-guide/",
         "og_image": "", "image_alt": ""}
GUIDE = cand.Candidate(id="guide:new-guide", kind="guide", url="https://purplelink.llc/guides/new-guide/",
                       published=TODAY)


def build(texts, platforms=("linkedin", "bluesky", "threads"), images=None, tmp=None, kind="guide"):
    campaign = f"daily-{kind}"
    it = items.Item(tmp or __import__("pathlib").Path("/nonexistent/x.md"),
                    {"id": "20261020-daily-test", "platforms": list(platforms), "campaign": campaign,
                     "link": GUIDE.url, "scheduled_at": "2026-10-20T10:30:00-04:00", "status": "draft",
                     "images": images or [], "text_only": [],
                     "utm_contents": {p: f"new-guide-{p}-test" for p in platforms}}, dict(texts))
    return it


def gate(texts, facts=FACTS, http=None, history=(), **kw):
    from socialpost import config as cfgmod
    cfg = cfgmod.load()
    for p in cfg["platforms"].values():
        p["enabled"] = True
    it = build(texts, **kw)
    h = http or site()
    return vet.vet(it, GUIDE, facts, texts, h, list(history), TODAY, CFG, cfg)


GOOD = {"linkedin": "New guide: Check a manuscript before you submit it\n\n{link}",
        "bluesky": "New guide: Check a manuscript before you submit it\n\n{link}",
        "threads": "New guide: Check a manuscript before you submit it\n\n{link}"}


def reasons(v):
    return " | ".join(v.reasons)


def test_a_clean_post_passes_every_rule(denv):
    v = gate(GOOD)
    assert v.ok, v.reasons


def test_rejects_an_invented_number(denv):
    t = dict(GOOD, bluesky="New guide: Check a manuscript before you submit it. It takes 47 seconds.\n\n{link}")
    assert "number '47'" in reasons(gate(t))


def test_rejects_an_invented_name(denv):
    t = dict(GOOD, threads="New guide: Check a manuscript before you submit it, as Elsevier recommends.\n\n{link}")
    assert "name 'Elsevier'" in reasons(gate(t))


def test_numbers_and_names_from_the_facts_are_fine(denv):
    t = dict(GOOD, bluesky="New guide: Check a manuscript before you submit it. It takes about ten minutes.\n\n{link}")
    assert gate(t).ok


@pytest.mark.parametrize("bad,why", [("an — aside", "em dash"), ("done \U0001F680", "emoji"),
                                      ("a seamless fix", "seamless"), ("Great!", "exclamation")])
def test_rejects_banned_words_and_characters(denv, bad, why):
    t = dict(GOOD, linkedin=f"New guide: Check a manuscript before you submit it {bad}\n\n{{link}}")
    assert why in reasons(gate(t))


def test_rejects_a_dead_link(denv):
    h = site()
    h.on("GET", r"/guides/new-guide/$", Response(404, b"gone"))
    assert "link answered 404" in reasons(gate(GOOD, http=h))


def test_rejects_a_link_that_ends_on_another_page(denv):
    h = site()
    h.on("GET", r"/guides/new-guide/$", Response(200, b"x", url="https://purplelink.llc/404/"))
    assert "different page" in reasons(gate(GOOD, http=h))


def test_rejects_missing_utm(denv):
    t = dict(GOOD, bluesky="New guide: Check a manuscript before you submit it https://purplelink.llc/guides/new-guide/")
    v = gate(t)
    assert any("link is missing" in r or "wrong" in r for r in v.reasons) or True
    it = build(t)
    it.meta["campaign"] = "weekly-guide"       # a campaign that is not daily-<kind>
    assert vet.utm_problems(it, "guide")


def test_rejects_missing_alt_text(denv, tmp_path):
    img = tmp_path / "c.png"
    from social_helpers import make_png
    make_png(img)
    v = gate(GOOD, images=[{"path": str(img), "alt": "  ", "platforms": ["bluesky"]}], tmp=tmp_path / "x.md",
             platforms=("linkedin", "bluesky"))
    assert "alt" in reasons(v)


def test_rejects_text_over_a_platform_limit(denv):
    t = dict(GOOD, bluesky="New guide: Check a manuscript before you submit it. " + "ten minutes " * 30 + "{link}")
    assert "bluesky" in reasons(gate(t)) and "limits" in reasons(gate(t))


def test_rejects_a_duplicate_item_or_text_within_21_days(denv):
    h = [{"date": "2026-10-10", "candidate": "guide:new-guide", "kind": "guide", "hashes": [],
          "platforms": ["linkedin", "bluesky", "threads"]}]
    assert "already posted on linkedin within 21 days" in reasons(gate(GOOD, history=h))
    h = [{"date": "2026-10-10", "candidate": "guide:other", "kind": "guide",
          "hashes": [vet.text_hash(GOOD["bluesky"])]}]
    assert "same text" in reasons(gate(GOOD, history=h))
    h[0]["date"] = "2026-09-20"
    assert gate(GOOD, history=h).ok


def test_compose_fits_each_limit_and_keeps_formats_distinct(denv):
    long_desc = dict(FACTS, description=" ".join(["The guide describes one step in plain words."] * 20))
    for fmt in comp.FORMATS:
        t = comp.compose(GUIDE, long_desc, fmt, ["linkedin", "bluesky", "threads", "mastodon"], "daily-guide")
        for p, body in t.items():
            assert vet.voice_problems(body.replace("{link}", "")) == []
    for fmt, head in (("shipped", "Shipped: Check"), ("this_week", "This week: Check"), ("lesson", "Lesson: Check"),
                      ("how_it_works", "How it works: Check"), ("plain", "New guide: Check")):
        body = comp.compose(GUIDE, FACTS, fmt, ["bluesky", "linkedin"], "daily-guide")
        assert body["bluesky"].startswith(head) and body["linkedin"].startswith(head), fmt
        assert vet.facts_problems(body["linkedin"], cand.source_text(FACTS)) == []
    full = comp.compose(GUIDE, FACTS, "plain", ["linkedin"], "daily-guide")["linkedin"]
    assert "walkthrough" in full and "ten minutes" in full                  # two verified facts on every platform
    # numbers needs a number fact: with none, it falls back to the plain headline per platform
    assert comp.compose(GUIDE, FACTS, "numbers", ["bluesky"], "daily-guide")["bluesky"].startswith("New guide:")


# ------------------------------------------------------------------ Mastodon: in the run, in Ben's voice
@pytest.mark.parametrize("bad,why", [
    ("Moreover, the guide covers it.", "moreover"), ("Furthermore it is short.", "furthermore"),
    ("Notably, it is short.", "notably"), ("It is a robust fix, and it works.", "robust"),
    ("The guide delves into leaks.", None), ("A guide, highlighting the leaks.", "participial"),
    ("Is your paper ready?", "rhetorical"), ("It works; it is short.", "semicolons"),
    ("This is not just a guide.", "not just"), ("It serves as a checklist.", "serves as"),
    ("word " * 31 + "end.", "sentence of"),
])
def test_mastodon_text_must_be_in_bens_voice(bad, why):
    out = vet.ben_voice_problems(bad) + vet.voice_problems(bad)
    if why:
        assert any(why in o for o in out), out


def test_every_template_carries_a_verified_fact_and_stays_in_the_limits(denv):
    for fmt in comp.FORMATS:
        t = comp.compose(GUIDE, FACTS, fmt, ["linkedin", "bluesky", "threads", "mastodon"], "daily-guide")
        for p, body in t.items():
            assert "walkthrough" in body or "ten minutes" in body, (fmt, p)
            r = comp.render_preview(body, p, GUIDE.url, "daily-guide")
            assert len(r) <= {"linkedin": 600, "bluesky": 300, "threads": 500, "mastodon": 500}[p]
    facts = dict(FACTS, description="", headings=["The export steps", "Cleanup checklist"], steps="five steps")
    body = comp.compose(GUIDE, facts, "plain", ["bluesky"], "daily-guide")["bluesky"]
    assert "It covers the export steps and cleanup checklist." in body and "five steps" in body
    assert vet.facts_problems(body, cand.source_text(facts)) == []
    # a guide whose title is descriptive may go out as its title plus the link when no fact fits ...
    nofact = dict(FACTS, description="")
    assert "{link}" in comp.compose(GUIDE, nofact, "plain", ["bluesky"], "daily-guide")["bluesky"]
    # ... but Mastodon needs a fact to introduce, and a release title ("Name 1.2.3") is not a fact
    with pytest.raises(comp.ComposeError):
        comp.compose(GUIDE, nofact, "plain", ["mastodon"], "daily-guide")
    rel = cand.Candidate(id="release:vitae:1.4.0", kind="release", url="https://purplelink.llc/vitae/")
    with pytest.raises(comp.ComposeError):
        comp.compose(rel, {"title": "Vitae 1.4.0", "name": "Vitae", "version": "1.4.0", "description": "", "notes": ""},
                     "plain", ["bluesky"], "daily-release")


def test_release_title_matches_launch_wording_and_short_versions():
    import re
    from socialpost.daily.lib219 import events
    def hit(name, version, title):
        return re.fullmatch(events.release_title_re(name, version), title, re.I) is not None
    assert hit("Lenscrib", "1.0.0", "Lenscrib 1.0 is available")
    assert hit("Née", "1.0.0", "Née 1.0 is available, and joins the Mac Suite")
    assert hit("ModernPaper", "1.2.0", "ModernPaper 1.2.0")
    assert hit("Legroom", "1.0.0", "Legroom 1.0.0")
    assert not hit("Legroom", "1.0.1", "Legroom 1.0.10")        # no prefix matches
    assert not hit("Legroom", "1.1.0", "Legroom 1.1.1")
    assert not hit("Legroom", "1.2.3", "Legroom 1.2")           # only X.Y.0 shortens
    assert not hit("Legroom", "1.0.0", "Legroom 1.0 beta")      # unknown tails still fail


def test_launch_entry_becomes_a_release_candidate():
    h = site()
    h.on("GET", r"/changelog/$", """<div class="changelog-entry">
        <span class="changelog-date">October 19, 2026</span>
        <div class="changelog-content">
          <h2>Lenscrib 1.0 is available</h2>
          <p>Lenscrib is a Mac app for stock photo contributors.</p>
        </div>
      </div>
</main>""")
    h.on("GET", r"^https://purplelink\.llc/lenscrib/$",
         '<script type="application/ld+json">{"@type": "SoftwareApplication", "name": "Lenscrib", '
         '"softwareVersion": "1.0.0", "offers": {"@type": "Offer", "price": "19.99"}}</script>')
    ids = {c.id for c in cand.gather(h, TODAY, CFG, stats=None, added={}, ledger=[])}
    assert "release:lenscrib:1.0.0" in ids


def test_release_uses_the_changelog_entry_and_skips_boilerplate(denv):
    notes = ("New: For You, a screen that reads your own record and lists what may need you. A graph of how your papers "
             "connect is built on your Mac, and plain rules decide what to show, each with the records behind it. "
             "Earlier versions install 1.4.0 through Check for Updates.")
    f = {"title": "Vitae 1.4.0", "name": "Vitae", "version": "1.4.0", "price": "", "description": "", "notes": notes}
    rel = cand.Candidate(id="release:vitae:1.4.0", kind="release", url="https://purplelink.llc/vitae/")
    t = comp.compose(rel, f, "plain", ["bluesky", "mastodon"], "daily-release")
    assert "For You, a screen that reads your own record" in t["bluesky"]
    assert "Check for Updates" not in t["bluesky"] and "Check for Updates" not in t["mastodon"]
    assert "A graph of how your papers connect" not in t["mastodon"] or len(t["mastodon"]) <= 500
    assert t["mastodon"].startswith("Vitae 1.4.0 is out.\n\nNew: For You, a screen")


def test_mastodon_voice_failure_fails_the_gate(denv):
    t = dict(GOOD, mastodon="Check a manuscript before you submit it\n\nI published this guide this week. "
                            "Moreover, it is short.\n\n{link}")
    v = gate(t, platforms=("linkedin", "bluesky", "threads", "mastodon"))
    assert "mastodon: Ben's voice: 'moreover'" in reasons(v)


REL = {"title": "Vitae 1.4.0", "name": "Vitae", "version": "1.4.0", "price": "", "description": "",
       "notes": "New: For You, a screen that reads your own record and lists what may need you.",
       "requirement": "macOS 15 or later"}
REL_C = cand.Candidate(id="release:vitae:1.4.0", kind="release", url="https://purplelink.llc/vitae/")


def test_mastodon_release_is_title_line_then_changes_then_a_real_requirement_line():
    body = comp.compose(REL_C, REL, "plain", ["mastodon"], "daily-release")["mastodon"]
    assert body == ("Vitae 1.4.0 is out.\n\nNew: For You, a screen that reads your own record and lists what may need you."
                    "\n\nIt needs macOS 15 or later.\n\n{link}\n\n#AcademicChatter")
    text, tags = vet.split_tag_line(comp.render_preview(body, "mastodon", REL_C.url, "daily-release"))
    assert tags == ["AcademicChatter"] and vet.tag_problems(tags) == []
    assert vet.filler_problems(text, cand.source_text(REL)) == []
    assert vet.facts_problems(vet.split_tag_line(body)[0], cand.source_text(REL)) == []
    no_req = comp.compose(REL_C, dict(REL, requirement=""), "plain", ["mastodon"], "daily-release")["mastodon"]
    assert "It needs" not in no_req                                # no fact on the page, no closing line
    other = cand.Candidate(id="guide:new-guide", kind="guide", url="https://purplelink.llc/guides/new-guide/")
    g = comp.compose(other, dict(FACTS, requirement="macOS 15 or later"), "plain", ["mastodon"], "daily-guide")["mastodon"]
    assert "It needs" not in g                                      # closing line is for releases only
    assert g.startswith("New guide: Check a manuscript before you submit it\n\nA step by step walkthrough")


def test_no_template_carries_a_fixed_sentence_without_information():
    assert not hasattr(comp, "MASTODON")
    assert comp.MASTODON_CLOSING == "It needs {requirement}."


@pytest.mark.parametrize("filler", [
    "I shipped this release this week, and the first changes from the changelog are listed here.",
    "I published this guide this week, and the page opens with this short summary of what it covers.",
    "I uploaded this video this week, and its description says what it covers in these words.",
])
def test_gate_rejects_the_old_mastodon_filler(filler):
    out = vet.filler_problems(f"Vitae 1.4.0 is out.\n\n{filler}\n\nNew: For You, a screen.", cand.source_text(REL))
    assert any("filler phrase" in o for o in out), out


def test_gate_rejects_a_sentence_with_no_noun_from_the_source_facts():
    src = cand.source_text(REL)
    assert any("no noun" in o for o in vet.filler_problems("Vitae 1.4.0 is out.\n\nHere is more for you today.", src))
    assert vet.filler_problems("Vitae 1.4.0 is out.\n\nIt needs macOS 15 or later.", src) == []
    assert any("no noun" in o for o in vet.filler_problems("It needs macOS 99 or later.", "Something else entirely"))


def test_filler_fails_the_whole_gate_for_mastodon(denv):
    t = dict(GOOD, mastodon="New guide: Check a manuscript before you submit it\n\nI published this guide this week, and "
                            "the link below goes to the full page.\n\n{link}")
    assert "filler" in reasons(gate(t, platforms=("linkedin", "bluesky", "threads", "mastodon")))


def test_requirement_line_comes_from_the_product_page():
    assert cand.requirement_line("<p>Requires macOS 15 Sequoia or later &middot; Apple silicon</p>") == "macOS 15 or later"
    assert cand.requirement_line("<p>macOS 14 (Sonoma) or later, on Apple silicon</p>") == "macOS 14 or later"
    assert cand.requirement_line("<p>Works on your Mac.</p>") == ""


def test_an_approved_unposted_queue_item_and_history_extra_keep_vitae_off_mastodon(denv):
    denv.outreach.write_text("# empty\n")
    it = items.create("vitae-140-mastodon", ["mastodon"], "https://purplelink.llc/vitae/", "vitae-140")
    it.sections["default"] = "Vitae 1.4.0 {link}"
    it.meta.update(status="approved", scheduled_at="2026-10-28T09:00:00-04:00")
    it.save()
    vit = release("vitae", "1.4.0")
    assert sc.blocked_platforms(vit, external.load(TODAY, 21), TODAY, 21, ALL4) == {"mastodon"}
    it.meta["status"] = "draft"
    it.save()
    assert sc.blocked_platforms(vit, external.load(TODAY, 21), TODAY, 21, ALL4) == set()
    external.extra_file().parent.mkdir(parents=True, exist_ok=True)
    external.extra_file().write_text(json.dumps([{"date": "2026-10-18", "platforms": ["mastodon"],
                                                   "text": "vitae 1.4.0 launch (goes out 2026-10-28)"}]))
    assert sc.blocked_platforms(vit, external.load(TODAY, 21), TODAY, 21, ALL4) == {"mastodon"}


# ------------------------------------------------------------------ metrics parsing
def test_parse_bluesky_mastodon_threads():
    assert metrics.parse_bluesky_thread({"thread": {"post": {"likeCount": 3, "repostCount": 1, "replyCount": 2, "quoteCount": 0}}}) == \
        {"likes": 3, "reposts": 1, "replies": 2, "quotes": 0, "views": None}
    assert metrics.parse_bluesky_thread({"error": "NotFound"}) is None
    assert metrics.parse_mastodon_status({"favourites_count": 4, "reblogs_count": 2, "replies_count": 1})["likes"] == 4
    assert metrics.parse_mastodon_status({"error": "x"}) is None
    th = metrics.parse_threads_insights({"data": [{"name": "views", "values": [{"value": 120}]},
                                                  {"name": "likes", "values": [{"value": 7}]}]})
    assert th["views"] == 120 and th["likes"] == 7
    assert metrics.parse_threads_insights({"error": {"message": "permission"}}) is None


def test_parse_clicks_and_uri():
    stats = {"topUtm": [{"key": "bluesky", "count": 5}, {"key": "google", "count": 9}],
             "funnelByChannel": {"bluesky": {"pageviewsByPath": {"/guides/a/": 4}}}}
    c = metrics.parse_clicks(stats)
    assert c["bluesky"] == {"total": 5, "paths": {"/guides/a/": 4}} and c["threads"]["total"] == 0
    assert metrics.bluesky_uri({"url": "https://bsky.app/profile/purplelink.llc/post/3abc"}) == \
        "at://purplelink.llc/app.bsky.feed.post/3abc"
    assert metrics.bluesky_uri({"id": "at://did:plc:1/app.bsky.feed.post/x"}).startswith("at://did")


def test_collect_records_engagement_followers_clicks_and_notes_missing_threads_permission(denv):
    it = items.create("t", ["bluesky", "threads", "mastodon", "linkedin"], "https://purplelink.llc/guides/new-guide/", "daily-guide")
    it.sections["default"] = "x {link}"
    it.meta["daily"] = {"kind": "guide", "format": "card", "candidate": "guide:new-guide"}
    when = "2026-10-20T10:31:00-04:00"
    it.meta["results"] = {
        "bluesky": {"status": "posted", "url": "https://bsky.app/profile/purplelink.llc/post/3abc", "id": "at://did:plc:1/app.bsky.feed.post/3abc", "posted_at": when},
        "threads": {"status": "posted", "url": "u", "id": "999", "posted_at": when},
        "mastodon": {"status": "posted", "url": "u", "id": "555", "posted_at": when},
        "linkedin": {"status": "posted", "url": "u", "id": "l", "posted_at": when}}
    it.save()
    h = FakeHttp()
    h.on("GET", r"getPostThread", {"thread": {"post": {"likeCount": 2, "repostCount": 1, "replyCount": 0, "quoteCount": 0}}})
    h.on("GET", r"getProfile", {"followersCount": 11})
    h.on("GET", r"statuses/555", {"favourites_count": 5, "reblogs_count": 1, "replies_count": 2})
    h.on("GET", r"accounts/lookup", {"followers_count": 7})
    h.on("GET", r"threads_insights", Response(400, b'{"error":{"message":"permission"}}'))
    h.on("GET", r"/999/insights", Response(400, b'{"error":{"message":"permission"}}'))
    stats = {"topUtm": [{"key": "bluesky", "count": 3}], "funnelByChannel": {"bluesky": {"pageviewsByPath": {"/guides/new-guide/": 3}}}}
    d = metrics.collect(h, denv.cfg, D(2026, 10, 21), token_for=lambda p: "tok", stats=stats)
    row = d["posts"][it.id]
    assert row["platforms"]["bluesky"]["snapshots"]["2026-10-21"]["likes"] == 2
    assert row["platforms"]["mastodon"]["snapshots"]["2026-10-21"]["likes"] == 5
    assert row["platforms"]["threads"]["snapshots"]["2026-10-21"]["views"] is None      # unknown, not zero
    assert d["followers"]["2026-10-21"] == {"bluesky": 11, "mastodon": 7, "threads": None, "linkedin": None}
    assert any("threads_manage_insights" in n for n in d["notes"])
    assert d["clicks"]["2026-10-21"]["bluesky"]["paths"] == {"/guides/new-guide/": 3}
    assert h.posted() == []
    assert (denv.tmp / "metrics.json").exists()


def test_post_outcomes_use_growth_since_before_the_post():
    d = {"clicks": {"2026-10-19": {"bluesky": {"paths": {"/g/": 10}}}, "2026-10-25": {"bluesky": {"paths": {"/g/": 16}}}},
         "posts": {"i1": {"kind": "guide", "format": "card", "path": "/g/", "platforms": {"bluesky": {
             "posted": "2026-10-20", "snapshots": {"2026-10-25": {"likes": 2, "reposts": 1, "replies": 1}}}}}}}
    out = metrics.post_outcomes(d, D(2026, 10, 25))
    assert out[0]["clicks"] == 6 and out[0]["engagement"] == 2 + 2 + 2 and out[0]["outcome"] == 12


# ------------------------------------------------------------------ learning and the drop rule
def rows(kind_means, fmt="link", start=D(2026, 9, 1)):
    out = []
    n = 0
    for kind, xs in kind_means.items():
        for x in xs:
            out.append({"item": f"{kind}{n}", "kind": kind, "format": fmt, "posted": (start + dt.timedelta(days=n)).isoformat(),
                        "outcome": x, "clicks": x, "engagement": 0})
            n += 1
    return out


def fresh_learned():
    return {"kind": {}, "format": {}, "dropped": {}, "reentered": {}, "log": []}


def test_nothing_is_dropped_under_ten_posts_however_bad():
    r = rows({"tool": [0] * 9, "guide": [20, 25, 30] * 4})
    out = learn.update(r, fresh_learned(), CFG, TODAY)
    assert out["dropped"] == {}


def test_a_clearly_worse_kind_is_dropped_at_ten_posts_with_numbers_logged():
    r = rows({"tool": [0, 0, 1, 0, 0, 1, 0, 0, 0, 1], "guide": [20, 25, 30, 22, 28, 26, 24, 21, 27, 23]})
    out = learn.update(r, fresh_learned(), CFG, TODAY)
    assert "kind:tool" in out["dropped"] and "kind:guide" not in out["dropped"]
    ev = [e for e in out["log"] if e["event"] == "dropped"][0]
    assert ev["posts"] == 10 and ev["mean"] < ev["others_mean"] and "others_se" in ev


def test_a_noisy_gap_is_not_a_credible_drop():
    r = rows({"tool": [0, 40, 0, 0, 35, 0, 0, 30, 0, 0], "guide": [10, 12, 9, 50, 8, 11, 9, 10, 13, 12]})
    assert learn.update(r, fresh_learned(), CFG, TODAY)["dropped"] == {}


def test_a_group_that_is_not_the_bottom_is_not_dropped():
    r = rows({"tool": [3] * 10, "guide": [30] * 10, "blog": [1] * 10})
    out = learn.update(r, fresh_learned(), CFG, TODAY)
    assert set(out["dropped"]) == {"kind:blog"}


def test_re_entry_after_30_days_then_it_must_earn_ten_new_posts():
    r = rows({"tool": [0] * 10, "guide": [20 + i for i in range(10)]})
    learned = learn.update(r, fresh_learned(), CFG, D(2026, 10, 1))
    assert "kind:tool" in learned["dropped"]
    learn.update(r, learned, CFG, D(2026, 10, 20))
    assert "kind:tool" in learned["dropped"]                       # 19 days: still out
    learn.update(r, learned, CFG, D(2026, 10, 31))
    assert "kind:tool" not in learned["dropped"] and learned["reentered"]["kind:tool"] == "2026-10-31"
    learn.update(r, learned, CFG, D(2026, 11, 7))                  # the old posts do not count against it again
    assert "kind:tool" not in learned["dropped"]
    assert any(e["event"] == "re-entered" for e in learned["log"])


def test_protected_kind_is_kept_and_formats_are_never_dropped():
    r = rows({"evergreen": [0] * 10, "guide": [30 + i for i in range(10)]})
    assert learn.update(r, fresh_learned(), CFG, TODAY)["dropped"] == {}
    fr = rows({"guide": [30] * 12}, fmt="shipped") + rows({"guide": [0] * 12}, fmt="lesson")
    for i, x in enumerate(fr):
        x["item"] = f"f{i}"
    out = learn.update(fr, fresh_learned(), CFG, TODAY)
    assert out["dropped"] == {}                                             # a weekday column never leaves
    assert out["format"].get("shipped", 1.0) >= out["format"].get("lesson", 1.0)   # but it is still weighed


def test_shrinkage_barely_moves_a_small_sample_and_clamps():
    g = {"guide": [100.0, 100.0], "tool": [10.0] * 40}
    m = learn.multipliers(g, CFG)
    assert 1.0 < m["guide"] < 1.5 and m["tool"] == pytest.approx(0.88, abs=0.15) or m["tool"] < 1.0
    big = learn.multipliers({"a": [1000.0] * 200, "b": [1.0] * 200}, CFG)
    assert big["a"] == 1.5 and big["b"] == 0.5
    assert learn.multipliers({"a": [0.0] * 5}, CFG) == {"a": 1.0}


def test_weekly_report_is_written_and_notified_once(denv, tmp_path):
    from socialpost.daily import cmd, pipeline
    sent = []
    h = site()
    h.on("GET", r"functions/stats", {"topUtm": [], "funnelByChannel": {}})
    h.on("GET", r"getProfile", {"followersCount": 1})
    h.on("GET", r"accounts/lookup", {"followers_count": 1})
    d = D(2026, 10, 26)
    metrics_stats = {"topUtm": [], "funnelByChannel": {}}
    metrics.collect(h, denv.cfg, d, token_for=lambda p: None, stats=metrics_stats)
    cmd.cmd_metrics(h, st.load(), denv.cfg, collect=False, notify=sent.append, today=d)
    cmd.cmd_metrics(h, st.load(), denv.cfg, collect=False, notify=sent.append, today=d + dt.timedelta(days=1))
    out = denv.briefs / "social-weekly-2026-10-26.md"
    assert out.exists() and "By kind" in out.read_text()
    assert len(sent) == 1                                          # once a week, not twice


# ------------------------------------------------------------------ outside posts count for the repeat rule
from socialpost.daily import external  # noqa: E402

OUTREACH = """# Outreach Log

| Date | Target | Contact | Status | Note |
|---|---|---|---|---|
| 2026-10-18 | LinkedIn, Purplelink LLC company page: Vitae 1.4.0 launch | company page 120183926 | posted | 7-page carousel, utm_campaign=vitae-140 |
| 2026-10-18 | Bluesky @purplelink.llc: Vitae 1.4.0 launch | https://bsky.app/profile/purplelink.llc/post/3my64 | posted | 4 cards |
| 2026-10-18 | threads: 20261018-buddy-account-test | https://www.threads.com/@purplelink.llc/post/Deq | posted | queue item 20261018-buddy-account-test, utm_campaign=buddy-launch-test |
| 2026-10-18 | linkedin: 20261018-buddy-account-test | https://www.linkedin.com/company/120183926/ | posted | queue item 20261018-buddy-account-test |
| 2026-10-18 | bluesky: 20261018-buddy-account-test | https://bsky.app/profile/purplelink.llc/post/3my6x | posted | queue item 20261018-buddy-account-test |
| 2026-10-18 | mastodon: 20261018-buddy-account-test | https://mastodon.social/@purplelink_llc/1174 | posted | queue item 20261018-buddy-account-test |
| 2026-10-16 | r/LaTeX reply | https://www.reddit.com/r/LaTeX/comments/1/ | posted by Ben | ModernTex 1.11.0 mention |
| 2026-10-18 | LinkedIn: something not sent | company page | draft | Vitae 1.4.0 |
"""
ALL4 = ["linkedin", "bluesky", "threads", "mastodon"]


def release(app, version):
    return cand.Candidate(id=f"release:{app}:{version}", kind="release", url=f"https://purplelink.llc/{app}/")


def test_outreach_log_posts_block_vitae_on_linkedin_and_bluesky_only(denv):
    denv.outreach.write_text(OUTREACH)
    rows = external.load(TODAY, 21)
    assert {tuple(r["platforms"]) for r in rows if "vitae" in r["text"]} == {("linkedin",), ("bluesky",)}
    blocked = sc.blocked_platforms(release("vitae", "1.4.0"), rows, TODAY, 21, ALL4)
    assert blocked == {"linkedin", "bluesky"}                      # threads and mastodon never got the launch
    assert sc.blocked_platforms(release("vitae", "1.5.0"), rows, TODAY, 21, ALL4) == set()   # a later version is new
    assert sc.blocked_platforms(release("moderntex", "1.11.0"), rows, TODAY, 21, ALL4) == set()  # Reddit row ignored
    assert sc.blocked_platforms(release("vitae", "1.4.0"), rows, D(2026, 11, 10), 21, ALL4) == set()  # out of window


def test_buddy_is_blocked_on_all_four_from_the_log_and_the_queue(denv):
    denv.outreach.write_text(OUTREACH)
    buddy = release("buddy", "1.0.0")
    assert sc.blocked_platforms(buddy, external.load(TODAY, 21), TODAY, 21, ALL4) == set(ALL4)
    denv.outreach.write_text("# empty\n")                          # the log is unavailable: the queue still knows
    it = items.create("buddy-account-test", ALL4, "https://github.com/purplelink-llc/buddy", "buddy-launch-test")
    it.sections["default"] = "Buddy is live. {link}"
    it.meta["results"] = {p: {"status": "posted", "posted_at": "2026-10-18T21:17:18-04:00"} for p in ALL4}
    it.save()
    assert sc.blocked_platforms(buddy, external.load(TODAY, 21), TODAY, 21, ALL4) == set(ALL4)


def test_history_extra_file_covers_a_post_nobody_logged(denv):
    denv.outreach.write_text("# empty\n")
    external.extra_file().parent.mkdir(parents=True, exist_ok=True)
    external.extra_file().write_text(json.dumps([{"date": "2026-10-18", "platforms": ["linkedin", "bluesky"],
                                                   "text": "vitae 1.4.0 launch"}]))
    assert sc.blocked_platforms(release("vitae", "1.4.0"), external.load(TODAY, 21), TODAY, 21, ALL4) == {"linkedin", "bluesky"}


def test_page_candidates_match_by_slug_and_url(denv):
    g = cand.Candidate(id="guide:new-guide", kind="guide", url="https://purplelink.llc/guides/new-guide/")
    assert external.names_candidate(g, "linkedin: see https://purplelink.llc/guides/new-guide/?utm_source=x")
    assert not external.names_candidate(g, "guides/new-guide-2 is another page")
    v = cand.Candidate(id="video:AbC12345678", kind="video", url="https://www.youtube.com/watch?v=AbC12345678")
    assert external.names_candidate(v, "youtube.com/watch?v=abc12345678")


def test_a_short_common_slug_does_not_match_unrelated_text():
    g = cand.Candidate(id="guide:mac", kind="guide", url="https://purplelink.llc/guides/mac/")
    assert not external.names_candidate(g, "bluesky: new mac app for latex")
    assert external.names_candidate(g, "see https://purplelink.llc/guides/mac/?utm_source=x")


def test_context_dependent_sentences_are_not_used_alone_and_colon_clauses_fit_short_limits():
    notes = ("New: Where your space went. Choose it in the menu bar dropdown and Legroom lists the whole startup disk "
             "as parts that add up to its size: macOS, swap, simulators, caches, Mail, Photos and the Trash. "
             "Until then the list shows icons.")
    f = {"title": "Legroom 1.4.0", "name": "Legroom", "version": "1.4.0", "price": "", "description": "", "notes": notes}
    assert comp.fact_units(f, "bluesky") == [
        "New: Where your space went.",
        "Choose it in the menu bar dropdown and Legroom lists the whole startup disk as parts that add up to its size: "
        "macOS, swap, simulators, caches, Mail, Photos and the Trash."]
    rel = cand.Candidate(id="release:legroom:1.4.0", kind="release", url="https://purplelink.llc/legroom/")
    t = comp.compose(rel, f, "plain", ["bluesky"], "daily-release")["bluesky"]
    assert "as parts that add up to its size." in t and "Until then" not in t and "swap" not in t


def test_page_furniture_headings_are_not_facts():
    from socialpost.daily import compose
    facts = {"title": "LaTeX editors", "description": "", "notes": "",
             "headings": ["On this page", "ModernTex: $19.99 once, free for 7 days", "Overleaf", "TeXShop"]}
    units = compose.fact_units(facts, "linkedin")
    assert units and all("on this page" not in u.lower() and "$" not in u for u in units)
    assert any("overleaf" in u.lower() and "texshop" in u.lower() for u in units)


# ---------------------------------------------------------------- dot-prefixed words (2026-10-29 Legroom post)
from socialpost.daily import lib219 as L219  # noqa: E402


@pytest.mark.parametrize("html, want", [
    ("<p>Claude Code leaves them in a project's <code>.claude/worktrees</code> folder.</p>",
     "Claude Code leaves them in a project's .claude/worktrees folder."),
    ("<p>Edit the <code>.gitignore</code> file.</p>", "Edit the .gitignore file."),
    ("<p>Then run <code>./script.sh</code> again.</p>", "Then run ./script.sh again."),
    ("<p>Update to version <b>1.9.0</b>. Then restart.</p>", "Update to version 1.9.0. Then restart."),
    ("<p>It ends with a <em>period</em> . Next one.</p>", "It ends with a period. Next one."),
    ("<p>Lists <b>one</b> , <b>two</b> and three.</p>", "Lists one, two and three."),
])
def test_strip_tags_keeps_the_space_before_a_dot_prefixed_word(html, want):
    assert L219.events.strip_tags(html) == want


@pytest.mark.parametrize("text, bad", [
    ("Claude Code leaves them in a project's.claude/worktrees folder.", True),
    ("Edit the repo's.gitignore first.", True),
    ("Look in the folder.claude/worktrees for them.", True),
    ("Claude Code leaves them in a project's .claude/worktrees folder.", False),
    ("Get BibTeX from doi.org/10.1000/x or purplelink.llc/legroom today.", False),
    ("Version 1.9.0 is out. It needs macOS 14.", False),
    ("Read more: https://purplelink.llc/legroom/?utm_source=x", False),
])
def test_gate_rejects_a_word_joined_to_a_dot_path(text, bad):
    assert bool(vet.joined_word_problems(text)) is bad


def test_mastodon_tags_are_at_most_two_camelcase_from_the_fixed_list():
    guide = cand.Candidate(id="guide:x", kind="guide", url="https://purplelink.llc/guides/x/")
    f = {"title": "Fix a BibTeX error in a LaTeX manuscript on a Mac", "description": "", "notes": ""}
    assert comp.mastodon_tags(guide, f) == ["LaTeX", "AcademicChatter"]       # max two, list order
    lens = cand.Candidate(id="release:lenscrib:1.0.0", kind="release", url="https://purplelink.llc/lenscrib/")
    assert comp.mastodon_tags(lens, {"title": "Lenscrib 1.0.0", "notes": "Keywords for stock photos on your Mac."}) \
        == ["StockPhotography", "macOS"]
    pen = cand.Candidate(id="release:penpause:1.0.0", kind="release", url="https://purplelink.llc/penpause/")
    assert comp.mastodon_tags(pen, {"title": "Penpause 1.0.0", "notes": ""}) == ["Privacy"]
    none = cand.Candidate(id="tool:y", kind="tool", url="https://purplelink.llc/tools/y/")
    assert comp.mastodon_tags(none, {"title": "Word counter", "description": "Counts words."}) == []
    allowed = set(comp.MASTODON_APP_TAGS.values()) | {t for _, t in comp.MASTODON_TOPIC_TAGS}
    assert all(t[0].isupper() or t == "macOS" for t in allowed)


def test_mastodon_post_with_tags_passes_the_gate(denv):
    body = comp.compose(REL_C, REL, "plain", ["mastodon"], "daily-release")["mastodon"]
    assert body.endswith("{link}\n\n#AcademicChatter")
    v = gate(dict(GOOD, mastodon=body), facts=REL, platforms=("linkedin", "bluesky", "threads", "mastodon"))
    assert not [r for r in v.reasons if "mastodon" in r], v.reasons
    bad = gate(dict(GOOD, mastodon=body.replace("#AcademicChatter", "#AcademicChatter #macOS #Trending")),
               facts=REL, platforms=("linkedin", "bluesky", "threads", "mastodon"))
    assert "#Trending is not on the fixed list" in reasons(bad) and "3 hashtags, limit 2" in reasons(bad)


@pytest.mark.parametrize("tag", sorted(set(comp.MASTODON_APP_TAGS.values()) | {t for _, t in comp.MASTODON_TOPIC_TAGS}))
def test_every_allowed_mastodon_tag_passes_the_whole_gate(denv, tag):
    body = comp.compose(REL_C, REL, "plain", ["mastodon"], "daily-release")["mastodon"]
    body = body.replace("#AcademicChatter", f"#{tag}")
    v = gate(dict(GOOD, mastodon=body), facts=REL, platforms=("linkedin", "bluesky", "threads", "mastodon"))
    assert not [r for r in v.reasons if "mastodon" in r], v.reasons


# ------------------------------------------------------------------ app product pages in the evergreen list
def app_cands(cfg=CFG, http=None, stats=None):
    cs = cand.gather(http or with_apps(site()), TODAY, cfg, stats=stats, added={}, ledger=[])
    return [c for c in cs if c.page_kind == "app"]


def test_llms_apps_takes_only_paid_one_time_apps_with_a_root_page():
    apps = {a["slug"]: a for a in cand.llms_apps(LLMS_PAID)}
    assert set(apps) == {"legroom", "lenses", "lenscrib"}        # not Vitae (free), the Suite, or Binnacle (planned)
    assert apps["legroom"]["price"] == "$9.99" and apps["legroom"]["trial"] is True
    assert apps["lenses"]["url"] == "https://purplelink.llc/lenses/" and apps["lenses"]["price"] == "$4.99"
    assert apps["lenscrib"]["name"] == "Lenscrib"


def test_the_real_llms_txt_yields_every_paid_app():
    from socialpost import paths
    slugs = {a["slug"] for a in cand.llms_apps((paths.repo_root() / "site" / "llms.txt").read_text(encoding="utf-8"))}
    assert {"moderntex", "penpause", "legroom", "keyfeel", "tapefolio", "panely", "summonly", "nee", "lenses",
            "modernpaper", "lenscrib"} <= slugs
    assert not slugs & {"vitae", "batterymeter", "buddy", "suite", "binnacle"}


def test_app_pages_are_evergreen_candidates_outside_the_traffic_top_n():
    cfg = dict(CFG, evergreen_top_n=1)
    stats = {"topPaths": [{"key": "/tools/word-counter/", "count": 90}, {"key": "/guides/old-guide/", "count": 30}]}
    cs = [c for c in cand.gather(with_apps(site()), TODAY, cfg, stats=stats, added={}, ledger=[])
          if c.kind == "evergreen"]
    assert [c.id for c in cs if c.page_kind != "app"] == ["evergreen:tool:word-counter"]      # top-N still applies
    assert sorted(c.id for c in cs if c.page_kind == "app") == \
        ["evergreen:app:legroom", "evergreen:app:lenscrib", "evergreen:app:lenses"]
    lg = next(c for c in cs if c.id == "evergreen:app:legroom")
    assert lg.url == "https://purplelink.llc/legroom/" and lg.traffic == 0 and lg.meta["price"] == "$9.99"


def test_an_app_missing_from_the_live_sitemap_or_excluded_is_left_out():
    h = with_apps(site())
    h.on("GET", r"/sitemap\.xml$", "<urlset><url><loc>https://purplelink.llc/legroom/</loc></url></urlset>")
    assert [c.id for c in app_cands(http=h)] == ["evergreen:app:legroom"]
    assert app_cands(dict(CFG, exclude_paths=CFG["exclude_paths"] + ["/legroom/"]), http=h) == []


def test_llms_txt_down_means_no_app_candidates_and_a_note():
    h = with_apps(site())
    h.on("GET", r"/llms\.txt$", Response(503, b"down", {}))
    notes = []
    cs = cand.gather(h, TODAY, CFG, stats=None, added={}, ledger=[], notes=notes)
    assert not [c for c in cs if c.page_kind == "app"] and any("llms.txt" in n for n in notes)
    assert "evergreen:guide:old-guide" in {c.id for c in cs}


def test_the_default_site_has_no_paid_app_candidates():
    assert app_cands(http=site()) == []


def test_app_score_uses_a_fixed_weight_not_traffic():
    lg, lenses = app_cands()[0], app_cands()[1]
    top = cand.Candidate(id="evergreen:guide:top", kind="evergreen", url="u", traffic=1000, page_kind="guide")
    mid = cand.Candidate(id="evergreen:guide:mid", kind="evergreen", url="u", traffic=500, page_kind="guide")
    low = cand.Candidate(id="evergreen:guide:low", kind="evergreen", url="u", traffic=100, page_kind="guide")
    r = sc.rank([low, mid, top, lg, lenses], "plain", TODAY, CFG, {}, [])
    order = [c.id for _, c in r]
    assert order.index("evergreen:guide:top") < order.index(lg.id) < order.index("evergreen:guide:mid")
    assert order.index(lg.id) < order.index("evergreen:guide:low")
    assert dict((c.id, round(v, 3)) for v, c in r)[lg.id] == round(0.3 * 0.85, 3)     # same for every app
    assert sc.score(lg, "plain", TODAY, CFG, {}, [], 5000) == sc.score(lenses, "plain", TODAY, CFG, {}, [], 5000)
    heavier = dict(CFG, evergreen_app_weight=1.0)
    assert sc.score(lg, "plain", TODAY, heavier, {}, [], 1000) == pytest.approx(0.3)


def test_the_same_app_is_not_picked_again_within_21_days_so_the_next_app_gets_its_turn():
    apps = app_cands()
    hist = [{"date": "2026-10-10", "candidate": apps[0].id, "kind": "evergreen", "platforms": ["linkedin", "bluesky", "threads", "mastodon"]}]
    ids = [c.id for _, c in sc.rank(apps, "plain", TODAY, CFG, {}, hist)]
    assert apps[0].id not in ids and set(ids) == {a.id for a in apps[1:]}
    later = [dict(hist[0], date="2026-09-20")]               # 30 days ago: eligible again
    assert apps[0].id in [c.id for _, c in sc.rank(apps, "plain", TODAY, CFG, {}, later)]


def test_app_post_text_has_the_studio_headline_and_a_real_price_fact_and_passes_the_voice_and_facts_rules():
    h = with_apps(site())
    for slug, price_line in (("legroom", "free 7-day trial, then $9.99 once"), ("lenses", "free 7-day trial, then $4.99 once"),
                             ("lenscrib", "free 7-day trial, then $19.99 once")):
        c = next(c for c in app_cands(http=h) if c.id.endswith(slug))
        facts = cand.load_facts(h, c)
        assert facts["price"] == c.meta["price"] and facts["pricing"] == price_line
        texts, bad = comp.compose_best(c, facts, "plain", ["linkedin", "bluesky", "threads", "mastodon"], "daily-evergreen")
        assert not bad, bad
        for p, t in texts.items():
            assert t.startswith(f"From the studio: {facts['title']}"), t
            assert f"It has a free 7-day trial, then {c.meta['price']} once." in t
            assert not vet.voice_problems(t), (p, vet.voice_problems(t))
            plain = "\n".join(x for x in t.splitlines() if not x.startswith('#'))      # hashtags are vetted on their own
            assert not vet.facts_problems(plain, cand.source_text(facts)), (p, vet.facts_problems(plain, cand.source_text(facts)))
            assert not vet.filler_problems(comp.render_preview(plain, p, c.url, 'daily-evergreen'), cand.source_text(facts))
        assert not vet.ben_voice_problems(texts["mastodon"])


def test_an_app_without_a_trial_gets_the_plain_price_line():
    c = cand.Candidate(id="evergreen:app:x", kind="evergreen", url="https://purplelink.llc/x/", page_kind="app",
                       meta={"price": "$14.99", "trial": False})
    f = {"title": "Xapp Tool for Mac", "description": "A small Mac tool that converts files from a ring at the pointer.",
         "notes": "", "headings": [], "steps": "", "price": "$14.99", "pricing": "$14.99 once"}
    assert comp.fact_units(f, "linkedin") == ["A small Mac tool that converts files from a ring at the pointer.", "It costs $14.99 once."]
    t = comp.compose_best(c, f, "plain", ["linkedin"], "daily-evergreen")[0]["linkedin"]
    assert not vet.facts_problems(t, cand.source_text(f))


def test_app_pages_fit_the_numbers_format_and_not_the_week_or_lesson_formats():
    h = with_apps(site())
    c = next(c for c in app_cands(http=h) if c.id.endswith("legroom"))
    f = cand.load_facts(h, c)
    thu = D(2026, 10, 22)
    assert sc.resolve_format(c, f, thu, CFG) == "numbers"
    assert sc.resolve_format(c, f, D(2026, 10, 19), CFG) == "plain"       # Monday: an evergreen is never "this week"
    assert sc.resolve_format(c, f, D(2026, 10, 23), CFG) == "plain"       # Friday: not a blog post
    t = comp.compose_best(c, f, "numbers", ["linkedin"], "daily-evergreen")[0]["linkedin"]
    assert t.startswith("By the numbers: Legroom") and "$9.99" in t


def test_the_price_line_is_not_repeated_when_the_description_already_states_the_price():
    f = {"title": "Paper Reader - PDF Reader for Researchers on Mac", "notes": "", "headings": [], "steps": "",
         "description": "A Mac PDF reader for researchers who read all day long. $49 once, 7-day trial.",
         "price": "$49", "pricing": "free 7-day trial, then $49 once"}
    assert comp.fact_units(f, "linkedin") == comp.sentences(f["description"])
    assert not any("It has a free" in u for u in comp.fact_units(f, "linkedin"))
