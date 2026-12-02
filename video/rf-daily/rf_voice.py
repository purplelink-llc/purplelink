#!/usr/bin/env python3
"""ElevenLabs voice-over for the RubbleFront daily short.

Fails closed: with no API key, or no "rubblefront" entry in the voice map, there is no voice and
post_daily.py blocks the day. There is deliberately no default voice; the standing approval
covers the owner's chosen RubbleFront voice only.

    key:   ELEVENLABS_API_KEY or ~/.config/purplelink/elevenlabs-api-key (ELEVENLABS_DISABLE turns it off)
    voice: "rubblefront" in ~/.config/purplelink/elevenlabs-voices.json
"""
from __future__ import annotations

import json
import os
import ssl
import subprocess
import urllib.request
from pathlib import Path

KEY_FILE = Path.home() / ".config" / "purplelink" / "elevenlabs-api-key"
VOICE_FILE = Path.home() / ".config" / "purplelink" / "elevenlabs-voices.json"
VOICE_NAME = "rubblefront"
MODEL = os.environ.get("ELEVENLABS_MODEL", "eleven_multilingual_v2")
OUTRO = "Free demo, link in bio."


def api_key() -> str | None:
    if os.environ.get("ELEVENLABS_DISABLE"):
        return None
    k = os.environ.get("ELEVENLABS_API_KEY")
    if not k and KEY_FILE.exists():
        k = KEY_FILE.read_text().strip()
    return k or None


def voice_pin() -> str | None:
    """The configured RubbleFront voice id, or None. Never falls back to another voice."""
    if not VOICE_FILE.exists():
        return None
    try:
        v = json.loads(VOICE_FILE.read_text()).get(VOICE_NAME)
    except (ValueError, AttributeError):
        return None
    return v.strip() if isinstance(v, str) and v.strip() else None


def _ssl() -> ssl.SSLContext:
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def synth(text: str, mp3: Path, voice_id: str, key: str) -> None:
    body = json.dumps({"text": text, "model_id": MODEL,
                       "voice_settings": {"stability": 0.5, "similarity_boost": 0.75}}).encode()
    req = urllib.request.Request(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}?output_format=mp3_44100_128",
        data=body, headers={"xi-api-key": key, "Content-Type": "application/json", "Accept": "audio/mpeg"})
    with urllib.request.urlopen(req, timeout=120, context=_ssl()) as r:
        audio = r.read()
    if len(audio) < 1000:
        raise RuntimeError("ElevenLabs returned no audio")
    mp3.write_bytes(audio)


def duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                          str(path)], capture_output=True, text=True).stdout
    return float(out.strip() or 0)


def spoken_intro(hook: tuple[str, str]) -> str:
    """The hook read aloud. The percentage row ("45% 80%") is shown, not read."""
    second = hook[1] if "%" not in hook[1] else ""
    return f"{hook[0]} {second}".strip()


def make_voice(hook: tuple[str, str], work: Path, slots: dict[str, tuple[float, float]],
               log=print) -> dict | None:
    """Synthesize the intro and outro lines and check each fits its slot (start, latest end).

    Returns {"engine", "voice_id", "model", "lines": [{"text", "file", "start", "dur"}]} or None.
    """
    key, vid = api_key(), voice_pin()
    if not key:
        log("voice: no ElevenLabs key; no voice today")
        return None
    if not vid:
        log(f"voice: no '{VOICE_NAME}' voice id in {VOICE_FILE}; no voice today")
        return None
    lines = []
    for name, text in (("intro", spoken_intro(hook)), ("outro", OUTRO)):
        mp3 = work / f"vo_{name}.mp3"
        try:
            synth(text, mp3, vid, key)
        except Exception as e:  # network, quota, bad voice id: the day goes without voice and blocks
            log(f"voice: ElevenLabs failed for {name} ({type(e).__name__}); no voice today")
            return None
        d = duration(mp3)
        t0, latest = slots[name]
        if t0 + d > latest:
            log(f"voice: {name} runs {d:.2f}s, slot is {latest - t0:.2f}s; no voice today")
            return None
        lines.append({"text": text, "file": str(mp3), "start": round(t0, 3), "dur": round(d, 3)})
    return {"engine": "elevenlabs", "voice_id": vid, "model": MODEL, "lines": lines}
