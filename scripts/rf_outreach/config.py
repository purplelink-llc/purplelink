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
SUPPORTED_LANGUAGES = {"english"}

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


def paused() -> bool:
    return (state_dir() / "PAUSE").exists()
