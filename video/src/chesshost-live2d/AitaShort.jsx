// AITA Short with the chess channel's host (Ines, the jenny Live2D model) on screen. 1080x1920, same safe areas as the chess Shorts:
// everything ends above y 1536 (the bottom 20% belongs to the Shorts UI) and stays left of x 900 below y 900 (the action rail).
// Top to bottom: progress bar and AI label, Ines (upper body, no panel, fades at the waist) with 3-word pop captions over her faded
// lower edge, then the Reddit post card (title, body revealed as it is read) over the marble-race background; end card for the last seconds. The chess layout is untouched.
import React from "react";
import { AbsoluteFill, Audio, Loop, OffthreadVideo, staticFile, useCurrentFrame, useVideoConfig, interpolate } from "remotion";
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

// The Reddit post card from the daily AITA format (white card, r/ badge, vote row), moved below the host. The title is fixed; the body
// shows the words spoken so far and scrolls: the newest lines stay at the bottom and older ones leave through a faded top edge.
const BODY_H = 270;
function PostCard({ title, words, t }) {
  const spoken = words.filter((w) => t >= w.start - 0.05);
  const icon = { width: 34, height: 34, fill: "#6b7280" };
  return (
    <div style={{ position: "absolute", left: 48, top: 960, width: 984, height: 548, boxSizing: "border-box", padding: "26px 36px 0", borderRadius: 30, background: "#ffffff", boxShadow: "0 14px 44px rgba(0,0,0,0.45)" }}>
      <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
        <div style={{ width: 46, height: 46, borderRadius: 23, background: "#5b3fa0", color: "#fff", font: `700 24px ${SANS}`, display: "grid", placeItems: "center" }}>r/</div>
        <span style={{ font: `700 28px ${SANS}`, color: "#1c1e24" }}>r/AmItheAsshole</span>
      </div>
      <div style={{ font: `700 44px ${SANS}`, color: "#101218", lineHeight: 1.12, letterSpacing: "-0.015em", marginTop: 16 }}>{title}</div>
      <div style={{ height: BODY_H, marginTop: 14, display: "flex", flexDirection: "column", justifyContent: "flex-end", overflow: "hidden",
        WebkitMaskImage: "linear-gradient(to bottom, transparent 0, #000 22%)", maskImage: "linear-gradient(to bottom, transparent 0, #000 22%)" }}>
        <div style={{ font: `400 36px ${SANS}`, color: "#33363f", lineHeight: 1.3 }}>{spoken.map((w) => w.word).join(" ")}</div>
      </div>
      <div style={{ borderTop: "1px solid #e4e6eb", marginTop: 10, paddingTop: 12, display: "flex", gap: 22, alignItems: "center" }}>
        <svg viewBox="0 0 24 24" {...icon}><path d="M12 3l9 10h-6v8H9v-8H3z" /></svg>
        <svg viewBox="0 0 24 24" {...icon}><path d="M12 21L3 11h6V3h6v8h6z" /></svg>
        <svg viewBox="0 0 24 24" {...icon}><path d="M4 4h16v12H9l-5 4z" /></svg>
      </div>
    </div>
  );
}

export function AitaShort({ track, lipMode }) {
  const { fps, width, height, durationInFrames } = useVideoConfig();
  const frame = useCurrentFrame(), t = frame / fps, meta = track.meta || {};
  const secs = durationInFrames / fps, endAt = secs - 2.4;
  const hw = 984, hh = 760; // Ines area: x 48-1032, y 170-930, fading over the last 22%
  const bodyWords = track.words.slice(meta.bodyStart || 0, meta.bodyEnd || track.words.length);
  return (
    <AbsoluteFill style={{ background: "#0e1015", fontFamily: SANS }}>
      {meta.bg && <Loop durationInFrames={meta.bgFrames || durationInFrames}><OffthreadVideo src={staticFile(`chess-host-live2d/${meta.bg}`)} muted style={{ width, height, objectFit: "cover", filter: "brightness(0.8)" }} /></Loop>}
      <div style={{ position: "absolute", left: 48, top: 92, width: 984, height: 8, borderRadius: 4, background: "rgba(255,255,255,0.22)" }}>
        <div style={{ width: `${interpolate(t, [0, secs], [0, 100], { extrapolateRight: "clamp" })}%`, height: 8, borderRadius: 4, background: "#ffe27a" }} />
      </div>
      <div style={{ position: "absolute", left: 48, top: 118 }}>
        <span style={{ font: `600 26px ${SANS}`, color: INK, border: "1px solid rgba(241,238,232,0.6)", borderRadius: 999, padding: "5px 18px", background: "rgba(14,16,21,0.6)" }}>{meta.disclosure || "AI host and voice"}</span>
      </div>
      <div style={{ position: "absolute", left: 48, top: 170, width: hw, height: hh, overflow: "hidden", WebkitMaskImage: "linear-gradient(to bottom, #000 78%, transparent 100%)", maskImage: "linear-gradient(to bottom, #000 78%, transparent 100%)" }}>
        <Host width={hw} height={hh} track={track} lipMode={lipMode} framing="upper" dpr={2} />
      </div>
      <div style={{ position: "absolute", left: 48, top: 800, width: 840, textAlign: "center", minHeight: 120 }}>
        {t < endAt ? <PopCaptions words={track.words} t={t} /> : (
          <div style={{ font: `800 74px ${SANS}`, color: "#ffe27a", textShadow: SHADOW, opacity: smooth((t - endAt) / 0.3) }}>{meta.endCard || "Am I the jerk?"}{!meta.endCard && <div style={{ font: `600 40px ${SANS}`, color: INK, marginTop: 10 }}>Tell me in the comments</div>}</div>
        )}
      </div>
      <PostCard title={meta.title} words={bodyWords} t={t} />
      <Audio src={staticFile("chess-host-live2d/narration.wav")} />
    </AbsoluteFill>
  );
}
