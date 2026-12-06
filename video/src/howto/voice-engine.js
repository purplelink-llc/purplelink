// The how-to narration engine. Since 2026-12-06 (Ben: every female voice is Charlotte on ElevenLabs eleven_v4) how-tos
// use narrate.py's default engine, which is ElevenLabs when the key is present; the storyboards' en-GB-SoniaNeural maps
// to Charlotte. 2026-11-12 to 2026-12-06 they used VibeVoice; HOWTO_TTS_ENGINE=vibevoice (or "vibevoice" in
// ~/.config/purplelink/howto-voice-engine) still selects it for one manual run.
// Only the how-tos read this; every other video calls narrate.py without it.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

export const SWITCH_FILE = path.join(os.homedir(), ".config", "purplelink", "howto-voice-engine");

export function howtoVoiceEngine(env = process.env, file = SWITCH_FILE) {
  let v = (env.HOWTO_TTS_ENGINE || "").trim().toLowerCase();
  if (!v) {
    try { v = fs.readFileSync(file, "utf8").trim().toLowerCase(); } catch { v = ""; }
  }
  return v === "vibevoice" ? "vibevoice" : "default";
}

// env for narrate.py: unchanged unless the switch is on
export function narrateEnv(env = process.env, file = SWITCH_FILE) {
  if (howtoVoiceEngine(env, file) === "vibevoice") return { ...env, TTS_ENGINE: "vibevoice" };
  const off = { ...env };
  if ((off.TTS_ENGINE || "").trim().toLowerCase() === "vibevoice") delete off.TTS_ENGINE; // off means off
  return off;
}
