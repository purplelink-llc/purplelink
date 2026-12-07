// "Save this" carousel slides (1080x1350, 4:5) for The Long Diagonal (Ben 2026-12-06): one board per slide, the answer on the
// next slide, a title slide first and a channel slide last. Positions and answers come from chess-host-live2d/carousel.mjs, which
// takes them from an engine-checked positions file; this file only lays them out.
import React from "react";
import { AbsoluteFill, staticFile } from "remotion";
import { C, SANS, MONO, Board } from "./Dashboard.jsx";

const Brand = ({ n, total }) => (
  <div style={{ position: "absolute", left: 60, right: 60, top: 44, display: "flex", alignItems: "center", gap: 16 }}>
    <img src={staticFile("chess-host-live2d/brand-logo.png")} style={{ width: 54, height: 54, borderRadius: "50%" }} />
    <span style={{ font: `700 30px ${SANS}`, color: C.ink, letterSpacing: "-0.01em" }}>The Long Diagonal</span>
    {total ? <span style={{ marginLeft: "auto", font: `600 28px ${MONO}`, color: C.mute }}>{n}/{total}</span> : null}
  </div>);

export function Slide({ slide }) {
  const s = slide || { kind: "title", title: "", sub: "" };
  if (s.kind === "title" || s.kind === "end") {
    return (
      <AbsoluteFill style={{ background: C.bg, fontFamily: SANS }}>
        <Brand n={s.n} total={s.total} />
        {s.fen && <div style={{ position: "absolute", left: 290, top: 150, opacity: 0.95 }}><Board size={500} fen={s.fen} last={s.last || []} arrows={s.arrows || []} marks={s.marks || []} inCoords={false} /></div>}
        <div style={{ position: "absolute", left: 60, right: 60, top: s.fen ? 700 : 300, display: "flex", flexDirection: "column", gap: 26 }}>
          <div style={{ font: `800 ${s.kind === "title" ? 92 : 76}px ${SANS}`, color: C.ink, letterSpacing: "-0.03em", lineHeight: 1.02 }}>{s.title}</div>
          <div style={{ font: `500 38px ${SANS}`, color: C.mute, lineHeight: 1.3 }}>{s.sub}</div>
          {s.cta && <div style={{ alignSelf: "flex-start", marginTop: 10, padding: "16px 28px", borderRadius: 16, background: C.mark, color: C.bg, font: `700 34px ${SANS}` }}>{s.cta}</div>}
        </div>
      </AbsoluteFill>);
  }
  const answer = s.kind === "a";
  return (
    <AbsoluteFill style={{ background: C.bg, fontFamily: SANS }}>
      <Brand n={s.n} total={s.total} />
      <div style={{ position: "absolute", left: 60, right: 60, top: 124, display: "flex", alignItems: "baseline", gap: 18 }}>
        <span style={{ font: `800 50px ${SANS}`, color: C.ink, letterSpacing: "-0.02em" }}>{s.title}</span>
        <span style={{ font: `500 30px ${SANS}`, color: C.mute }}>{s.tag}</span>
      </div>
      <div style={{ position: "absolute", left: 90, top: 210 }}>
        <Board size={900} fen={s.fen} last={s.last || []} marks={s.marks || []} arrows={s.arrows || []} flip={!!s.flip} />
      </div>
      <div style={{ position: "absolute", left: 60, right: 60, top: 1140, display: "flex", flexDirection: "column", gap: 12 }}>
        {answer && <div style={{ font: `700 40px ${MONO}`, color: C.mark, letterSpacing: "-0.01em" }}>{s.moves}</div>}
        <div style={{ font: `${answer ? 500 : 700} ${answer ? 32 : 42}px ${SANS}`, color: answer ? C.ink : C.ink, lineHeight: 1.28 }}>{s.text}</div>
      </div>
    </AbsoluteFill>);
}
