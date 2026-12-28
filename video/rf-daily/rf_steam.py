"""How a daily clip sends people to the Steam page. No image or sound imports, so the tests run anywhere."""
import re
from pathlib import Path

# YouTube does not make links in Shorts descriptions clickable (support.google.com/youtube/answer/13748639), so the
# YouTube text says what to search for. The Facebook caption carries a tagged Steam link.
STEAM_SEARCH = "Out now in Early Access. Search for RubbleFront on Steam"


def steam_link(out: Path) -> str:
    """The Steam page, tagged with the clip it came from (the run folder's name: a day or a dev log id)."""
    tag = re.sub(r"[^a-z0-9]+", "", out.name.lower().removeprefix("20"))
    return ("https://store.steampowered.com/app/5716210/?utm_source=facebook&utm_medium=social"
            f"&utm_campaign=rf-daily&utm_content=fb-{tag}")
