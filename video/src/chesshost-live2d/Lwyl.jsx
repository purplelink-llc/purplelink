// Lift While You Lose host Short (1080x1920): the chess channel's host (Ines) on top, one fact card, large captions.
// Separate from Dashboard.jsx so the approved chess Short layout is untouched. Host framing, fade and captions follow
// the chess "hosttop" layout; the board is replaced by a card that changes per scene (meta.cards[sceneIndex]).
// Shorts safe zones: nothing below y 1536, nothing right of x 900 below y 900.
import React from "react";
import { AbsoluteFill, Audio, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { Host } from "./Host.jsx";
import { Captions } from "./Dashboard.jsx";

const SANS = "-apple-system, 'Helvetica Neue', Arial, sans-serif";
const C = { bg: "#14171c", ink: "#eceae4", mute: "#9aa0a8", edge: "#2c323b", panel: "#1d2229", accent: "#8fd0b4" };

const sceneAt = (starts, t) => { let k = 0; for (let i = 0; i < starts.length; i++) if (t >= starts[i]) k = i; return k; };

export function LwylShort({ track, lipMode }) {
  const { fps } = useVideoConfig();
  const t = useCurrentFrame() / fps, meta = track.meta || {};
  const sc = sceneAt(track.sceneStarts || [0], t), card = (meta.cards || [])[sc];
  const hw = 984, hh = 700;
  return (
    <AbsoluteFill style={{ background: C.bg, fontFamily: SANS }}>
      <div style={{ position: "absolute", left: 48, top: 126, width: 984, display: "flex", alignItems: "center", justifyContent: "space-between" }}>
        <div style={{ font: `700 54px ${SANS}`, color: C.ink, letterSpacing: "-0.025em", lineHeight: 1.05, whiteSpace: "nowrap" }}>{meta.headline}</div>
        <div style={{ font: `600 26px ${SANS}`, color: C.mute, border: `1px solid ${C.edge}`, borderRadius: 999, padding: "0.35em 0.9em", whiteSpace: "nowrap" }}>AI voice</div>
      </div>
      <div style={{ position: "absolute", left: 48, top: 200, width: hw, height: hh, overflow: "hidden", WebkitMaskImage: "linear-gradient(to bottom, #000 80%, transparent 100%)", maskImage: "linear-gradient(to bottom, #000 80%, transparent 100%)" }}>
        <Host width={hw} height={hh} track={track} lipMode={lipMode} framing="upper" dpr={2} />
      </div>
      {card && <div style={{ position: "absolute", left: 114, top: 860, width: 852, minHeight: 220, boxSizing: "border-box", background: "rgba(29,34,41,0.96)", border: `1px solid ${C.edge}`, borderRadius: 22, padding: "26px 34px", display: "flex", flexDirection: "column", justifyContent: "center", gap: 10 }}>
        <div style={{ font: `700 ${card.big.length > 14 ? 60 : 84}px ${SANS}`, color: C.accent, letterSpacing: "-0.02em", lineHeight: 1.05 }}>{card.big}</div>
        {card.sub && <div style={{ font: `500 32px ${SANS}`, color: C.ink, lineHeight: 1.25 }}>{card.sub}</div>}
      </div>}
      <div style={{ position: "absolute", left: 114, top: 1130, width: 760, textShadow: "0 2px 14px rgba(0,0,0,0.95), 0 0 4px rgba(0,0,0,0.9)" }}>
        <div style={{ minHeight: 190 }}><Captions words={track.words} size={52} t={t} /></div>
      </div>
      <div style={{ position: "absolute", left: 114, top: 1440, width: 760, font: `500 24px ${SANS}`, color: C.mute }}>{meta.disclosure}</div>
      <Audio src={staticFile("chess-host-live2d/narration.wav")} />
    </AbsoluteFill>);
}
