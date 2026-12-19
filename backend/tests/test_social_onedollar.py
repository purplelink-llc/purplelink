"""One Dollar daily text post: built from the frozen episode, standing approval only for source one-dollar-daily on four
platforms, never a simulation, never twice a day, never past PAUSE, and it never takes the daily ranked pipeline's slot."""
import datetime as dt
import json
from zoneinfo import ZoneInfo

import pytest

from social_helpers import env  # noqa: F401
from socialpost import items, onedollar
from socialpost.daily import pipeline

ET = ZoneInfo("America/New_York")
DATE = "2026-12-16"


def fake_tag(link, asset, channel, campaign, source="", medium="social", preferred=""):
    return preferred or f"{asset}-{channel}"


def make_episode(tmp_path, *, simulated=False, recorded=True, day=1, gifts=1, net=67, visitors=2, title="First recorded gift"):
    data = tmp_path / "od"
    (data / "snapshots").mkdir(parents=True)
    ep_dir = data / DATE
    ep_dir.mkdir()
    ep = {"simulated": simulated, "date": DATE, "day": day, "snapshotHash": "abc123", "snapshot": str(data / "snapshots" / f"{DATE}.json"),
          "plan": {"today": {"visitors": visitors, "contributors": gifts, "netCents": net},
                   "hook": {"title": title}, "arc": {"day": day, "gifts": gifts, "target": 100, "name": "The first 100"}}}
    (ep_dir / "episode.json").write_text(json.dumps(ep))
    if recorded:
        (data / "history.json").write_text(json.dumps({"episodes": [{"date": DATE}]}))
    return ep_dir


@pytest.fixture(autouse=True)
def frozen_clock(monkeypatch):
    """The episode is fixed on 2026-12-16; approval refuses items more than 48 hours old, so pin the clock to that day."""
    monkeypatch.setattr(items, "now", lambda: dt.datetime(2026, 12, 16, 15, 7, tzinfo=dt.timezone.utc))


@pytest.fixture
def noon(monkeypatch, tmp_path):
    monkeypatch.setattr(onedollar, "SERIES_PAUSE", tmp_path / "no-such-pause")
    return dt.datetime(2026, 12, 16, 10, 7, tzinfo=ET)


def test_texts_lead_with_the_fixed_line_and_state_the_snapshot(tmp_path):
    ep = onedollar.load_episode(make_episode(tmp_path))
    texts = onedollar.build_texts(ep)
    assert set(texts) == {"linkedin", "bluesky", "threads", "mastodon"}
    for p, t in texts.items():
        assert t.startswith("Day 1 of trying to make a million dollars, one dollar at a time."), p
        assert "charity" in t and "{link}" in t
        assert "1 of 100 gifts" in t
        if p != "bluesky":   # Bluesky's 300 characters include the whole tagged link
            assert "$0.67" in t
    assert "I have 2 visitors" in texts["mastodon"] and "my company" in texts["mastodon"]
    assert onedollar.problems(ep, texts) == []


def test_money_is_truncated_not_rounded_up():
    assert onedollar.money(67) == "$0.67" and onedollar.money(123456) == "$1,234.56" and onedollar.money(5) == "$0.05"


def test_voice_rules_are_enforced(tmp_path):
    ep = onedollar.load_episode(make_episode(tmp_path))
    texts = onedollar.build_texts(ep)
    texts["bluesky"] = texts["bluesky"].replace("Today:", "Today —")
    texts["linkedin"] += " Wow!"
    texts["mastodon"] = texts["mastodon"].replace("It is my company", "Is it my company?")
    bad = " | ".join(onedollar.problems(ep, texts))
    assert "bluesky" in bad and "em dash" in bad and "exclamation" in bad and "Ben's voice" in bad


def test_every_text_fits_its_platform(tmp_path, env):
    ep_dir = make_episode(tmp_path, day=30, gifts=12345, net=987654, visitors=100000, title="Someone asked for their dollar back")
    it = onedollar.queue(ep_dir, now=dt.datetime(2026, 12, 16, 10, 7, tzinfo=ET), tagger=fake_tag)
    assert items.find(it.id).status == "approved"      # queue() validates every platform's limit before approving


def test_queue_writes_one_approved_item_at_1830_et(tmp_path, env, noon):
    it = onedollar.queue(make_episode(tmp_path), now=noon, tagger=fake_tag)
    saved = items.find(it.id)
    assert saved.status == "approved" and saved.meta["approved_by"] == items.OD_STANDING_BY == "ben (standing, 2026-12-16, one-dollar-daily)"
    assert saved.meta["source"] == "one-dollar-daily" and saved.meta["campaign"] == "one-dollar-daily"
    assert saved.platforms == ["linkedin", "bluesky", "threads", "mastodon"]
    assert saved.approval_valid()[0] is True and saved.meta["approved_hash"] == saved.content_hash()
    assert saved.scheduled().astimezone(ET).strftime("%H:%M") == "18:30"
    assert set(saved.meta["utm_contents"]) == set(saved.platforms)
    assert saved.meta["link"] == "https://purplelink.llc/labs/one-dollar/"


def test_after_1830_it_goes_out_two_minutes_from_now(tmp_path, env, noon):
    late = dt.datetime(2026, 12, 16, 19, 0, tzinfo=ET)
    it = onedollar.queue(make_episode(tmp_path), now=late, tagger=fake_tag)
    assert items.find(it.id).scheduled().astimezone(ET) == late + dt.timedelta(minutes=2)


def test_an_old_day_is_refused(tmp_path, env, noon):
    with pytest.raises(onedollar.OneDollarError, match="not today"):
        onedollar.queue(make_episode(tmp_path), now=noon + dt.timedelta(days=2), tagger=fake_tag)
    assert items.list_items() == []


def test_simulation_dry_run_build_second_post_and_pause_queue_nothing(tmp_path, env, noon):
    with pytest.raises(onedollar.OneDollarError, match="simulated"):
        onedollar.queue(make_episode(tmp_path / "a", simulated=True), now=noon, tagger=fake_tag)
    with pytest.raises(onedollar.OneDollarError, match="history"):
        onedollar.queue(make_episode(tmp_path / "b", recorded=False), now=noon, tagger=fake_tag)
    assert items.list_items() == []
    good = make_episode(tmp_path / "c")
    onedollar.queue(good, now=noon, tagger=fake_tag)
    with pytest.raises(onedollar.Skip, match="already queued"):
        onedollar.queue(good, now=noon, tagger=fake_tag)
    assert len(items.list_items()) == 1


def test_pause_files_stop_it(tmp_path, env, noon, monkeypatch):
    from socialpost import paths
    paths.pause_file().parent.mkdir(parents=True, exist_ok=True)
    paths.pause_file().write_text("")
    with pytest.raises(onedollar.Skip, match="paused"):
        onedollar.queue(make_episode(tmp_path), now=noon, tagger=fake_tag)
    paths.pause_file().unlink()
    series = tmp_path / "PAUSE"
    series.write_text("")
    monkeypatch.setattr(onedollar, "SERIES_PAUSE", series)
    with pytest.raises(onedollar.Skip, match="paused"):
        onedollar.queue(make_episode(tmp_path / "x"), now=noon, tagger=fake_tag)
    assert items.list_items() == []


def test_standing_approval_is_for_this_source_and_these_platforms_only(tmp_path, env, noon):
    it = onedollar.queue(make_episode(tmp_path), now=noon, tagger=fake_tag)
    saved = items.find(it.id)
    saved.sections["bluesky"] += " edited"
    assert saved.approval_valid()[0] is False               # a hand edit voids it
    saved = items.find(it.id)
    saved.meta["platforms"] = ["linkedin", "facebook"]
    assert "does not cover facebook" in saved.approval_valid()[1]
    saved.meta["platforms"] = ["linkedin", "x"]
    assert saved.approval_valid()[0] is False
    saved = items.find(it.id)
    saved.meta["source"] = "social-daily"
    assert "only covers items socialpost.onedollar built" in saved.approval_valid()[1]
    # and the writer refuses any other item
    saved.meta["status"] = "draft"
    with pytest.raises(ValueError):
        items.approve_onedollar_standing(saved, {})
    other = items.create("not-one-dollar", platforms=["linkedin"], link="", campaign="x")
    other.meta["source"] = "studio-note"
    with pytest.raises(ValueError):
        items.approve_onedollar_standing(other, {})


def test_the_daily_pipeline_keeps_its_own_slot(tmp_path, env, noon):
    onedollar.queue(make_episode(tmp_path), now=noon, tagger=fake_tag)
    assert pipeline.platforms_used_today(dt.date(2026, 12, 16), "America/New_York") == set()
    # control: any other approved item scheduled today does take the slot
    other = items.create("other-post", platforms=["linkedin"], link="", campaign="x", when=items.iso(dt.datetime(2026, 12, 16, 15, 0, tzinfo=ET)))
    other.meta["source"] = "studio-note"
    other.meta["status"] = "approved"
    other.save()
    assert pipeline.platforms_used_today(dt.date(2026, 12, 16), "America/New_York") == {"linkedin"}
