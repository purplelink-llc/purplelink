import React from "react";
import { AbsoluteFill, Audio, Img, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { C, FONT_BODY, FONT_DISPLAY, FORMATS, clamp01, expoOut } from "../theme.js";
import { Captions } from "../Captions.jsx";
import { useFonts } from "../V2.jsx";

const BG = "oklch(17% 0.08 310)";
const CARD = "oklch(24% 0.1 310)";
const LINE = "oklch(36% 0.1 310)";
const TEXT = "oklch(97% 0.01 310)";
const MUTED = "oklch(78% 0.05 310)";
const ACCENT = "oklch(82% 0.13 310)";

const fmtInt = (n) => String(Math.round(n));
const fmtMoney = (c) => `$${(c / 100).toFixed(2)}`;

// One stat tile. `at` is the second its scene starts; the number counts up over 0.8 s from then, and the tile is dim until it does.
function Tile({ label, value, format, at, t, x, y, w }) {
  const p = clamp01((t - at) / 0.8), lit = clamp01((t - at + 0.1) / 0.25);
  const shown = format(value * expoOut(p));
  return (
    <div style={{ position: "absolute", left: x, top: y, width: w, height: 150, borderRadius: 28, background: CARD, border: `2px solid ${lit > 0.5 ? ACCENT : LINE}`, padding: "20px 28px", boxSizing: "border-box", opacity: 0.45 + 0.55 * lit }}>
      <div style={{ fontFamily: FONT_BODY, fontSize: 28, color: MUTED, fontWeight: 600, letterSpacing: 0.3 }}>{label}</div>
      <div style={{ fontFamily: FONT_DISPLAY, fontSize: 72, color: TEXT, fontWeight: 600, lineHeight: 1.05, fontVariantNumeric: "tabular-nums" }}>{lit > 0 ? shown : "–"}</div>
    </div>
  );
}

export function OneDollar({ track }) {
  useFonts();
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = frame / fps;
  const { stats, day, starts, words, shot, shotAspect, url, disclosure } = track;
  const S = (k) => (starts[k] === undefined ? 1e9 : starts[k]);
  const urlP = expoOut(clamp01((t - S("url") + 0.1) / 0.5));
  const dayP = expoOut(clamp01((t - 0.05) / 0.5));
  const shotW = 640, shotH = Math.round(shotW * shotAspect), shotX = (1080 - shotW) / 2, shotY = 350;
  const gridY = shotY + shotH + 40, tw = 456;
  return (
    <AbsoluteFill style={{ background: BG }}>
      <div style={{ position: "absolute", top: 118, left: 0, right: 0, textAlign: "center", fontFamily: FONT_BODY, fontSize: 24, color: MUTED, fontWeight: 600 }}>{disclosure}</div>
      <div style={{ position: "absolute", top: 196, left: 0, right: 0, textAlign: "center", opacity: dayP, transform: `translateY(${(1 - dayP) * 24}px)` }}>
        <div style={{ fontFamily: FONT_BODY, fontSize: 34, color: ACCENT, fontWeight: 700, letterSpacing: 3 }}>{`DAY ${day}`}</div>
        <div style={{ fontFamily: FONT_DISPLAY, fontSize: 64, color: TEXT, fontWeight: 600, lineHeight: 1.1, marginTop: 6 }}>The One Dollar Experiment</div>
      </div>
      <div style={{ position: "absolute", left: shotX, top: shotY, width: shotW, height: shotH, borderRadius: 32, overflow: "hidden", border: `2px solid ${LINE}`, boxShadow: "0 24px 60px oklch(8% 0.05 310 / 0.6)", opacity: expoOut(clamp01((t - 0.2) / 0.6)) }}>
        <Img src={staticFile(shot)} style={{ width: "100%", height: "100%", display: "block" }} />
      </div>
      <div style={{ opacity: 1 - urlP }}>
        <Tile label="People who visited" value={stats.visitors} format={fmtInt} at={S("visitors")} t={t} x={72} y={gridY} w={tw} />
        <Tile label="Gifts so far" value={stats.contributors} format={fmtInt} at={S("gifts")} t={t} x={72 + tw + 24} y={gridY} w={tw} />
        <Tile label="Payment fees" value={stats.feesCents} format={fmtMoney} at={S("fees")} t={t} x={72} y={gridY + 174} w={tw} />
        <Tile label="Kept after fees" value={stats.netCents} format={fmtMoney} at={S("fees")} t={t} x={72 + tw + 24} y={gridY + 174} w={tw} />
      </div>
      <div style={{ position: "absolute", left: 72, right: 72, top: gridY, height: 324, borderRadius: 32, background: CARD, border: `2px solid ${ACCENT}`, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", gap: 14, opacity: urlP, transform: `scale(${0.96 + 0.04 * urlP})` }}>
        <div style={{ fontFamily: FONT_BODY, fontSize: 32, color: MUTED, fontWeight: 600 }}>Live numbers, updated all day</div>
        <div style={{ fontFamily: FONT_DISPLAY, fontSize: 60, color: TEXT, fontWeight: 600, textAlign: "center", lineHeight: 1.1 }}>{url}</div>
      </div>
      <Captions words={words} t={t} fmt={FORMATS["9x16"]} />
      <Audio src={staticFile("onedollar/narration.wav")} />
    </AbsoluteFill>
  );
}
