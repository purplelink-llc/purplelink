// Clickbait-style long-video thumbnails (Ben 2026-12-06): the big-chess-YouTuber genre, not any one creator's branding.
// Huge cut-out host with an exaggerated expression and a white sticker outline, saturated background, a tilted board with a red
// arrow and ring, two short shouted lines in heavy outlined type. 1280x720 stills for Test & Compare; three variants per episode.
// Words must stay true to the episode (each line below is checked against its storyboard), clickbait in tone only.
import React from "react";
import { AbsoluteFill, staticFile } from "remotion";
import { Host } from "./Host.jsx";
import { Board, SANS } from "./Dashboard.jsx";

// Expressions as parameter pins (applied after pose, lip-sync and physics, so they win). Missing ids are skipped by Host.
const FACE = {
  shock: ["ParamEyeLOpen=1.25", "ParamEyeROpen=1.25", "ParamEyeLSmile=0", "ParamEyeRSmile=0", "ParamBrowRY=1", "ParamBrowLY=1", "ParamMouthOpenY=1", "ParamMouthForm=-0.7", "ParamAngleZ=7", "ParamAngleX=-6"],
  smug: ["ParamEyeLOpen=0.6", "ParamEyeROpen=0.6", "ParamEyeLSmile=0.55", "ParamEyeRSmile=0.55", "ParamMouthOpenY=0.12", "ParamMouthForm=1", "ParamAngleX=-14", "ParamAngleZ=-8", "ParamBrowLAngle=0.6", "ParamBrowRAngle=-0.6", "ParamCheek=0.4"],
  excited: ["ParamEyeLOpen=0.15", "ParamEyeROpen=0.15", "ParamEyeLSmile=1", "ParamEyeRSmile=1", "ParamMouthOpenY=1", "ParamMouthForm=1", "ParamCheek=1", "ParamAngleZ=9", "ParamBrowRY=0.8", "ParamBrowLY=0.8"],
};
const BG = {
  red: "radial-gradient(circle at 72% 38%, #ff6a3d 0%, #d8261c 45%, #5c0909 100%)",
  yellow: "radial-gradient(circle at 72% 38%, #fff07a 0%, #ffc21a 40%, #c25a00 100%)",
  blue: "radial-gradient(circle at 72% 38%, #7fd0ff 0%, #2a7fe0 45%, #0b2560 100%)",
};
const ITALIAN = "r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3";
const LEGAL_MATE = "rn1q1bnr/ppp1kB1p/3p2p1/3NN3/4P3/8/PPPP1PPP/R1BbK2R b KQ - 2 7";
export const HYPE = {
  // ep01, Legal trap: the queen is given away on purpose, mate follows on move 7
  L1: { fen: LEGAL_MATE, rings: ["e7"], arrows: [], lines: ["MATE ON", "MOVE 7?!"], face: "shock", bg: "red" },
  L2: { fen: LEGAL_MATE, rings: ["d1"], arrows: [["d5", "e7"]], lines: ["DON'T TAKE", "THE QUEEN"], face: "smug", bg: "yellow" },
  L3: { fen: ITALIAN, rings: ["f7"], arrows: [["c4", "f7"]], lines: ["THE WEAKEST", "SQUARE"], face: "excited", bg: "blue" },
  // ep02, Queen's Gambit
  Q1: { fen: "r1bqkb1r/pppn1ppp/5n2/3p2B1/3P4/2N5/PP2PPPP/R2QKBNR w KQkq - 0 6", rings: ["d5"], arrows: [["c3", "d5"]], lines: ["FREE", "PAWN?!"], face: "shock", bg: "red" },
  Q2: { fen: "r1bqkb1r/pppn1ppp/8/3n2B1/3P4/8/PP2PPPP/R2QKBNR w KQkq - 0 7", rings: ["d8"], arrows: [["g5", "d8"]], lines: ["IT'S A", "TRAP!"], face: "excited", bg: "yellow" },
  Q3: { fen: "rnbqkbnr/ppp1pppp/8/3p4/2PP4/8/PP2PPPP/RNBQKBNR b KQkq - 0 2", rings: ["c4"], arrows: [["d5", "c4"]], lines: ["NOT A", "GAMBIT"], face: "smug", bg: "blue" },
  // ep03, Sicilian Kan
  S1: { fen: "rnbqkbnr/1p1p1ppp/p7/4p3/3NPB2/8/PPP2PPP/RN1QKB1R w KQkq - 0 6", rings: ["e5"], arrows: [["e5", "f4"], ["e5", "d4"]], lines: ["PAWN", "FORK!"], face: "shock", bg: "red" },
  S2: { fen: "rnbqkbnr/pp1ppppp/8/2p5/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2", rings: ["c5"], arrows: [["c5", "d4"]], lines: ["BLACK", "FIGHTS BACK"], face: "smug", bg: "yellow" },
  S3: { fen: "rnbqkbnr/1p1p1ppp/p3p3/8/3NP3/8/PPP2PPP/RNBQKB1R w KQkq - 0 5", rings: ["a6"], arrows: [], lines: ["THEY", "FEAR IT"], face: "excited", bg: "blue" },
};

const shout = (size, color) => ({ font: `900 ${size}px ${SANS}`, color, letterSpacing: "-0.035em", lineHeight: 0.95, WebkitTextStroke: `${Math.round(size * 0.11)}px #0a0a0a`, paintOrder: "stroke fill", textShadow: "0 8px 0 #0a0a0a, 0 14px 28px rgba(0,0,0,0.55)", whiteSpace: "nowrap" });
// White sticker outline that follows the host's transparent edge, then a soft drop shadow.
const STICKER = ["7px 0", "-7px 0", "0 7px", "0 -7px", "5px 5px", "-5px 5px", "5px -5px", "-5px -5px"].map((o) => `drop-shadow(${o} 0 #ffffff)`).join(" ") + " drop-shadow(0 18px 30px rgba(0,0,0,0.45))";

export function ThumbHype({ track, variant = "L1" }) {
  // A storyboard can carry its own thumbnails: meta.hype = { "<variant>": { fen, rings, arrows, lines, face, bg } } (weekly long job)
  const v = track?.meta?.hype?.[variant] || HYPE[variant] || HYPE.L1;
  const hostTrack = React.useMemo(() => track && { ...track, hostPin: [...(track.hostPin || []), ...FACE[v.face]] }, [track, v.face]);
  const longest = Math.max(...v.lines.map((l) => l.length)), size = longest > 9 ? 98 : 106; // two lines must end above the board (top 236 at -4 deg)
  return (
    <AbsoluteFill style={{ background: BG[v.bg], fontFamily: SANS, overflow: "hidden" }}>
      <div style={{ position: "absolute", left: 46, top: 236, transform: "rotate(-4deg)", borderRadius: 14, boxShadow: "0 0 0 9px #ffffff, 0 24px 48px rgba(0,0,0,0.5)" }}>
        <Board size={452} fen={v.fen} last={[]} marks={[]} arrows={v.arrows} rings={v.rings} arrowColor="#ff2a2a" radius={14} coordSize={0} inCoords={false} />
      </div>
      <div style={{ position: "absolute", right: -60, top: -10, width: 760, height: 760, filter: STICKER }}>
        {hostTrack && <Host width={760} height={760} track={hostTrack} lipMode="vowel" framing="bust" dpr={2} />}
      </div>
      <div style={{ position: "absolute", left: 34, top: 18, transform: "rotate(-3deg)", transformOrigin: "0 0", display: "flex", flexDirection: "column", gap: 4 }}>
        <div style={shout(size, "#ffffff")}>{v.lines[0]}</div>
        <div style={shout(size, "#ffe14a")}>{v.lines[1]}</div>
      </div>
    </AbsoluteFill>);
}

// Channel banner, 2560x1440. Everything that matters sits inside YouTube's safe area (1546x423, centred: x 507-2053, y 508-931);
// the rest is background that TVs show and phones crop. Logo left, name and line in the middle, Ines on the right.
export function ChannelBanner({ track }) {
  const hostTrack = React.useMemo(() => track && { ...track, hostPin: [...(track.hostPin || []), ...FACE.smug.filter((p) => !/Angle/.test(p)), "ParamAngleX=-8"] }, [track]);
  return (
    <AbsoluteFill style={{ background: "radial-gradient(ellipse at 60% 50%, #1d2b52 0%, #0f1a36 45%, #070c1c 100%)", fontFamily: SANS, overflow: "hidden" }}>
      <div style={{ position: "absolute", left: 0, top: 0, width: 2560, height: 1440, backgroundImage: "repeating-linear-gradient(45deg, rgba(255,255,255,0.035) 0 80px, transparent 80px 160px)" }} />
      <div style={{ position: "absolute", left: 530, top: 560, width: 320, height: 320, borderRadius: "50%", overflow: "hidden", boxShadow: "0 0 0 8px #f6efe2, 0 20px 50px rgba(0,0,0,0.5)" }}>
        <img src={staticFile("chess-host-live2d/brand-logo.png")} style={{ width: 320, height: 320 }} />
      </div>
      <div style={{ position: "absolute", left: 890, top: 612, width: 720 }}>
        <div style={{ font: `800 100px ${SANS}`, color: "#f6efe2", letterSpacing: "-0.03em", lineHeight: 1.0 }}>The Long Diagonal</div>
        <div style={{ font: `600 40px ${SANS}`, color: "#e8b04a", marginTop: 22 }}>A chess puzzle every day, with Ines</div>
      </div>
      <div style={{ position: "absolute", left: 1590, top: 476, width: 470, height: 470, WebkitMaskImage: "linear-gradient(to bottom, #000 85%, transparent 100%)", maskImage: "linear-gradient(to bottom, #000 85%, transparent 100%)" }}>
        {hostTrack && <Host width={470} height={470} track={hostTrack} lipMode="vowel" framing="bust" dpr={2} />}
      </div>
    </AbsoluteFill>);
}
