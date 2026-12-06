// Long-form episode layout (1920x1080): board, host, captions, the card for the current idea, the moves played so far in the current
// line (never upcoming ones), an optional line top right (meta.disclosure, empty by default), and a chapter bar. The track is fetched from the staged
// public folder because an episode is too long to pass as input props.
import React from "react";
import { AbsoluteFill, Audio, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { Host } from "./Host.jsx";
import { C, SANS, MONO, Board, Pill, Captions } from "./Dashboard.jsx";

const smooth = (x) => { const c = Math.min(1, Math.max(0, x)); return c * c * (3 - 2 * c); };
export const fetchTrack = async () => (await fetch(staticFile("chess-host-live2d/track.json"))).json();
export const longMeta = async ({ props }) => { const track = await fetchTrack(); return { durationInFrames: track.frames, props: { ...props, track } }; };

export const lastBefore = (list, t) => { let k = 0; for (let i = 0; i < list.length; i++) if (list[i].t <= t) k = i; return k; };

function Played({ sans, size }) {
  return <div style={{ display: "flex", flexWrap: "wrap", gap: "8px 10px", font: `600 ${size}px ${MONO}`, alignContent: "flex-start" }}>
    {sans.map((s, i) => {
      const n = i % 2 === 0 ? `${i / 2 + 1}.` : "", last = i === sans.length - 1;
      return <span key={i} style={{ padding: "5px 12px", borderRadius: 10, background: last ? C.mark : "transparent", color: last ? C.bg : C.ink, border: `1px solid ${last ? C.mark : C.edge}` }}>{n}{s}</span>;
    })}
  </div>;
}

export function Long({ track, lipMode }) {
  const { fps, width, durationInFrames } = useVideoConfig();
  const t = useCurrentFrame() / fps, dur = durationInFrames / fps;
  const ev = track.board[lastBefore(track.board, t)];
  const ci = lastBefore(track.chapters, t), chapter = track.chapters[ci];
  const appear = smooth((t - ev.t) / 0.4);
  const card = ev.card || { title: track.meta.title, text: "" };
  const chapEnd = (i) => (i + 1 < track.chapters.length ? track.chapters[i + 1].t : dur);
  return (
    <AbsoluteFill style={{ background: C.bg, fontFamily: SANS }}>
      <div style={{ position: "absolute", left: 48, top: 26, right: 48, height: 56, display: "flex", alignItems: "center", gap: 18 }}>
        <span style={{ font: `700 30px ${SANS}`, color: C.ink, letterSpacing: "-0.015em", whiteSpace: "nowrap" }}>{track.meta.title}</span>
        <span style={{ font: `500 22px ${SANS}`, color: C.mute, whiteSpace: "nowrap" }}>{chapter.title}</span>
        <span style={{ marginLeft: "auto", font: `500 22px ${SANS}`, color: C.mute, whiteSpace: "nowrap" }}>{track.meta.disclosure || ""}</span>
      </div>
      <div style={{ position: "absolute", left: 48, top: 100 }}>
        <Board size={880} fen={ev.fen} last={ev.last} marks={ev.marks} arrows={ev.arrows} appear={appear} />
      </div>
      <div style={{ position: "absolute", left: 968, top: 100, width: 904, display: "flex", flexDirection: "column", gap: 22 }}>
        <div style={{ display: "flex", gap: 20 }}>
          <div style={{ width: 400, height: 400, borderRadius: 22, overflow: "hidden", position: "relative", background: "linear-gradient(180deg, #232733, #2c3140)", border: `1px solid ${C.edge}`, flex: "none" }}>
            <Host width={400} height={400} track={track} lipMode={lipMode} framing="face" dpr={2} />
          </div>
          <div style={{ flex: 1, minWidth: 0, height: 400, background: C.panel, border: `1px solid ${C.edge}`, borderRadius: 22, padding: "28px 32px", boxSizing: "border-box", display: "flex", flexDirection: "column" }}>
            <div style={{ font: `700 44px ${SANS}`, color: C.ink, letterSpacing: "-0.02em", lineHeight: 1.1 }}>{card.title}</div>
            {card.text && <div style={{ font: `500 26px ${SANS}`, color: C.mute, marginTop: 12, lineHeight: 1.3 }}>{card.text}</div>}
          </div>
        </div>
        <div style={{ minHeight: 190 }}><Captions words={track.words} size={54} t={t} /></div>
        <div style={{ background: C.panel, border: `1px solid ${C.edge}`, borderRadius: 22, padding: "18px 26px", boxSizing: "border-box", height: 236, overflow: "hidden" }}>
          <div style={{ font: `600 19px ${SANS}`, color: C.mute, marginBottom: 10 }}>Moves so far</div>
          <Played sans={ev.sans} size={24} />
        </div>
      </div>
      <div style={{ position: "absolute", left: 48, right: 48, top: 1008, height: 12, display: "flex", gap: 6 }}>
        {track.chapters.map((c, i) => {
          const fill = i < ci ? 1 : i === ci ? Math.min(1, (t - c.t) / (chapEnd(i) - c.t)) : 0;
          return <div key={i} style={{ flex: chapEnd(i) - c.t, height: 12, borderRadius: 6, background: C.edge, overflow: "hidden" }}><div style={{ width: `${fill * 100}%`, height: "100%", background: i === ci ? C.mark : C.good }} /></div>;
        })}
      </div>
      <Audio src={staticFile("chess-host-live2d/narration.wav")} />
    </AbsoluteFill>);
}

// Vertical clip of a long episode (1080x1920) for Shorts: one chapter (the trap, the three mistakes) with a stock intro and outro,
// cut by weekly/longs/clips.py into its own storyboard. YouTube draws its buttons over the right edge (x > ~940) and its title over
// the bottom (y > ~1650), so the card, host and captions stay left of 920 and above 1650; the board may run under the buttons' top.
export function LongTall({ track, lipMode }) {
  const { fps, durationInFrames } = useVideoConfig();
  const t = useCurrentFrame() / fps, dur = durationInFrames / fps;
  const ev = track.board[lastBefore(track.board, t)];
  const appear = smooth((t - ev.t) / 0.4);
  const card = ev.card || { title: track.meta.title, text: "" };
  return (
    <AbsoluteFill style={{ background: C.bg, fontFamily: SANS }}>
      <div style={{ position: "absolute", left: 40, top: 56, width: 880, display: "flex", flexDirection: "column", gap: 6 }}>
        <span style={{ font: `700 46px ${SANS}`, color: C.ink, letterSpacing: "-0.015em", whiteSpace: "nowrap" }}>{track.meta.title}</span>
        <span style={{ font: `500 30px ${SANS}`, color: C.mute, whiteSpace: "nowrap" }}>{track.meta.clipTitle || ""}</span>
      </div>
      <div style={{ position: "absolute", left: 40, top: 190 }}>
        <Board size={1000} fen={ev.fen} last={ev.last} marks={ev.marks} arrows={ev.arrows} appear={appear} />
      </div>
      <div style={{ position: "absolute", left: 40, top: 1222, width: 880, display: "flex", gap: 20 }}>
        <div style={{ width: 280, height: 280, borderRadius: 22, overflow: "hidden", position: "relative", background: "linear-gradient(180deg, #232733, #2c3140)", border: `1px solid ${C.edge}`, flex: "none" }}>
          <Host width={280} height={280} track={track} lipMode={lipMode} framing="face" dpr={2} />
        </div>
        <div style={{ flex: 1, minWidth: 0, height: 280, background: C.panel, border: `1px solid ${C.edge}`, borderRadius: 22, padding: "24px 28px", boxSizing: "border-box", display: "flex", flexDirection: "column", overflow: "hidden" }}>
          <div style={{ font: `700 40px ${SANS}`, color: C.ink, letterSpacing: "-0.02em", lineHeight: 1.1 }}>{card.title}</div>
          {card.text && <div style={{ font: `500 27px ${SANS}`, color: C.mute, marginTop: 12, lineHeight: 1.3 }}>{card.text}</div>}
        </div>
      </div>
      <div style={{ position: "absolute", left: 40, top: 1530, width: 880, height: 120, overflow: "hidden" }}><Captions words={track.words} size={50} t={t} /></div>
      <div style={{ position: "absolute", left: 40, top: 1206, width: 880, height: 6, borderRadius: 3, background: C.edge, overflow: "hidden" }}>
        <div style={{ width: `${Math.min(1, t / dur) * 100}%`, height: "100%", background: C.mark }} />
      </div>
      <Audio src={staticFile("chess-host-live2d/narration.wav")} />
    </AbsoluteFill>);
}

// Thumbnails for Test & Compare, 1280x720 stills. Host pose comes from the frame chosen when the still is rendered.
const THUMB = {
  A: { fen: "r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3", last: ["f1", "c4"], arrows: [["c4", "f7"]], marks: [], words: ["3 IDEAS"], host: 280 },
  B: { fen: "r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3", last: ["f1", "c4"], arrows: [], marks: [], words: ["DON'T", "MEMORISE"], host: 210, strike: true },
  C: { fen: "rn1q1bnr/ppp1kB1p/3p2p1/3NN3/4P3/8/PPPP1PPP/R1BbK2R b KQ - 2 7", last: ["c3", "d5"], arrows: [], marks: ["d5"], words: ["MATE", "ON MOVE 7"], host: 300 },
  // episode 2 (Queen's Gambit): positions are reached by python-chess from the named lines in ep02/storyboard.json
  QA: { fen: "rnbqkbnr/ppp1pppp/8/3p4/2PP4/8/PP2PPPP/RNBQKBNR b KQkq - 0 2", last: ["c2", "c4"], arrows: [["c4", "d5"]], marks: ["d5"], words: ["NOT A", "GAMBIT"], host: 200 },
  QB: { fen: "r1bqkb1r/pppn1ppp/8/3n2B1/3P4/8/PP2PPPP/R2QKBNR w KQkq - 0 7", last: ["f6", "d5"], arrows: [["g5", "d8"]], marks: [], words: ["ELEPHANT", "TRAP"], host: 220 },
  QC: { fen: "r1bqkb1r/pppn1ppp/5n2/3p2B1/3P4/2N5/PP2PPPP/R2QKBNR w KQkq - 0 6", last: ["e6", "d5"], arrows: [["c3", "d5"]], marks: ["d5"], words: ["FREE", "PAWN?"], host: 200 },
  // episode 3 (Sicilian, Kan): positions from the named lines in ep03/storyboard.json
  RA: { fen: "rnbqkbnr/pp1ppppp/8/2p5/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2", last: ["c7", "c5"], arrows: [["c5", "d4"]], marks: ["d4"], words: ["BLACK", "FIGHTS"], host: 200 },
  RB: { fen: "rnbqkbnr/1p1p1ppp/p7/4p3/3NPB2/8/PPP2PPP/RN1QKB1R w KQkq - 0 6", last: ["e6", "e5"], arrows: [["e5", "f4"], ["e5", "d4"]], marks: [], words: ["PAWN", "FORK"], host: 200 },
  RC: { fen: "rnbqkbnr/1p1p1ppp/p3p3/8/3NP3/8/PPP2PPP/RNBQKB1R w KQkq - 0 5", last: ["a7", "a6"], arrows: [], marks: ["b5"], words: ["THE", "KAN"], host: 200 },
};
export function Thumb({ track, variant = "A" }) {
  const v = THUMB[variant], ev = { fen: v.fen, last: v.last };
  return (
    <AbsoluteFill style={{ background: "#12141a", fontFamily: SANS }}>
      <div style={{ position: "absolute", left: 40, top: 50 }}><Board size={620} fen={ev.fen} last={ev.last} marks={v.marks} arrows={v.arrows} /></div>
      {v.strike && <div style={{ position: "absolute", left: 700, top: 40, display: "flex", flexDirection: "column", gap: 6 }}>
        {["1.e4 e5", "2.Nf3 Nc6", "3.Bc4 Bc5", "4.c3 Nf6"].map((m) => <div key={m} style={{ font: `600 38px ${MONO}`, color: C.mute, textDecoration: "line-through", textDecorationColor: "#d96a5a", textDecorationThickness: 5 }}>{m}</div>)}
      </div>}
      <div style={{ position: "absolute", left: 690, top: v.strike ? 250 : 120, width: 560, display: "flex", flexDirection: "column" }}>
        {v.words.map((w) => <div key={w} style={{ font: `800 ${w.length > 7 ? 98 : 150}px ${SANS}`, color: variant === "C" || variant === "QC" || variant === "RC" ? C.mark : C.ink, letterSpacing: "-0.03em", lineHeight: 1.0 }}>{w}</div>)}
      </div>
      <div style={{ position: "absolute", right: 36, bottom: 30, width: v.host, height: v.host, borderRadius: 24, overflow: "hidden", background: "linear-gradient(180deg, #232733, #2c3140)", border: `2px solid ${C.edge}` }}>
        <Host width={v.host} height={v.host} track={track} lipMode="vowel" framing="face" dpr={2} />
      </div>
    </AbsoluteFill>);
}
