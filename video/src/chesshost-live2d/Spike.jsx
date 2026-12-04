// Spike compositions: the host alone on a key colour, and the host in a corner over a board placeholder.
// The board is a stand-in only; the real renderer is a later task. Layout mirrors the VRM spike so the clips compare.
import React from "react";
import { AbsoluteFill, Audio, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { Host } from "./Host.jsx";

const INK = "#e9e6df", BG = "#15171c", PANEL = "#1e2128", LIGHT = "#c9c2b1", DARK = "#6f7f73", MARK = "#d9a441";
const SANS = "-apple-system, 'Helvetica Neue', Arial, sans-serif";

function Board({ size, marks = [] }) {
  const sq = size / 8;
  return (
    <div style={{ width: size, height: size, position: "relative", borderRadius: 10, overflow: "hidden", boxShadow: "0 18px 50px rgba(0,0,0,0.45)" }}>
      {Array.from({ length: 64 }, (_, i) => {
        const r = Math.floor(i / 8), c = i % 8, name = "abcdefgh"[c] + (8 - r);
        return <div key={i} style={{ position: "absolute", left: c * sq, top: r * sq, width: sq, height: sq, background: (r + c) % 2 ? DARK : LIGHT,
          boxShadow: marks.includes(name) ? `inset 0 0 0 ${Math.round(sq * 0.07)}px ${MARK}` : "none" }} />;
      })}
      <div style={{ position: "absolute", left: 14, bottom: 10, font: `600 ${Math.round(size * 0.022)}px ${SANS}`, color: "rgba(0,0,0,0.55)" }}>board placeholder</div>
    </div>
  );
}

function Caption({ words, size }) {
  const { fps } = useVideoConfig();
  const t = useCurrentFrame() / fps;
  const i = words.findIndex((w) => t < w.end + 0.25);
  if (i < 0) return null;
  const a = Math.floor(i / 7) * 7;
  return <div style={{ font: `500 ${size}px ${SANS}`, color: INK, lineHeight: 1.3, textWrap: "balance" }}>
    {words.slice(a, a + 7).map((w, k) => <span key={k} style={{ opacity: t >= w.start ? 1 : 0.35 }}>{w.word} </span>)}
  </div>;
}

const Label = ({ size }) => (
  <div style={{ font: `600 ${size}px ${SANS}`, color: "rgba(233,230,223,0.7)", border: "1px solid rgba(233,230,223,0.3)", borderRadius: 999, padding: "0.35em 0.9em", width: "fit-content" }}>AI voice</div>
);

export function HostOnly({ track, lipMode, keyColor = "#00b140" }) {
  const { width, height } = useVideoConfig();
  return (
    <AbsoluteFill style={{ background: keyColor }}>
      <Host width={width} height={height} track={track} lipMode={lipMode} framing="waist" />
      <Audio src={staticFile("chess-host-live2d/narration.wav")} />
    </AbsoluteFill>
  );
}

export function HostOverBoard({ track, lipMode }) {
  const { width, height } = useVideoConfig();
  const tall = height > width;
  const board = tall ? 960 : 900;
  const hw = tall ? 520 : 560, hh = tall ? 620 : 640;
  return (
    <AbsoluteFill style={{ background: BG }}>
      <div style={{ position: "absolute", left: tall ? 60 : 90, top: tall ? 150 : 90 }}><Board size={board} marks={["e5", "e1"]} /></div>
      <div style={{ position: "absolute", left: tall ? 60 : 1080, top: tall ? 1180 : 90, width: tall ? 400 : 750, display: "grid", gap: 26 }}>
        <Label size={tall ? 26 : 24} />
        <Caption words={track.words} size={tall ? 44 : 46} />
      </div>
      <div style={{ position: "absolute", right: tall ? 50 : 90, bottom: tall ? 110 : 90, width: hw, height: hh, borderRadius: 28, overflow: "hidden",
        background: `linear-gradient(180deg, ${PANEL}, #2a2f3a)`, boxShadow: "0 18px 50px rgba(0,0,0,0.45)" }}>
        <Host width={hw} height={hh} track={track} lipMode={lipMode} framing="bust" dpr={2} />
      </div>
      <Audio src={staticFile("chess-host-live2d/narration.wav")} />
    </AbsoluteFill>
  );
}
