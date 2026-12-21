"""Hard filters and the fit score. Every function returns reason codes; any one reason drops the row."""
import datetime as dt
import re

from . import config, parse

# Own words in a creator's description (from the API), not the research notes: "No policy found" must not match.
AI_ABOUT_RE = re.compile(
    r"\bno[ -]ai\b|\bno gen(?:erative)?[ -]?ai\b|generative ai|\bai policy\b|\bwill not cover\b|won'?t cover|"
    r"\bai[- ]generated\b|\bai slop\b|\banti[- ]ai\b|do not (?:contact|send).{0,40}\bai\b", re.I)
# Research-note statuses that record a hostile or negative stance. Neutral "No policy found" lines are skipped first.
NEUTRAL_NOTE_RE = re.compile(r"^\s*(?:not checked|none|not found|no (?:ai )?policy|no policy)", re.I)
NEGATIVE_NOTE_RE = re.compile(r"critical line|will not (?:knowingly )?cover|not likely to cover|openly hostile|"
                              r"does not cover|no[- ]ai (?:rule|policy)|hostile", re.I)
# Words that mark an academic or someone Ben may know. The guard checks the names; this catches the text.
NO_CONTACT_TEXT_RE = re.compile(r"georgia state|(?<![a-z0-9])gsu(?![a-z0-9])|\bprofessor\b|\bph\.?d\b|\bacademic\b|"
                                r"\bresearcher\b|\bdepartment of\b|information systems", re.I)

GENRE_RE = re.compile(r"tactic|turn[- ]based|strategy|roguelike|roguelite|xcom|x-com|\bsrpg\b|tactical rpg", re.I)

ORDER = ["suppressed", "ai_policy", "mobile_list", "long_shot_or_lead", "twitch_needs_credentials", "language", "size_band",
         "inactive_or_unverified", "no_contact_route", "no_contact_text", "guard", "off_genre", "too_few_facts"]


def ai_reason(creator) -> str:
    note = creator["ai_note"] or ""
    about = creator["about_text"] or ""
    if about and AI_ABOUT_RE.search(about):
        return "description states an AI position: " + AI_ABOUT_RE.search(about).group(0)
    if note and not NEUTRAL_NOTE_RE.match(note) and NEGATIVE_NOTE_RE.search(note):
        return "research note records a negative AI stance"
    return ""


def activity(creator, today: dt.date, assume_list_activity: bool):
    """(ok, reason, date_text). A creator is active when the last upload is within INACTIVE_DAYS.
    API data counts when verified. List data was read on list_as_of: it is stale, so it fails closed unless the
    dry-run override is on, and then the 60 days are counted from the day the list was read."""
    la = creator["last_active"]
    if not la:
        return False, "no activity date", ""
    last = dt.date.fromisoformat(la)
    if creator["last_active_src"] == "api" and creator["verified_at"]:
        ok = (today - last).days <= config.INACTIVE_DAYS
        return ok, "" if ok else f"last upload {la} is over {config.INACTIVE_DAYS} days ago", f"verified {creator['verified_at']}"
    if not assume_list_activity:
        return False, "activity not re-verified (list data is stale; needs YouTube or Twitch API)", ""
    as_of = dt.date.fromisoformat(creator["list_as_of"] or la)
    ok = (as_of - last).days <= config.INACTIVE_DAYS
    return ok, "" if ok else f"inactive when the list was read ({la})", f"NOT re-verified: list read {as_of.isoformat()}"


def static_reasons(db, creator, today, assume_list_activity, store) -> list:
    out = []
    s = store.suppressed(db, creator)
    if s:
        out.append(("suppressed", s))
    a = ai_reason(creator)
    if a:
        out.append(("ai_policy", a))
    if creator["list_kind"] == "mobile":
        out.append(("mobile_list", "mobile-list creator: the iPhone pitch is a separate template, not built yet"))
    if creator["list_kind"] in ("longshot", "lead"):
        out.append(("long_shot_or_lead", "long-shot or unscored lead: manual only"))
    if creator["platform"] == "twitch" and creator["last_active_src"] != "api":
        out.append(("twitch_needs_credentials", "Twitch-only row and no Helix credentials"))
    if (creator["language"] or "") not in config.SUPPORTED_LANGUAGES:
        out.append(("language", f"language {creator['language'] or '?'} (English template only)"))
    sz = creator["size"]
    if creator["size_kind"] == "viewers":
        lo, hi = config.TWITCH_MIN_VIEWERS, config.TWITCH_MAX_VIEWERS
    elif creator["platform"] == "twitch":
        lo, hi = config.TWITCH_MIN_FOLLOWERS, config.MAX_SIZE
    else:
        lo, hi = config.MIN_SIZE, config.MAX_SIZE
    if creator["size_kind"] == "unknown":
        pass   # discovered on Twitch with no follower total available: kept, ranked lower in fit_score
    elif sz is None or sz < lo or sz > hi:
        out.append(("size_band", f"size {sz} outside {lo} to {hi}"))
    ok, why, _ = activity(creator, today, assume_list_activity)
    if not ok:
        out.append(("inactive_or_unverified", why))
    if creator["contact_kind"] not in ("email", "form"):
        out.append(("no_contact_route", "no public contact route"))
    text = " ".join([creator["name"] or "", creator["raw_row"] or "", creator["about_text"] or ""])
    m = NO_CONTACT_TEXT_RE.search(text)
    if m:
        out.append(("no_contact_text", f"text mentions {m.group(0)!r}: Georgia State, academic or IS"))
    return out


def fit_score(creator, signals) -> float:
    """0 to 100: comparable games (30), list fit 1 to 5 (30), size band (20), upload cadence (20)."""
    games = {g for g in (creator["games"] or "").split(",") if g}
    for s in signals:
        for g in parse.comparable_games(s["title"]):
            games.add(g)
    score = min(len(games), 5) * 6.0
    score += (creator["list_fit"] or 0) * 6.0
    sz = creator["size"] or 0
    if creator["size_kind"] == "unknown":
        score += 0
    elif creator["size_kind"] == "viewers":
        score += 20 if 100 <= sz <= 1000 else 12
    elif creator["size_kind"] == "followers":
        score += 20 if 1000 <= sz <= 50000 else 10
    else:
        score += 20 if 5000 <= sz <= 300000 else 10 if sz >= config.MIN_SIZE else 0
    dated = [s for s in signals if s["date"]]
    score += min(len(dated), 4) * 5.0
    return round(score, 1)


def off_genre(creator, signals) -> bool:
    """For channels with verified (API) uploads: none of the latest titles mentions the genre or a comparable game.
    Pitching a tactics game to a channel whose last uploads are about something else is a poor fit and reads as a blast."""
    if creator["last_active_src"] != "api":
        return False
    titles = [s["title"] for s in signals if s["source"].endswith("-api")]
    return bool(titles) and not any(GENRE_RE.search(t) or parse.comparable_games(t) for t in titles)
