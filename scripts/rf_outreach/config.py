"""Constants and locations. Nothing private lives in the repo: the state folder holds the database, the PAUSE file,
drafts, logs and the optional settings and credential files."""
import json
import os
from pathlib import Path

STEAM_APP_ID = "5716210"
STEAM_URL = f"https://store.steampowered.com/app/{STEAM_APP_ID}/"
DEMO_URL = "https://rubblefront.com/#demo"
UTM_SOURCE = "creator-email"
UTM_CAMPAIGN = "rf-ea-2027"
UTM_PREFIX = "rf-cr-"
# Public already: site/pricing.md, site/llms.txt and the JSON-LD on the home page carry it.
POSTAL = "Purplelink LLC, 8735 Dunwoody Place #12398, Atlanta, GA 30350"

DAY_CAP = 10          # new first-touch messages per day
WEEK_CAP = 30         # per rolling 7 days
FOLLOWUP_DAYS = 7     # one follow-up, never before this many days after the send
INACTIVE_DAYS = 60
MIN_SIZE = 500
MAX_SIZE = 100000
WORD_CAP = 150
WHISPER_DAY_CAP = 10         # whispers queued, and sent, per day
WHISPER_CHAR_CAP = 450       # Twitch allows 500
WHISPER_SPACING = (20, 60)   # random seconds between sends
WHISPER_UTM_SOURCE = "creator-whisper"
WHISPER_UTM_PREFIX = "rf-tw-"
WHISPER_JOB = "rf-outreach-whisper"
WHISPER_LEDGER = "rubblefront-whispers"
KEY_PLACEHOLDER = "<KEY>"
SUPPORTED_LANGUAGES = {"english"}

# Twitch discovery (discover-twitch). Viewer band is concurrent viewers; the follower total (VOD-only users) goes
# through the ordinary MIN_SIZE and MAX_SIZE band above. Edit the games in <state>/twitch_games.txt, one per line.
TWITCH_MIN_VIEWERS = 50
TWITCH_MAX_VIEWERS = 2000
# Small Twitch streamers are the target, so Twitch rows sized by followers use a lower floor than YouTube subscribers.
TWITCH_MIN_FOLLOWERS = 100
TWITCH_CALL_BUDGET = 400
TWITCH_GAMES = [
    "MENACE", "Into the Breach", "XCOM 2", "XCOM: Chimera Squad", "Fire Emblem", "Advance Wars", "Battle Brothers",
    "Warhounds", "Showgunners", "Tactical Breach Wizards", "Wildfrost", "Shardpunk", "Jagged Alliance 3",
    "Phoenix Point", "Gears Tactics", "Wartales", "Mechabellum", "Triangle Strategy",
]
# A business address on one of these (substring of the domain) or with one of these local parts is a sponsor, agency or
# ad desk, not the streamer's own route.
AGENCY_DOMAIN_PARTS = ["agency", "management", "mgmt", "talent", "sponsor", "advert", "marketing", "partner", "influencer",
                       "creatorhub", "network"]
AGENCY_LOCAL_PARTS = {"press", "pr", "ads", "advertising", "sponsor", "sponsors", "sponsorship", "sponsorships", "partnerships",
                      "partner", "sales", "noreply", "no-reply", "abuse", "legal", "privacy"}

DEFAULT_MARKETING_DIR = "/Volumes/Extreme SSD/RubbleFront/docs/launch/marketing"


def state_dir() -> Path:
    p = Path(os.environ.get("RF_OUTREACH_HOME") or Path.home() / ".purplelink" / "rubblefront-outreach")
    return p


def marketing_dir() -> Path:
    return Path(os.environ.get("RF_MARKETING_DIR") or DEFAULT_MARKETING_DIR)


def guard_path() -> Path:
    return Path(os.environ.get("RF_GUARD_PATH") or Path.home() / ".purplelink" / "hub" / "outreach" / "outreach_guard.py")


def queue_script() -> Path:
    return Path(__file__).resolve().parents[1] / "queue" / "approval_queue.py"


def ensure_state() -> Path:
    s = state_dir()
    for sub in ("drafts", "logs", "reports"):
        (s / sub).mkdir(parents=True, exist_ok=True)
    return s


def settings() -> dict:
    """state/settings.json. sender_name, followup_note (empty means no follow-up is drafted), ea_date_public."""
    d = {"sender_name": "Ben Ampel", "followup_note": "", "ea_date_public": False}
    f = state_dir() / "settings.json"
    if f.exists():
        d.update(json.loads(f.read_text()))
    return d


def secret(env_name: str, filename: str) -> str:
    """A credential from the environment or from a file in the state folder. Never printed."""
    v = os.environ.get(env_name, "").strip()
    if v:
        return v
    f = state_dir() / filename
    if f.exists():
        return f.read_text().strip()
    return ""


def twitch_games() -> list:
    """The comparable games to search on Twitch: <state>/twitch_games.txt (one per line, # comments) or the default."""
    f = state_dir() / "twitch_games.txt"
    if f.exists():
        out = [ln.split("#", 1)[0].strip() for ln in f.read_text().splitlines()]
        return [g for g in out if g]
    return list(TWITCH_GAMES)


def paused() -> bool:
    return (state_dir() / "PAUSE").exists()
