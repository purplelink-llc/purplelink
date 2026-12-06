// AITA Short with the chess channel's host (Ines, the jenny Live2D model) on screen. 1080x1920, same safe areas as the chess Shorts:
// everything ends above y 1536 (the bottom 20% belongs to the Shorts UI) and stays left of x 900 below y 900 (the action rail).
// Top to bottom: AI label and subreddit, post card with the title, Ines (upper body, no panel, fades at the waist), 3-word pop
// captions over her faded lower edge, a thin progress bar, and an end card for the last seconds. The chess layout is untouched.
import React from "react";
import { AbsoluteFill, Audio, OffthreadVideo, staticFile, useCurrentFrame, useVideoConfig, interpolate } from "remotion";
import { Host } from "./Host.jsx";

const INK = "#f1eee8", MUTE = "#b9bdc7", SANS = "-apple-system, 'Helvetica Neue', Arial, sans-serif";
const SHADOW = "0 2px 14px rgba(0,0,0,0.95), 0 0 4px rgba(0,0,0,0.9)";
const smooth = (x) => { const c = Math.min(1, Math.max(0, x)); return c * c * (3 - 2 * c); };

// groups of up to three words; a sentence end closes the group early so a caption never straddles two sentences
export function groups(words, n = 3) {
  const out = []; let cur = [];
  for (const w of words) { cur.push(w); if (cur.length >= n || /[.!?]$/.test(w.word)) { out.push(cur); cur = []; } }
  if (cur.length) out.push(cur);
  return out;
}

function PopCaptions({ words, t }) {
  const gs = React.useMemo(() => groups(words), [words]);
  let g = gs.findIndex((x) => t < x[x.length - 1].end + 0.2);
  if (g < 0) return null;
  const grp = gs[g];
  if (t < grp[0].start - 0.2) return null; // a long pause: show nothing rather than the next group early
  const k = grp.reduce((a, w, i) => (t >= w.start ? i : a), 0), age = Math.max(0, t - grp[k].start);
  const pop = 1 + 0.12 * (1 - smooth(age / 0.14));
  return (
    <div style={{ display: "flex", justifyContent: "center", gap: "0.28em", font: `800 92px ${SANS}`, color: INK, textTransform: "uppercase", letterSpacing: "-0.01em",
      textShadow: "0 4px 0 rgba(0,0,0,0.85), 0 0 22px rgba(0,0,0,0.9)", WebkitTextStroke: "3px rgba(0,0,0,0.85)", paintOrder: "stroke fill" }}>
      {grp.map((w, i) => i <= k && <span key={i} style={{ display: "inline-block", transform: i === k ? `scale(${pop})` : "none", color: i === k ? "#ffe27a" : INK }}>{w.word.replace(/[.,!?;:"“”()]/g, "")}</span>)}
    </div>
  );
}

export function AitaShort({ track, lipMode }) {
  const { fps, width, height, durationInFrames } = useVideoConfig();
  const frame = useCurrentFrame(), t = frame / fps, meta = track.meta || {};
  const secs = durationInFrames / fps, endAt = secs - 2.4;
  const hw = 984, hh = 760; // Ines area: x 48-1032, y 470-1230
  const cardIn = smooth(t / 0.4);
  return (
    <AbsoluteFill style={{ background: "#0e1015", fontFamily: SANS }}>
      {meta.bg && <OffthreadVideo src={staticFile(`chess-host-live2d/${meta.bg}`)} muted style={{ width, height, objectFit: "cover", filter: "brightness(0.5) saturate(0.9)" }} />}
      <div style={{ position: "absolute", left: 48, top: 126, display: "flex", gap: 14, alignItems: "center" }}>
        <span style={{ font: `700 30px ${SANS}`, color: INK, textShadow: SHADOW }}>r/AmItheAsshole</span>
        <span style={{ font: `600 24px ${SANS}`, color: INK, border: "1px solid rgba(241,238,232,0.6)", borderRadius: 999, padding: "4px 16px", background: "rgba(14,16,21,0.55)" }}>{meta.disclosure || "AI host and voice"}</span>
      </div>
      <div style={{ position: "absolute", left: 48, top: 196, width: 984, boxSizing: "border-box", padding: "30px 38px", borderRadius: 28, background: "rgba(20,22,29,0.88)",
        border: "1px solid rgba(255,255,255,0.12)", opacity: cardIn, transform: `translateY(${(1 - cardIn) * -24}px)` }}>
        <div style={{ font: `700 ${meta.title.length > 60 ? 50 : 60}px ${SANS}`, color: INK, lineHeight: 1.12, letterSpacing: "-0.02em", textWrap: "balance" }}>{meta.title}</div>
        <div style={{ font: `500 26px ${SANS}`, color: MUTE, marginTop: 14 }}>Am I the a-hole? Story read by Ines</div>
      </div>
      <div style={{ position: "absolute", left: 48, top: 470, width: hw, height: hh, overflow: "hidden", WebkitMaskImage: "linear-gradient(to bottom, #000 78%, transparent 100%)", maskImage: "linear-gradient(to bottom, #000 78%, transparent 100%)" }}>
        <Host width={hw} height={hh} track={track} lipMode={lipMode} framing="upper" dpr={2} />
      </div>
      <div style={{ position: "absolute", left: 48, top: 1105, width: 840, textAlign: "center", minHeight: 120 }}>
        {t < endAt ? <PopCaptions words={track.words} t={t} /> : (
          <div style={{ font: `800 74px ${SANS}`, color: "#ffe27a", textShadow: SHADOW, opacity: smooth((t - endAt) / 0.3) }}>YTA or NTA?<div style={{ font: `600 40px ${SANS}`, color: INK, marginTop: 10 }}>Tell me in the comments</div></div>
        )}
      </div>
      <div style={{ position: "absolute", left: 48, top: 1496, width: 984, height: 10, borderRadius: 5, background: "rgba(255,255,255,0.18)" }}>
        <div style={{ width: `${interpolate(t, [0, secs], [0, 100], { extrapolateRight: "clamp" })}%`, height: 10, borderRadius: 5, background: "#ffe27a" }} />
      </div>
      <Audio src={staticFile("chess-host-live2d/narration.wav")} />
    </AbsoluteFill>
  );
}
