"""At most one affiliate link for a daily how-to tutorial's description (the 16:9 video only).

    offer_for(sb)  -> the offer for this storyboard, or None
    line_for(sb)   -> {"program", "offer", "url", "line", "disclosure"} or None

Matching is an explicit map in video/howto/affiliates.json, never keyword guessing: the storyboard's own
"affiliate" key first, then by_app, then nothing. Every step fails closed and returns None:
  - the switch file ~/.purplelink/howto/AFFILIATE_ON is missing (the default);
  - the program is not live in backend/digest/affiliates.py (rejected, applied and candidate programs drop out);
  - the YouTube tracking code for the program's network is unset (the site's Amazon tag is never used);
  - the network has no sub-ID mechanism here (Wordvice and the rest);
  - the destination is not a link the registry would treat as that program's paid link;
  - the offer is marked not_for_apps for this video's app (our own app covers it).
"""
from __future__ import annotations
import json, re, sys
from pathlib import Path
from urllib.parse import quote

REPO = Path(__file__).resolve().parents[1]
CONFIG = REPO / "video" / "howto" / "affiliates.json"
SWITCH = Path.home() / ".purplelink" / "howto" / "AFFILIATE_ON"

if str(REPO / "backend") not in sys.path:
    sys.path.insert(0, str(REPO / "backend"))
from digest import affiliates as aff  # noqa: E402

LABEL = aff.LABEL_TEXT  # "(paid link)"
_PLAIN = "Disclosure: the link marked (paid link) is an affiliate link. If you buy through it, Purplelink may earn a commission at no extra cost to you."
_AMAZON = f"Disclosure: the link marked (paid link) is an affiliate link. {aff.AMAZON_DISCLOSURE}."
_AMAZON_TAG = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}-2\d$")
_SUBID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_CJ_PID = re.compile(r"^\d{5,12}$")
_CJ_CLICK = re.compile(r"/click-\d+-")


def _cj_property(base: str, tracking: dict) -> str | None:
    """Swap the site's CJ property ID for the YouTube one (tracking cj_pid), so CJ credits the channel.
    Unset cj_pid keeps the base as is; a malformed cj_pid or a base without /click-PID- fails closed."""
    pid = str(tracking.get("cj_pid") or "")
    if not pid:
        return base
    if not _CJ_PID.match(pid) or len(_CJ_CLICK.findall(base)) != 1:
        return None
    return _CJ_CLICK.sub(f"/click-{pid}-", base)


def load_config(path: Path | None = None) -> dict:
    return json.loads((path or CONFIG).read_text())


def offer_for(sb: dict, cfg: dict | None = None) -> tuple[str, dict] | None:
    """(offer key, offer) by the explicit map, or None. Does not look at the switch or tracking codes."""
    cfg = cfg if cfg is not None else load_config()
    offers = cfg.get("offers", {})
    key = sb.get("affiliate") or cfg.get("by_app", {}).get(str(sb.get("app") or ""))
    if not isinstance(key, str) or key not in offers:
        return None
    offer = offers[key]
    if sb.get("app") in offer.get("not_for_apps", []):
        return None
    return key, offer


def _program(pid: str, registry=None):
    for p in (registry if registry is not None else aff.REGISTRY):
        if p.id == pid:
            return p if p.live else None
    return None


def youtube_url(offer: dict, tracking: dict, registry=None) -> tuple[str, object] | None:
    """The YouTube-tracked URL for an offer and its Program, or None (fail closed)."""
    p = _program(offer.get("program", ""), registry)
    if p is None:
        return None
    url = offer.get("url", "")
    if p.network == "Amazon Associates":
        tag = str(tracking.get("amazon_tag") or "")
        if not _AMAZON_TAG.match(tag) or tag == p.tag:
            return None
        if aff.program_for(url, registry) is not p or "tag=" in url:
            return None
        return url + ("&" if "?" in url else "?") + "tag=" + tag, p
    if p.network == "Impact":
        sid = str(tracking.get("impact_subid") or "")
        if not _SUBID.match(sid) or not p.prefix or not url.startswith(p.prefix) or "?" in url:
            return None
        return f"{url}?subId1={sid}", p
    if p.network == "CJ Affiliate":
        sid = str(tracking.get("cj_sid") or "")
        if not _SUBID.match(sid):
            return None
        if p.deep_link:
            if aff.program_for(url, registry) is not p:
                return None
            base = _cj_property(p.deep_link.split("?url={url}")[0], tracking)  # sid sits outside the encoded destination
            return (f"{base}?sid={sid}&url={quote(url, safe='')}", p) if base else None
        if p.link and "?" not in p.link:
            base = _cj_property(p.link, tracking)
            return (f"{base}?sid={sid}", p) if base else None
        return None
    return None  # no YouTube sub-ID mechanism for this network: never reuse the site's code


def switched_on(switch: Path | None = None) -> bool:
    return (switch or SWITCH).exists()


def line_for(sb: dict, cfg: dict | None = None, switch: Path | None = None, registry=None) -> dict | None:
    if not switched_on(switch):
        return None
    cfg = cfg if cfg is not None else load_config()
    found = offer_for(sb, cfg)
    if found is None:
        return None
    key, offer = found
    built = youtube_url(offer, cfg.get("tracking", {}), registry)
    if built is None:
        return None
    url, p = built
    return {"program": p.id, "offer": key, "url": url,
            "line": f"{offer['text']} {LABEL}:\n{url}",
            "disclosure": _AMAZON if p.network == "Amazon Associates" else _PLAIN}
