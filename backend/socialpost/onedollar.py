"""The One Dollar daily series, text side: one post a day to the LinkedIn company page, Bluesky, Threads and Mastodon.

The daily video (video/one-dollar-daily) renders from a frozen snapshot of the live counter. This module reads that
episode's `episode.json` and writes ONE social queue item for the day from the same facts: the fixed opener line, what
today was, the snapshot's own numbers (never rounded up), the current gift milestone and the disclosure that this is a
company, not a charity. It never reads the live site.

Approval: Ben's standing yes of 2026-12-16 (`items.OD_STANDING_BY`), written only here, only for source
`one-dollar-daily`, only for those four platforms. It never covers a simulated episode, an episode that is not in the
series history (a dry-run build), a second post for the same day, or anything while a PAUSE file exists
(`~/.purplelink/social/PAUSE` or `~/.purplelink/one-dollar-daily/PAUSE`).

The item goes out at 18:30 ET, a different slot from the daily ranked pipeline (09:30 ET pick). The pipeline's "a post
is already scheduled today" rule ignores source `one-dollar-daily` (`daily.pipeline.platforms_used_today`), so neither
post takes the other's slot.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from zoneinfo import ZoneInfo

from . import config, hubtags, items, paths
from .daily import vet

PLATFORMS = list(items.OD_STANDING_PLATFORMS)
SOURCE = items.OD_STANDING_SOURCE
CAMPAIGN = "one-dollar-daily"
LINK = "https://purplelink.llc/labs/one-dollar/"
TZ = "America/New_York"
SLOT = dt.time(18, 30)
SERIES_PAUSE = Path.home() / ".purplelink" / "one-dollar-daily" / "PAUSE"


class OneDollarError(Exception):
    pass


class Skip(OneDollarError):
    """Not an error: paused, or the day's item already exists. The launcher must not retry these."""


def opener(day: int) -> str:
    """The fixed line (the same words the video speaks first)."""
    return f"Day {day} of trying to make a million dollars, one dollar at a time."


def money(cents: int) -> str:
    return f"${cents // 100:,}.{cents % 100:02d}"          # truncated to the cent, never rounded up


def _n(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _lower_first(s: str) -> str:
    return s[:1].lower() + s[1:] if s[1:2].islower() else s


def load_episode(ep_dir: Path) -> dict:
    f = Path(ep_dir) / "episode.json"
    if not f.is_file():
        raise OneDollarError(f"no episode.json in {ep_dir}")
    return json.loads(f.read_text())


def build_texts(ep: dict) -> dict[str, str]:
    """Per-platform text with a literal {link} (the queue item replaces it with that platform's tagged link)."""
    plan = ep["plan"]
    day, t, arc = int(ep["day"]), plan["today"], plan["arc"]
    what = _lower_first(plan["hook"]["title"]).rstrip(".")
    v, g = int(t["visitors"]), int(t["contributors"])
    net = int(t["netCents"])
    kept = f" {money(net)} kept after fees." if net >= 0 else ""
    stat = f"{_n(v, 'visitor', 'visitors')}, {_n(g, 'gift', 'gifts')}."
    goal = f"{arc['gifts']:,} of {arc['target']:,} gifts"
    o = opener(day)
    first = f"Today: {what}. {stat}{kept} {goal[:1].upper() + goal[1:]}."
    return {
        "linkedin": f"{o}\n\n{first}\n\nThis is a company experiment, not a charity, and gifts are not tax deductible.\n\nLive numbers: {{link}}",
        "bluesky": f"{o}\n\nToday: {what}. {goal}. Not a charity. {{link}}",   # 300 graphemes including the whole tagged link
        "threads": f"{o}\n\n{first}\n\nA company experiment, not a charity. Live numbers: {{link}}",
        "mastodon": (f"{o}\n\nToday: {what}. I have {_n(v, 'visitor', 'visitors')}, {_n(g, 'gift', 'gifts')}"
                     + (f" and {money(net)} after fees" if net >= 0 else "") + f". That is {goal}.\n\n"
                     "It is my company, not a charity. Live numbers: {link}"),
    }


def problems(ep: dict, texts: dict[str, str]) -> list[str]:
    out = []
    o = opener(int(ep["day"]))
    for p in PLATFORMS:
        text = texts.get(p, "")
        if not text:
            out.append(f"{p}: no text")
            continue
        if not text.startswith(o):
            out.append(f"{p}: does not lead with the fixed opener")
        if "{link}" not in text:
            out.append(f"{p}: no link")
        if "charity" not in text.lower():
            out.append(f"{p}: the not-a-charity disclosure is missing")
        out += [f"{p}: {x}" for x in vet.voice_problems(text)]
    if texts.get("mastodon"):
        out += [f"mastodon: {x}" for x in vet.ben_voice_problems(texts["mastodon"])]
    return out


def paused() -> str:
    for f in (paths.pause_file(), SERIES_PAUSE):
        if f.exists():
            return str(f)
    return ""


def history_has(ep: dict) -> bool:
    """The episode was recorded by a real (non-dry-run) build: the series' own duplicate guard."""
    hp = Path(ep["snapshot"]).parent.parent / "history.json"
    try:
        eps = json.loads(hp.read_text()).get("episodes", [])
    except (OSError, ValueError):
        return False
    return any(e.get("date") == ep["date"] for e in eps)


def existing(date: str) -> items.Item | None:
    for it in items.list_items():
        if it.meta.get("source") == SOURCE and it.meta.get("one_dollar_date") == date and it.status != "cancelled":
            return it
    return None


def scheduled_at(date: str, now: dt.datetime | None = None) -> dt.datetime:
    """18:30 ET on the episode's day; when that has passed, two minutes from now. A day that is over is refused."""
    tz = ZoneInfo(TZ)
    now = (now or dt.datetime.now(tz)).astimezone(tz)
    if now.date().isoformat() != date:
        raise OneDollarError(f"episode {date} is not today ({now.date()}); not queued")
    slot = dt.datetime.combine(now.date(), SLOT, tzinfo=tz)
    return slot if now < slot else now + dt.timedelta(minutes=2)


def preview(ep: dict) -> dict:
    """What would be queued: per-platform text (with {link}) and any gate problems. Reads nothing live, writes nothing."""
    texts = build_texts(ep)
    return {"texts": texts, "problems": problems(ep, texts), "simulated": bool(ep.get("simulated")), "date": ep["date"], "day": ep["day"]}


def queue(ep_dir: Path, *, now: dt.datetime | None = None, http=None, tagger=hubtags.tag) -> items.Item:
    """Write and approve (standing approval) the day's text item. Raises OneDollarError, queueing nothing, on any refusal."""
    ep = load_episode(ep_dir)
    if ep.get("simulated"):
        raise OneDollarError("a simulated episode is never posted")
    if not history_has(ep):
        raise OneDollarError("the episode is not in the series history (a dry-run build); nothing queued")
    where = paused()
    if where:
        raise Skip(f"paused ({where}); nothing queued")
    prior = existing(ep["date"])
    if prior is not None:
        raise Skip(f"already queued for {ep['date']}: {prior.id} ({prior.status})")
    pv = preview(ep)
    if pv["problems"]:
        raise OneDollarError("not queued:\n  " + "\n  ".join(pv["problems"]))
    when = scheduled_at(ep["date"], now)
    if http is not None:
        bad = vet.link_problems(http, LINK)
        if bad:
            raise OneDollarError("link check failed: " + "; ".join(bad))
    stamp = ep["date"][2:].replace("-", "")
    it = items.create(f"one-dollar-day-{ep['day']}", platforms=list(PLATFORMS), link=LINK, campaign=CAMPAIGN, when=items.iso(when))
    it.sections = dict(pv["texts"])
    it.preface = (f"One Dollar daily, day {ep['day']}. Standing approval of 2026-12-16 (one-dollar-daily): the text is built from the "
                  f"frozen snapshot {ep['snapshotHash']}. Stop it with `social.py cancel {it.id}` or `social.py pause`.")
    it.meta["source"] = SOURCE
    it.meta["one_dollar_date"] = ep["date"]
    it.meta["experiment_note"] = "One Dollar daily series: clicks per platform against gifts per 1,000 views"
    it.meta["utm_contents"] = {p: tagger(LINK, "one-dollar-daily", p, CAMPAIGN, preferred=f"one-dollar-daily-{stamp}-{p}") for p in PLATFORMS}
    it.save()
    errs, _warn = items.validate(it, config.load())
    if errs:
        items.cancel(it)
        raise OneDollarError("social.py validate failed:\n  " + "\n  ".join(errs))
    items.approve_onedollar_standing(it, config.load())
    return items.find(it.id)
