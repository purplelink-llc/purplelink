// Stream layout modelled on the owner's old Twitch overlay: big board on the left, tagline and stats table top right,
// a game-widget column in the middle, goals and a wordmark beside a neon-framed facecam (here the host), and a ticker along
// the bottom. Chat becomes captions, and the follower ticker becomes puzzle info: nothing here pretends to be live viewers.
import React from "react";
import { AbsoluteFill, Audio, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { Host } from "./Host.jsx";
import { Board, C, SANS, MONO, Captions, Moves, Sparkline, scoreText, mateDist, useState_ } from "./Dashboard.jsx";

const BLUE_L = "#dee3e6", BLUE_D = "#8ca2ad", VIOLET = "#9b7bff", TEAL = "#4fd1c5", INK = "#f1f1f4", MUTE = "#a9afbd";
const BG = "#14161c";

function Row({ k, v, sub }) {
  return <div style={{ display: "flex", gap: 22, alignItems: "baseline", font: `500 30px ${SANS}`, color: INK, lineHeight: 1.12 }}>
    <span style={{ width: 150, color: MUTE }}>{k}</span><span style={{ fontWeight: 700 }}>{v}</span>{sub && <span style={{ color: MUTE, fontSize: 24 }}>{sub}</span>}</div>;
}
function Bar({ label, value, goal }) {
  return <div style={{ marginBottom: 14 }}>
    <div style={{ display: "flex", justifyContent: "space-between", font: `700 24px ${SANS}`, color: INK }}><span>{label}</span><span style={{ fontFamily: MONO, fontSize: 21, color: MUTE }}>{value} / {goal}</span></div>
    <div style={{ height: 24, borderRadius: 14, background: "#0b0c10", border: "2px solid #2b2f3b", overflow: "hidden", marginTop: 4 }}>
      <div style={{ width: `${(value / goal) * 100}%`, height: "100%", background: `linear-gradient(90deg, ${VIOLET}, #d67bff)` }} /></div></div>;
}

export function Stream({ track, lipMode }) {
  const { fps } = useVideoConfig();
  const t = useCurrentFrame() / fps;
  const { cur, pct, an } = useState_(track, t);
  const A = track.analysis, p = an[cur.evalPly], dists = an.map(mateDist), top = p.lines || [];
  const spark = dists.map((d) => (d / Math.max(...dists)) * 78 + 8), labels = dists.map((d) => (d ? `M${d}` : "#"));
  const BS = 984;
  return (
    <AbsoluteFill style={{ background: BG, fontFamily: SANS }}>
      {/* board and thin eval bar */}
      <div style={{ position: "absolute", left: 0, top: 0, width: 22, height: BS, background: "#0b0c10" }}>
        <div style={{ position: "absolute", left: 0, right: 0, bottom: 0, height: `${pct}%`, background: "#ece8df" }} />
        <div style={{ position: "absolute", left: 0, right: 0, top: "50%", height: 2, background: VIOLET }} />
      </div>
      <div style={{ position: "absolute", left: 22, top: 0 }}>
        <Board size={BS} fen={cur.fen} last={cur.last} marks={cur.marks} arrows={cur.arrows} set="pieces-bold" light={BLUE_L} dark={BLUE_D} />
      </div>

      {/* tagline and stats */}
      <div style={{ position: "absolute", left: 1040, top: 14, width: 860 }}>
        <div style={{ font: `700 38px ${SANS}`, color: TEAL, letterSpacing: "-0.01em" }}>Daily puzzle | three long videos a week</div>
        <div style={{ font: `600 34px ${SANS}`, color: INK, marginTop: 4 }}>Educational Chess | Puzzles</div>
      </div>
      <div style={{ position: "absolute", left: 1040, top: 128, display: "grid", gap: 4 }}>
        <Row k="Puzzle" v={`Rating: ${A.rating}`} sub="| Mate in 2" />
        <Row k="Engine" v={p.over ? "Checkmate" : `Eval: ${scoreText(top[0].score, p.turn)}`} sub={`| Depth ${p.depth}`} />
        <Row k="Streak" v="Solved: 9 days" sub="| sample" />
        <Row k="Totals" v="Solved 412 | Missed 61" sub="| sample" />
      </div>

      {/* game widget column */}
      <div style={{ position: "absolute", left: 1040, top: 330, width: 340, height: 650, background: "#1d2028", border: "1px solid #2b2f3b", borderRadius: 10, padding: 18, boxSizing: "border-box", display: "flex", flexDirection: "column", gap: 14 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
          <span style={{ font: `700 56px ${MONO}`, color: INK }}>{p.over ? "0:00" : "05:00"}</span><span style={{ font: `600 22px ${MONO}`, color: MUTE }}>#{A.id}</span></div>
        <div style={{ background: "#2c4a37", color: "#cfe9d6", font: `600 17px ${SANS}`, textAlign: "center", padding: "5px 0", borderRadius: 4 }}>{cur.note || "White to move"}</div>
        <div style={{ font: `600 22px ${SANS}`, color: INK }}>Stockfish 19 lite <span style={{ color: MUTE, fontWeight: 500 }}>depth {p.depth}</span></div>
        {p.over ? <div style={{ font: `700 34px ${SANS}`, color: INK, margin: "14px 0" }}>Checkmate</div> : top.map((l, i) => (
          <div key={i} style={{ display: "flex", gap: 12, alignItems: "baseline", borderTop: `1px solid #2b2f3b`, paddingTop: 10 }}>
            <span style={{ font: `700 24px ${MONO}`, color: i === 0 ? TEAL : MUTE, minWidth: 64 }}>{scoreText(l.score, p.turn)}</span>
            <span style={{ font: `600 20px ${MONO}`, color: i === 0 ? INK : MUTE }}>{l.san.slice(0, 3).join(" ")}</span></div>))}
        <div style={{ marginTop: 4 }}><Sparkline vals={spark} labels={labels} cur={cur.evalPly} w={300} h={96} /></div>
        <div style={{ marginTop: "auto" }}><Moves an={an} cur={cur} size={18} wrap /></div>
        <div style={{ display: "flex", justifyContent: "space-between", font: `600 20px ${MONO}`, color: MUTE, borderTop: "1px solid #2b2f3b", paddingTop: 10 }}><span>Puzzle</span><span>{A.rating}</span></div>
      </div>

      {/* captions where chat sat */}
      <div style={{ position: "absolute", left: 1410, top: 330, width: 490, height: 230 }}>
        <div style={{ font: `600 18px ${SANS}`, letterSpacing: "0.1em", textTransform: "uppercase", color: MUTE, marginBottom: 10 }}>Coach</div>
        <Captions words={track.words} size={38} t={t} />
      </div>

      {/* wordmark and goals */}
      <div style={{ position: "absolute", left: 1400, top: 548, width: 190, textAlign: "center" }}>
        <img src={staticFile("chess-host-live2d/pieces-bold/wN.svg")} style={{ width: 96, height: 96 }} />
        <div style={{ font: `800 22px ${SANS}`, color: INK, letterSpacing: "0.04em", lineHeight: 1.1 }}>LONG<br />DIAGONAL</div>
        <div style={{ font: `500 14px ${SANS}`, color: MUTE, marginTop: 4 }}>working title</div>
      </div>
      <div style={{ position: "absolute", left: 1610, top: 566, width: 290 }}>
        <Bar label="Follower Goal" value={32} goal={50} /><Bar label="Subscribers" value={14} goal={50} />
        <div style={{ font: `500 14px ${SANS}`, color: MUTE, marginTop: -6 }}>sample numbers</div>
      </div>

      {/* facecam, neon frame */}
      <div style={{ position: "absolute", left: 1480, top: 736, width: 420, height: 252, borderRadius: 6, overflow: "hidden", border: `5px solid ${VIOLET}`, boxShadow: `0 0 0 3px ${TEAL}, 0 0 36px ${VIOLET}`, background: "linear-gradient(180deg, #232733, #2c3140)", boxSizing: "border-box" }}>
        <Host width={410} height={242} track={track} lipMode={lipMode} framing="face" dpr={2} />
        <div style={{ position: "absolute", left: 12, top: 12, font: `600 15px ${SANS}`, color: INK, border: "1px solid rgba(255,255,255,0.4)", borderRadius: 999, padding: "3px 12px", background: "rgba(0,0,0,0.35)" }}>AI voice</div>
      </div>

      {/* ticker */}
      <div style={{ position: "absolute", left: 0, right: 0, top: 996, height: 84, background: "linear-gradient(180deg, #0d0e12, #08090c)", borderTop: `2px solid ${VIOLET}`, display: "flex", alignItems: "center", justifyContent: "space-around" }}>
        {[["Today's puzzle", A.id], ["Theme", "Mate in 2"], ["Rated", String(A.rating)], ["Next puzzle", "Tomorrow"]].map(([k, v]) => (
          <div key={k} style={{ textAlign: "center" }}>
            <div style={{ font: `700 16px ${SANS}`, letterSpacing: "0.1em", textTransform: "uppercase", color: VIOLET }}>{k}</div>
            <div style={{ font: `700 30px ${SANS}`, color: INK }}>{v}</div></div>))}
      </div>
      <Audio src={staticFile("chess-host-live2d/narration.wav")} />
    </AbsoluteFill>
  );
}
