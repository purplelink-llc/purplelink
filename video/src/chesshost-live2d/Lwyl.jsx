// Lift While You Lose host Short (1080x1920): the chess channel's host (Ines) on top, one fact card, large captions.
// Separate from Dashboard.jsx so the approved chess Short layout is untouched. Host framing, fade and captions follow
// the chess "hosttop" layout; the board is replaced by a card that changes per scene (meta.cards[sceneIndex]).
// Shorts safe zones: nothing below y 1536, nothing right of x 900 below y 900.
import React from "react";
import { AbsoluteFill, Audio, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { Host } from "./Host.jsx";
import { Captions } from "./Dashboard.jsx";
import "../../lwyl-host/figures.js"; // the site's own exercise drawings (copy of figures.js on liftwhileyoulose.com)

const SANS = "-apple-system, 'Helvetica Neue', Arial, sans-serif";
const C = { bg: "#14171c", ink: "#eceae4", mute: "#9aa0a8", edge: "#2c323b", panel: "#1d2229", accent: "#8fd0b4" };

const sceneAt = (starts, t) => { let k = 0; for (let i = 0; i < starts.length; i++) if (t >= starts[i]) k = i; return k; };

// "One move" format (2026-12-28): no host. The site's drawing does the movement, and in the follow-along episodes it counts the
// repetitions. meta.move = chair | wall | row | bridge | heel, meta.reps = { scene, count, sec } (the scene's hold must cover count x sec).
const Y = { bg: "#FFC72C", ink: "#16181D", soft: "#4A3D10" };
// "lift while you lose dot com" is how the voice says it; the caption shows the address.
function siteName(words) {
  const say = ["lift", "while", "you", "lose", "dot", "com"], out = [];
  for (let i = 0; i < words.length; i++) {
    if (say.every((x, k) => (words[i + k]?.word || "").toLowerCase().replace(/[^a-z]/g, "") === x)) { out.push({ word: "liftwhileyoulose.com.", start: words[i].start, end: words[i + 5].end }); i += 5; } else out.push(words[i]);
  }
  return out;
}
function MoveCaptions({ words, t }) {
  const chunks = React.useMemo(() => { const out = []; let cur = []; for (const w of siteName(words)) { cur.push(w); if (/[.!?]$/.test(w.word) || cur.length >= 9) { out.push(cur); cur = []; } } if (cur.length) out.push(cur); return out; }, [words]);
  const c = chunks.find((ch) => t < ch[ch.length - 1].end + 0.5);
  if (!c || t < c[0].start - 0.15) return null;
  return <div style={{ font: `750 58px ${SANS}`, color: Y.ink, lineHeight: 1.16, letterSpacing: "-0.02em", textWrap: "balance" }}>{c.map((w) => w.word).join(" ")}</div>;
}
function MoveShort({ track }) {
  const { fps } = useVideoConfig();
  const t = useCurrentFrame() / fps, meta = track.meta, starts = track.sceneStarts || [0], reps = meta.reps;
  const FIG = globalThis.LWYL_FIG, lie = !!FIG.MOVES[meta.move].lie;
  let sec = 3.6, from = 0, count = null, still = false;
  if (reps) {
    const next = starts[reps.scene + 1] ?? Infinity, last = track.words.filter((w) => w.start >= starts[reps.scene] - 0.05 && w.start < next).pop();
    from = (last ? last.end : starts[reps.scene]) + 0.5; sec = reps.sec;
    const k = (t - from) / sec;
    still = k < 0 || k >= reps.count;
    if (!still) count = Math.floor(k) + 1;
  }
  const wave = (k) => (1 - Math.cos((k % 1) * 2 * Math.PI)) / 2;
  const intro = reps && starts[1] ? t / starts[1] : 1; // one demonstration repetition while the title is read
  const phase = !still ? wave((t - from) / sec) : intro < 1 ? wave(intro) : 0;
  const w = lie ? 984 : 660, h = lie ? Math.round(984 * 114 / 270) : Math.round(660 * 258 / 270);
  return (
    <AbsoluteFill style={{ background: Y.bg, fontFamily: SANS, "--fig-ground": Y.bg }}>
      <div style={{ position: "absolute", left: 60, top: 140, font: `750 38px ${SANS}`, color: Y.ink }}>{meta.headline}</div>
      <div style={{ position: "absolute", left: 60, top: 200, width: 960, font: `850 104px ${SANS}`, color: Y.ink, letterSpacing: "-0.045em", lineHeight: 0.98, textWrap: "balance" }}>{meta.title}</div>
      <svg viewBox={lie ? "20 130 270 114" : "20 -14 270 258"} width={w} height={h} style={{ position: "absolute", left: lie ? 48 : 210, top: 1120 - h }} dangerouslySetInnerHTML={{ __html: FIG.body(meta.move, phase) }} />
      <div style={{ position: "absolute", left: 60, top: 1172, width: 820 }}>
        {count ? <div style={{ font: `850 190px ${SANS}`, color: Y.ink, letterSpacing: "-0.05em", lineHeight: 1, fontVariantNumeric: "tabular-nums" }}>{count}<span style={{ fontSize: 64, letterSpacing: "-0.02em" }}> of {reps.count}</span></div> : <MoveCaptions words={track.words} t={t} />}
      </div>
      <div style={{ position: "absolute", left: 60, top: 1450, width: 820, font: `600 30px ${SANS}`, color: Y.soft }}>Education, not medical advice. AI voice.</div>
      <Audio src={staticFile("chess-host-live2d/narration.wav")} />
    </AbsoluteFill>);
}

export function LwylShort(props) {
  return props.track.meta && props.track.meta.move ? <MoveShort {...props} /> : <HostShort {...props} />;
}

function HostShort({ track, lipMode }) {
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
