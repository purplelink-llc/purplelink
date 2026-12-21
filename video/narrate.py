#!/usr/bin/env python3
"""Per-scene narration with ElevenLabs (when a key exists), local Kokoro, or edge-tts (the last fallback), plus word timings.

Kokoro (2026-10-21, Ben's blind tests: Kokoro bf_emma over edge Sonia for the how-tos, am_michael / af_heart over the
US edge voices) runs on the Mac mini in its own venv through TikTokPipeline's shared_media/kokoro_local.py, once per
storyboard for all its scenes. Storyboards keep naming edge voices; KOKORO_VOICES maps them by accent and gender, and the
storyboard rate becomes Kokoro's speed ("-4%" -> 0.96). TTS_ENGINE=edge turns Kokoro off.

ElevenLabs is used when a key is in ~/.config/purplelink/elevenlabs-api-key (or ELEVENLABS_API_KEY) and
ELEVENLABS_DISABLE is not set. Any ElevenLabs failure (no key, quota, network) falls back to edge-tts for that
scene; timing.json records the engine per scene. Storyboards keep naming edge voices ("en-GB-SoniaNeural"):
ELEVEN_VOICES maps each to an ElevenLabs voice, overridable in ~/.config/purplelink/elevenlabs-voices.json.

    python3 narrate.py storyboards/<id>.json [--force]

Writes .cache/<id>/audio/scene-N.mp3 and .cache/<id>/timing.json:
  {"voice", "scenes": [{"index", "audio", "duration", "words": [{"word","start","end","display"}]}]}
Scenes without narration get duration 0 and no audio. Results are cached by a hash of
(voice, rate, text); unchanged scenes are not re-synthesised.

Voice choice (documented, not auditioned): en-US-AndrewNeural is tagged Warm, Confident,
Authentic, Honest, conversation category. en-US-AriaNeural is tagged News/Novel, Positive,
Confident, which tends toward an announcer read. Calm and plain is the brand, so Andrew is
the default. Override per storyboard with "voice" and "rate".

Word boundaries follow the approach in TikTokPipeline/MuscleOnGLPPipeline/narrate.py:
WordBoundary events arrive with the audio, ticks of 100 ns. Punctuation is restored from the
source text so captions can break at phrase ends.
"""
from __future__ import annotations
import asyncio, base64, hashlib, json, os, ssl, subprocess, sys, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_VOICE = "en-US-AndrewNeural"
DEFAULT_RATE = "+0%"

# Microsoft moved Edge's Read Aloud service on 2026-10-10: the old host (speech.platform.bing.com)
# answers every handshake with 403, and edge-tts 7.2.8 still uses it (rany2/edge-tts#490). The new
# host takes the same client token under the query name Ocp-Apim-Subscription-Key. communicate.py
# binds WSS_URL at import, so the override is set on edge_tts.communicate. EDGE_TTS_HOST=legacy
# leaves the library's own URL untouched. Same switch as TikTokPipeline/shared_media/narrate.py.
EDGE_TTS_HOST = os.environ.get("EDGE_TTS_HOST", "api.msedgeservices.com")


def apply_edge_endpoint(host: str = EDGE_TTS_HOST) -> str:
    import edge_tts.communicate as com
    from edge_tts.constants import TRUSTED_CLIENT_TOKEN
    if host and host != "legacy":
        com.WSS_URL = (f"wss://{host}/tts/cognitiveservices/websocket/v1"
                       f"?Ocp-Apim-Subscription-Key={TRUSTED_CLIENT_TOKEN}")
    return com.WSS_URL


async def synth(text: str, voice: str, rate: str, mp3: Path) -> list[dict]:
    import edge_tts
    apply_edge_endpoint()
    comm = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary")
    words = []
    with open(mp3, "wb") as f:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                s = chunk["offset"] / 1e7
                words.append({"word": chunk["text"], "start": round(s, 3),
                              "end": round(s + chunk["duration"] / 1e7, 3)})
    if not words or mp3.stat().st_size == 0:
        raise RuntimeError("edge-tts returned no audio or word events")
    return words


# ---- ElevenLabs ---------------------------------------------------------------------------------------------------
ELEVEN_KEY_FILE = Path.home() / ".config" / "purplelink" / "elevenlabs-api-key"
ELEVEN_VOICE_FILE = Path.home() / ".config" / "purplelink" / "elevenlabs-voices.json"
ELEVEN_MODEL = os.environ.get("ELEVENLABS_MODEL", "eleven_multilingual_v2")
# Every female voice is Charlotte on eleven_v4 (Ben 2026-12-06, after an A/B of the same line: "Charlotte v4 sounds way
# better! apply that everywhere that currently uses a female voice"). Male voices keep ELEVEN_MODEL.
CHARLOTTE = "aRlmTYIQo6Tlg5SlulGC"
ELEVEN_FEMALE_MODEL = os.environ.get("ELEVENLABS_FEMALE_MODEL", "eleven_v4")
# ElevenLabs voices for the edge voices the storyboards name
ELEVEN_VOICES = {
    "en-GB-SoniaNeural": CHARLOTTE,    # British female in the storyboards; Charlotte since 2026-12-06 (was Alice)
    "en-US-AriaNeural": CHARLOTTE,     # US female; fell through to Brian (male) before 2026-12-06
    "en-AU-NatashaNeural": CHARLOTTE,  # the chess host
    "en-US-AndrewNeural": "nPczCjzI2devNBz1zQrb",  # Brian, American male
    "default": "nPczCjzI2devNBz1zQrb",
    "ines-charlotte": "aRlmTYIQo6Tlg5SlulGC",  # Charlotte: the chess host Ines' voice; Ben 2026-12-06 reused it for AITA
}


def eleven_key() -> str | None:
    if os.environ.get("ELEVENLABS_DISABLE"):
        return None
    k = os.environ.get("ELEVENLABS_API_KEY")
    if not k and ELEVEN_KEY_FILE.exists():
        k = ELEVEN_KEY_FILE.read_text().strip()
    return k or None


def eleven_voice(edge_voice: str) -> str:
    table = dict(ELEVEN_VOICES)
    if ELEVEN_VOICE_FILE.exists():
        table.update(json.loads(ELEVEN_VOICE_FILE.read_text()))
    return table.get(edge_voice) or table["default"]


def eleven_model(edge_voice: str) -> str:
    """eleven_v4 for Charlotte (every female voice), ELEVEN_MODEL for the rest."""
    return ELEVEN_FEMALE_MODEL if eleven_voice(edge_voice) == CHARLOTTE else ELEVEN_MODEL


def _ssl():
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def synth_eleven(text: str, voice: str, rate: str, mp3: Path, key: str) -> list[dict]:
    """POST text-to-speech/<voice>/with-timestamps; turn the per-character alignment into word timings."""
    pct = float(rate.strip().rstrip("%") or 0)
    speed = max(0.7, min(1.2, 1 + pct / 100))
    body = json.dumps({"text": text, "model_id": eleven_model(voice),
                       "voice_settings": {"stability": 0.5, "similarity_boost": 0.75, "speed": speed}}).encode()
    req = urllib.request.Request(
        f"https://api.elevenlabs.io/v1/text-to-speech/{eleven_voice(voice)}/with-timestamps?output_format=mp3_44100_128",
        data=body, headers={"xi-api-key": key, "Content-Type": "application/json", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=120, context=_ssl()) as r:
        j = json.loads(r.read())
    audio = base64.b64decode(j["audio_base64"])
    if not audio:
        raise RuntimeError("ElevenLabs returned no audio")
    mp3.write_bytes(audio)
    al = j.get("alignment") or j.get("normalized_alignment") or {}
    chars, starts, ends = al.get("characters", []), al.get("character_start_times_seconds", []), al.get("character_end_times_seconds", [])
    words, cur, cs = [], "", None
    for ch, a, b in zip(chars, starts, ends):
        if ch.isspace():
            if cur:
                words.append({"word": cur, "start": round(cs, 3), "end": round(prev_end, 3)})
            cur, cs = "", None
            continue
        if not cur:
            cs = a
        cur += ch
        prev_end = b
    if cur:
        words.append({"word": cur, "start": round(cs, 3), "end": round(prev_end, 3)})
    if not words:
        raise RuntimeError("ElevenLabs returned no alignment")
    return words


def restore_punctuation(words: list[dict], text: str) -> list[dict]:
    tokens = text.split()
    if len(tokens) == len(words):
        for w, t in zip(words, tokens):
            w["display"] = t
    else:
        for w in words:
            w["display"] = w["word"]
    return words


def probe_duration(mp3: Path) -> float:
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                   "-of", "default=nk=1:nw=1", str(mp3)], text=True)
    return round(float(out.strip()), 3)


KOKORO_PY = Path(os.environ.get("KOKORO_PY", "/Volumes/Extreme SSD/_tools/kokoro/venv/bin/python"))
KOKORO_RUNNER = Path(os.environ.get("KOKORO_RUNNER", "/Volumes/Extreme SSD/TikTokPipeline/shared_media/kokoro_local.py"))
KOKORO_VOICES = {"GB_F": "bf_emma", "GB_M": "bm_george", "US_F": "af_heart", "US_M": "am_michael"}
KOKORO_MALE = ("andrew", "guy", "christopher", "eric", "brian", "davis", "jason", "tony", "roger", "steffan",
               "ryan", "thomas", "alfie", "oliver", "elliot", "ethan", "noah")


def kokoro_on() -> bool:
    return (os.environ.get("TTS_ENGINE") or "kokoro").strip().lower() != "edge" and KOKORO_PY.exists() and KOKORO_RUNNER.exists()


def kokoro_voice(edge_voice: str) -> str:
    if os.environ.get("KOKORO_VOICE"):  # explicit Kokoro voice id (for voice comparisons); the default mapping is unchanged
        return os.environ["KOKORO_VOICE"]
    v = (edge_voice or "").lower()
    accent = "GB" if v.startswith("en-gb") else "US"
    return KOKORO_VOICES[f"{accent}_{'M' if any(n in v for n in KOKORO_MALE) else 'F'}"]


def kokoro_speed(rate: str) -> float:
    try:
        return round(min(1.5, max(0.7, 1.0 + float(str(rate).strip().rstrip("%")) / 100.0)), 3)
    except ValueError:
        return 1.0


def synth_kokoro_batch(items: list[tuple[str, Path]], voice: str, rate: str) -> dict[Path, list[dict]]:
    """[(text, mp3)] -> {mp3: words} for the scenes Kokoro rendered; a missing entry means fall back for that scene.
    One model load for the whole storyboard."""
    import tempfile
    out: dict[Path, list[dict]] = {}
    if not items:
        return out
    with tempfile.TemporaryDirectory(prefix="video-kokoro-") as d:
        jobs = [{"text": t, "voice": kokoro_voice(voice), "speed": kokoro_speed(rate), "mp3": str(mp3),
                 "words": str(Path(d) / f"w{i}.json")} for i, (t, mp3) in enumerate(items)]
        (Path(d) / "jobs.json").write_text(json.dumps(jobs))
        env = dict(os.environ, PATH="/opt/homebrew/bin:" + os.environ.get("PATH", "/usr/bin:/bin"),
                   ESPEAK_DATA_PATH="/opt/homebrew/share/espeak-ng-data",
                   PHONEMIZER_ESPEAK_LIBRARY="/opt/homebrew/lib/libespeak-ng.dylib")
        try:
            run = subprocess.run([str(KOKORO_PY), str(KOKORO_RUNNER), "--jobs", str(Path(d) / "jobs.json"),
                            "--results", str(Path(d) / "results.json")], env=env, capture_output=True, text=True,
                           timeout=60 + 30 * len(items), stdin=subprocess.DEVNULL)
            if run.returncode != 0:
                print(f"Kokoro runner exited {run.returncode}: {(run.stderr or '')[-400:]}", file=sys.stderr)
        except subprocess.TimeoutExpired:
            print("Kokoro timed out; using edge-tts", file=sys.stderr)
            return out
        for j, (text, mp3) in zip(jobs, items):
            try:
                words = json.loads(Path(j["words"]).read_text())
            except (OSError, ValueError):
                continue
            if words and len(words) >= 0.8 * len(text.split()) and Path(mp3).exists() and Path(mp3).stat().st_size:
                out[mp3] = words
    return out


# ---- VibeVoice (how-tos) ------------------------------------------------------------------------------------------
# TTS_ENGINE=vibevoice clones one stored narrator voice (video/voices/howto-narrator.wav, designed once with Qwen3-TTS
# VoiceDesign; synthetic, no real person) with VibeVoice-1.5B, three sentences at a time. build-howto.mjs sets it for
# every how-to (src/howto/voice-engine.js). VibeVoice only (Ben 2026-11-12): no fallback to Kokoro or edge. A scene whose
# take misses the transcript bar gets up to VV_TAKES takes and keeps the best; a scene with no audio at all stops the
# build (exit 3) rather than switching voice.
VV_PY = Path(os.environ.get("VIBEVOICE_PY", "/Volumes/Extreme SSD/_tools/vibevoice/venv/bin/python"))
VV_RUNNER = HERE / "vibevoice_local.py"
VV_REF = Path(os.environ.get("VIBEVOICE_REF", str(HERE / "voices" / "howto-narrator.wav")))
# coined names VibeVoice misreads ("Typefolio"): respelled in the spoken text only; captions keep the real spelling
PRONOUNCE = {"Tapefolio": "Tape-folio", "Lenscrib": "Lens-scrib", "ModernTex": "Modern Tech", "Purplelink": "Purple-link",
             "Keyfeel": "Key-feel", "Summonly": "Summon-lee", "Panely": "Pane-lee"}


VV_TAKES = 3
VV_MIN_MATCH = 0.85  # same bar as vibevoice_local.MIN_MATCH (a test keeps them equal)


def vibevoice_requested() -> bool:
    return (os.environ.get("TTS_ENGINE") or "").strip().lower() == "vibevoice"


def vibevoice_on() -> bool:
    return vibevoice_requested() and VV_PY.exists() and VV_RUNNER.exists() and VV_REF.exists()


def vv_prefix() -> str:
    return f"vv|{hashlib.sha1(VV_REF.read_bytes()).hexdigest()[:10]}|"


def spoken(text: str) -> str:
    for k, v in PRONOUNCE.items():
        text = text.replace(k, v)
    return text


def synth_vibevoice_batch(items: list[tuple[str, Path]]) -> dict[Path, tuple[list[dict], float]]:
    """[(text, mp3)] -> {mp3: (words, match)} for every scene VibeVoice produced audio for, including takes under the
    transcript bar (match < VV_MIN_MATCH). One model load."""
    import tempfile
    out: dict[Path, tuple[list[dict], float]] = {}
    if not items:
        return out
    with tempfile.TemporaryDirectory(prefix="video-vibevoice-") as d:
        jobs = [{"text": t, "speak": spoken(t), "ref": str(VV_REF), "mp3": str(mp3),
                 "words": str(Path(d) / f"w{i}.json")} for i, (t, mp3) in enumerate(items)]
        (Path(d) / "jobs.json").write_text(json.dumps(jobs))
        env = dict(os.environ, PATH="/opt/homebrew/bin:" + os.environ.get("PATH", "/usr/bin:/bin"))
        try:
            p = subprocess.run([str(VV_PY), "-I", str(VV_RUNNER), "--jobs", str(Path(d) / "jobs.json"),
                                "--results", str(Path(d) / "results.json")], env=env, capture_output=True, text=True,
                               timeout=240 + 90 * len(items), stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            print("VibeVoice timed out", file=sys.stderr)
            return out
        if p.returncode:
            print(f"VibeVoice exited {p.returncode}: {p.stderr[-400:]}", file=sys.stderr)
        try:
            match = {r["mp3"]: float(r.get("match") or 0)
                     for r in json.loads((Path(d) / "results.json").read_text()).get("jobs", [])}
        except (OSError, ValueError):
            match = {}
        for j, (text, mp3) in zip(jobs, items):
            try:
                words = json.loads(Path(j["words"]).read_text())
            except (OSError, ValueError):
                continue
            if words and len(words) == len(text.split()) and Path(mp3).exists() and Path(mp3).stat().st_size:
                out[mp3] = (words, match.get(str(mp3), 0.0))
    return out


class VibeVoiceFailed(RuntimeError):
    pass


def narrate_vibevoice(sb: dict, out_dir: Path, old: dict, force: bool) -> list[dict]:
    """All scenes in the cloned voice. Up to VV_TAKES takes per scene, keeping the best transcript match; raises
    VibeVoiceFailed (live audio untouched) when a scene has no audio after every take. Never another voice."""
    vv = vv_prefix()
    todo, cached = [], {}
    for i, sc in enumerate(sb["scenes"]):
        text = (sc.get("narration") or "").strip()
        if not text:
            continue
        h = hashlib.sha1(vv.encode() + text.encode()).hexdigest()[:12]
        mp3 = out_dir / "audio" / f"scene-{i}.mp3"
        prev = old.get(i)
        if not force and prev and prev.get("hash") == h and mp3.exists():
            cached[i] = prev
        else:
            todo.append((i, text, h))
    best: dict[int, tuple[float, Path, list[dict]]] = {}  # scene -> (match, take file, words)
    for n in range(VV_TAKES):
        want = [x for x in todo if x[0] not in best or best[x[0]][0] < VV_MIN_MATCH]
        if not want:
            break
        if n:
            print(f"VibeVoice: take {n + 1} of {VV_TAKES} for {len(want)} scene(s)", file=sys.stderr)
        takes = {i: out_dir / "audio" / f"scene-{i}.vv{n}.mp3" for i, _, _ in want}
        got = synth_vibevoice_batch([(t, takes[i]) for i, t, _ in want])
        for i, _, _ in want:
            take = takes[i]
            if take not in got:
                take.unlink(missing_ok=True)
                continue
            words, m = got[take]
            if i not in best or m > best[i][0]:
                if i in best:
                    best[i][1].unlink(missing_ok=True)
                best[i] = (m, take, words)
            else:
                take.unlink(missing_ok=True)
    missing = [i for i, _, _ in todo if i not in best]
    if missing:
        for m, take, _ in best.values():
            take.unlink(missing_ok=True)
        raise VibeVoiceFailed(f"VibeVoice produced no audio for scene(s) {missing} after {VV_TAKES} takes")
    fresh = {i: (t, h) for i, t, h in todo}
    scenes = []
    for i, sc in enumerate(sb["scenes"]):
        text = (sc.get("narration") or "").strip()
        if not text:
            scenes.append({"index": i, "audio": None, "duration": 0, "words": [], "hash": ""})
        elif i in cached:
            scenes.append(cached[i])
            print(f"scene {i}: cached ({cached[i]['duration']:.2f}s)")
        else:
            t, h = fresh[i]
            m, take, raw = best[i]
            mp3 = out_dir / "audio" / f"scene-{i}.mp3"
            os.replace(take, mp3)
            words = restore_punctuation(raw, t)
            dur = probe_duration(mp3)
            scene = {"index": i, "audio": f"audio/{sb['id']}/scene-{i}.mp3", "duration": dur,
                     "words": words, "hash": h, "engine": "vibevoice", "match": round(m, 3)}
            if m < VV_MIN_MATCH:
                # kept anyway (best of VV_TAKES): a low score is usually Whisper spelling a spelled-out name differently
                # ("a m s symb" heard as "AMS Sim", 2026-11-12), not missing speech
                print(f"WARNING scene {i}: best VibeVoice take matched {m:.0%} of the script "
                      f"(bar {VV_MIN_MATCH:.0%}); kept it, no other voice", file=sys.stderr)
            scenes.append(scene)
            print(f"scene {i}: vibevoice, {len(words)} words, {dur:.2f}s, match {m:.0%}")
    return scenes


# ---- shared voice store ------------------------------------------------------------------------------------------
# Every narrated scene is also kept in .cache/voice-store/<hash>.mp3 + .json (git-ignored), under the same hash that
# already names engine, voice id, model, rate and text. A scene any earlier storyboard voiced (a stock opener, "Now, the
# board.", a sign-off) is copied from there instead of synthesised again: byte-identical audio, no ElevenLabs characters.
# VOICE_STORE=0 turns it off. Edge-tts audio is never stored (it is only a fallback).
STORE = HERE / ".cache" / "voice-store"
STORE_STATS = {"hit": 0, "miss": 0, "put": 0}


def store_on() -> bool:
    return os.environ.get("VOICE_STORE", "1") != "0"


def store_get(h: str, mp3: Path) -> dict | None:
    src, meta = STORE / f"{h}.mp3", STORE / f"{h}.json"
    if not (store_on() and h and src.exists() and meta.exists()):
        return None
    import shutil
    shutil.copyfile(src, mp3)
    STORE_STATS["hit"] += 1
    return json.loads(meta.read_text())


def store_put(h: str, mp3: Path, scene: dict) -> None:
    if not (store_on() and h and mp3.exists() and scene.get("engine") in ("elevenlabs", "kokoro")):
        return
    import shutil
    STORE.mkdir(parents=True, exist_ok=True)
    if not (STORE / f"{h}.mp3").exists():
        tmp = STORE / f".{h}.mp3.tmp"
        shutil.copyfile(mp3, tmp)
        os.replace(tmp, STORE / f"{h}.mp3")
        STORE_STATS["put"] += 1
    keep = {k: scene[k] for k in ("duration", "words", "engine", "match") if k in scene}
    (STORE / f"{h}.json").write_text(json.dumps(keep))


def store_scene(sb: dict, i: int, h: str, mp3: Path) -> dict | None:
    """The scene dict for scene i from the store, or None on a miss."""
    got = store_get(h, mp3)
    if got is None:
        return None
    return {"index": i, "audio": f"audio/{sb['id']}/scene-{i}.mp3", "hash": h, **got}


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    force = "--force" in sys.argv
    if not args:
        sys.exit(__doc__)
    sb_path = Path(args[0]).resolve()
    sb = json.loads(sb_path.read_text())
    voice = sb.get("voice") or DEFAULT_VOICE
    rate = sb.get("rate") or DEFAULT_RATE
    out_dir = Path(os.environ.get("NARRATE_CACHE") or HERE / ".cache") / sb["id"]  # NARRATE_CACHE: jobs that run from the read-only worktree
    (out_dir / "audio").mkdir(parents=True, exist_ok=True)
    timing_path = out_dir / "timing.json"
    old = {}
    if timing_path.exists():
        old = {s["index"]: s for s in json.loads(timing_path.read_text()).get("scenes", [])}
    if vibevoice_requested():  # how-tos: VibeVoice only, never another voice (Ben 2026-11-12)
        if not vibevoice_on():
            sys.exit(f"VibeVoice requested but not installed (need {VV_PY}, {VV_RUNNER}, {VV_REF}); "
                     "not narrating with another voice")
        try:
            vv_scenes = narrate_vibevoice(sb, out_dir, old, force)
        except VibeVoiceFailed as e:
            print(f"ERROR {e}; not narrating with another voice", file=sys.stderr)
            sys.exit(3)
        timing_path.write_text(json.dumps({"voice": voice, "rate": rate, "scenes": vv_scenes}, indent=1))
        print(f"wrote {timing_path}")
        return
    key = eleven_key()
    if sb.get("eleven_only") and not key:
        sys.exit("eleven_only is set but there is no ElevenLabs key (or ELEVENLABS_DISABLE is set); not narrating with another voice")
    use_kokoro = not key and kokoro_on()
    # Kokoro audio is cached under its own hash (voice and speed included), so a storyboard narrated before the switch
    # is re-narrated whole instead of mixing cached edge scenes with new Kokoro ones
    kk = f"kk|{kokoro_voice(voice)}|{kokoro_speed(rate)}|" if use_kokoro else ""
    # ElevenLabs audio is cached under the voice id and model too, so a voice or model change re-narrates the scene
    # instead of reusing audio made with the old one
    if key:
        kk = f"el|{eleven_voice(voice)}|{eleven_model(voice)}|"
    pending = []
    for i, sc in enumerate(sb["scenes"]):
        text = (sc.get("narration") or "").strip()
        h = hashlib.sha1(kk.encode() + f"{voice}|{rate}|{text}".encode()).hexdigest()[:12]
        prev = old.get(i)
        mp3 = out_dir / "audio" / f"scene-{i}.mp3"
        in_store = store_on() and (STORE / f"{h}.mp3").exists() and (STORE / f"{h}.json").exists()
        if use_kokoro and text and (force or not (prev and prev.get("hash") == h and mp3.exists()) and not in_store):
            pending.append((text, mp3))
    kokoro_words = synth_kokoro_batch(pending, voice, rate) if use_kokoro else {}
    scenes = []
    for i, sc in enumerate(sb["scenes"]):
        text = (sc.get("narration") or "").strip()
        if not text:
            scenes.append({"index": i, "audio": None, "duration": 0, "words": [], "hash": ""})
            continue
        engine = "elevenlabs" if key else ("kokoro" if use_kokoro else "edge")
        # edge keeps its original hash so existing caches stay valid; ElevenLabs and Kokoro audio are cached separately
        # the model that will actually speak (eleven_v4 for Charlotte), so v2 and v4 audio never share a cache or voice-store entry
        h = hashlib.sha1((f"el|{eleven_voice(voice)}|{eleven_model(voice)}|" if key else kk).encode() + f"{voice}|{rate}|{text}".encode()).hexdigest()[:12]
        mp3 = out_dir / "audio" / f"scene-{i}.mp3"
        prev = old.get(i)
        if not force and prev and prev.get("hash") == h and mp3.exists():
            scenes.append(prev)
            store_put(h, mp3, prev)
            print(f"scene {i}: cached ({prev['duration']:.2f}s)")
            continue
        hit = None if force else store_scene(sb, i, h, mp3)
        if hit:
            scenes.append(hit)
            print(f"scene {i}: voice store ({hit['duration']:.2f}s)")
            continue
        if key or use_kokoro:
            STORE_STATS["miss"] += 1
        raw = None
        if key:
            try:
                raw = synth_eleven(text, voice, rate, mp3, key)
            except Exception as e:  # quota, network, bad key: fall back to edge-tts for this scene
                if sb.get("eleven_only"):  # a storyboard that must keep its voice (Ines) stops rather than switch to another one
                    sys.exit(f"scene {i}: ElevenLabs failed ({type(e).__name__}: {str(e)[:120]}); eleven_only is set, not using another voice")
                print(f"scene {i}: ElevenLabs failed ({type(e).__name__}: {str(e)[:120]}); using edge-tts", file=sys.stderr)
                engine = "edge"
                h = hashlib.sha1(f"{voice}|{rate}|{text}".encode()).hexdigest()[:12]
        if raw is None and use_kokoro:
            raw = kokoro_words.get(mp3)
            if raw is None:
                print(f"scene {i}: Kokoro failed; using edge-tts", file=sys.stderr)
                engine = "edge"
                h = hashlib.sha1(f"{voice}|{rate}|{text}".encode()).hexdigest()[:12]
        if raw is None and os.environ.get("NO_CLOUD_TTS"):
            sys.exit(f"scene {i}: no local audio and NO_CLOUD_TTS is set; refusing to use edge-tts (a cloud service)")
        if raw is None:
            raw = asyncio.run(synth(text, voice, rate, mp3))
        words = restore_punctuation(raw, text)
        dur = probe_duration(mp3)
        scenes.append({"index": i, "audio": f"audio/{sb['id']}/scene-{i}.mp3", "duration": dur,
                       "words": words, "hash": h, "engine": engine})
        store_put(h, mp3, scenes[-1])
        print(f"scene {i}: {engine}, {len(words)} words, {dur:.2f}s")
    timing_path.write_text(json.dumps({"voice": voice, "rate": rate, "scenes": scenes}, indent=1))
    print(f"wrote {timing_path}")
    print(f"voice store: {STORE_STATS['hit']} hit, {STORE_STATS['miss']} synthesised, {STORE_STATS['put']} added")


if __name__ == "__main__":
    main()
