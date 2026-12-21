import React from "react";
import { AbsoluteFill, Audio, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { FONT_BODY, FONT_DISPLAY, FORMATS, clamp01, expoOut } from "../theme.js";
import { Captions } from "../Captions.jsx";
import { useFonts } from "../V2.jsx";
import { Counter, Field, Jar, Ledger, Timeline, fmtVal } from "./Motifs.jsx";

// Four colour treatments; the variation hash (date + event) picks one, so the same episode always renders the same way.
const HUES = { violet: 310, ember: 38, teal: 195, dusk: 262 };
const palette = (name) => { const h = HUES[name] ?? 310; return { bg: `oklch(17% 0.07 ${h})`, bg2: `oklch(22% 0.1 ${h})`, card: `oklch(24% 0.09 ${h})`, line: `oklch(40% 0.09 ${h})`, accent: `oklch(82% 0.13 ${h})`, text: "oklch(97% 0.01 310)", muted: `oklch(78% 0.05 ${h})`, warn: "oklch(78% 0.14 55)" }; };
const TRANS = 0.55;

// The opening: a typographic statement, then the number counts up under it. Everything here comes from the episode plan.
function Hook({ hook, t, end, P, layout, transition }) {
  const words = hook.statement.split(" "), left = layout === "left", out = clamp01((t - end) / TRANS);
  const numP = expoOut(clamp01((t - 0.55) / 1.1)), n = hook.number;
  const shown = n.fmt === "day" ? Math.round(n.value * numP) : fmtVal(n.value * numP, n.fmt);
  const exit = transition === "slide" ? { transform: `translateY(${-out * 420}px)`, opacity: 1 - out } : transition === "wipe" ? { clipPath: `inset(0 0 ${out * 100}% 0)` } : { opacity: 1 - out };
  return (
    <div style={{ position: "absolute", left: 72, right: 72, top: 360, textAlign: left ? "left" : "center", ...exit, display: out >= 1 || t < -0.05 ? "none" : "block" }}>
      <div style={{ fontFamily: FONT_DISPLAY, fontWeight: 650, fontSize: words.length > 5 ? 100 : 128, lineHeight: 1.04, color: P.text }}>
        {words.map((w, i) => { const p = expoOut(clamp01((t - 0.05 - i * 0.11) / 0.35)); return <span key={i} style={{ display: "inline-block", marginRight: "0.28em", opacity: p, transform: `translateY(${(1 - p) * 40}px)` }}>{w}</span>; })}
      </div>
      <div style={{ marginTop: 70, opacity: clamp01((t - 0.5) / 0.3) }}>
        <div style={{ fontFamily: FONT_DISPLAY, fontWeight: 600, fontSize: 300, lineHeight: 1, color: P.accent, fontVariantNumeric: "tabular-nums" }}>{shown}</div>
        <div style={{ fontFamily: FONT_BODY, fontWeight: 700, fontSize: 46, color: P.muted, letterSpacing: 1, marginTop: 6 }}>{n.label}</div>
      </div>
    </div>
  );
}

// The fixed opening, shown while the opener line is spoken: the day number large, the statement, and the real progress line.
function Opener({ plan, t, end, P, layout }) {
  const left = layout === "left", out = clamp01((t - (end - 0.3)) / 0.3), dayP = expoOut(clamp01((t - 0.1) / 0.7));
  const words = "of trying to make a million dollars, one dollar at a time.".split(" "), prog = plan.opener.progress;
  return (
    <div style={{ position: "absolute", left: 72, right: 72, top: 330, textAlign: left ? "left" : "center", opacity: 1 - out, display: out >= 1 ? "none" : "block" }}>
      <div style={{ fontFamily: FONT_BODY, fontWeight: 700, fontSize: 56, letterSpacing: 8, color: P.accent, opacity: dayP }}>DAY</div>
      <div style={{ fontFamily: FONT_DISPLAY, fontWeight: 650, fontSize: 380, lineHeight: 0.95, color: P.text, fontVariantNumeric: "tabular-nums", transform: `translateY(${(1 - dayP) * 50}px)`, opacity: dayP }}>{plan.day}</div>
      <div style={{ fontFamily: FONT_DISPLAY, fontWeight: 600, fontSize: 84, lineHeight: 1.08, color: P.text, marginTop: 40 }}>
        {words.map((w, i) => { const p = expoOut(clamp01((t - 0.5 - i * 0.2) / 0.4)); return <span key={i} style={{ display: "inline-block", marginRight: "0.27em", opacity: p, transform: `translateY(${(1 - p) * 30}px)` }}>{w}</span>; })}
      </div>
      {prog && <div style={{ marginTop: 56, fontFamily: FONT_BODY, fontWeight: 600, fontSize: 44, color: P.muted, fontVariantNumeric: "tabular-nums", opacity: clamp01((t - 2.6) / 0.5) }}>{prog}</div>}
    </div>
  );
}

function Strip({ stats, at, t, P }) {
  const items = [["Visitors", String(stats.visitors)], ["Gifts", String(stats.contributors)], ["Kept after fees", fmtVal(stats.netCents, "money")]], p = expoOut(clamp01((t - at) / 0.6));
  return (
    <div style={{ position: "absolute", left: 72, right: 72, top: 1180, display: "flex", gap: 20, opacity: p, transform: `translateY(${(1 - p) * 30}px)` }}>
      {items.map(([k, v]) => <div key={k} style={{ flex: 1, background: P.card, border: `2px solid ${P.line}`, borderRadius: 26, padding: "18px 20px 22px" }}><div style={{ fontFamily: FONT_BODY, fontSize: 26, color: P.muted, fontWeight: 600 }}>{k}</div><div style={{ fontFamily: FONT_DISPLAY, fontSize: 64, color: P.text, fontWeight: 600, fontVariantNumeric: "tabular-nums" }}>{v}</div></div>)}
    </div>
  );
}

export function OneDollar({ track }) {
  useFonts();
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();
  const t = frame / fps, total = durationInFrames / fps;
  const { plan, starts, words, url } = track;
  const P = palette(plan.variation.palette), v = plan.variation;
  const S = (k) => (starts[k] === undefined ? 1e9 : starts[k]);
  const T1 = Math.max(1.5, S("hook") - 0.05), HOOK_END = Math.min(S("obs"), S("cum")) - 0.05, urlP = expoOut(clamp01((t - S("url") + 0.1) / 0.5)), tm = t - HOOK_END, mp = expoOut(clamp01(tm / TRANS));
  const prog = t / total;
  const cam = { "zoom-in": `scale(${1 + 0.05 * prog})`, "zoom-out": `scale(${1.05 - 0.05 * prog})`, "drift-left": `translateX(${-28 * prog}px) scale(1.03)`, "drift-right": `translateX(${28 * prog}px) scale(1.03)` }[v.camera];
  const enter = v.transition === "slide" ? { transform: `translateY(${(1 - mp) * 260}px)`, opacity: mp } : v.transition === "wipe" ? { clipPath: `inset(0 ${(1 - mp) * 100}% 0 0)` } : { opacity: mp };
  const M = plan.motif.motif, D = plan.motifData, left = v.layout === "left";
  const body = { A: <Jar data={D} t={tm} P={P} />, B: <Ledger data={D} t={tm} P={P} />, C: <Timeline data={D} t={tm} P={P} />, D: <Counter data={D} t={tm} starts={{ cum: S("cum") - HOOK_END }} P={P} />, E: <Field data={D} t={tm} P={P} /> }[M];
  return (
    <AbsoluteFill style={{ background: `linear-gradient(180deg, ${P.bg} 0%, ${P.bg2} 100%)` }}>
      <AbsoluteFill style={{ transform: cam, transformOrigin: "50% 45%" }}>
        <Opener plan={plan} t={t} end={T1} P={P} layout={v.layout} transition={v.transition} />
        <Hook hook={plan.hook} t={t - T1 - 0.2} end={HOOK_END - T1 - 0.2} P={P} layout={v.layout} transition={v.transition} />
        <div style={{ position: "absolute", top: 190, left: 72, right: 72, textAlign: left ? "left" : "center", opacity: expoOut(clamp01((t - T1) / 0.4)) }}>
          <div style={{ fontFamily: FONT_BODY, fontSize: 38, color: P.accent, fontWeight: 700, letterSpacing: 1, fontVariantNumeric: "tabular-nums" }}>{plan.arc.line}</div>
          <div style={{ fontFamily: FONT_DISPLAY, fontSize: 60, color: P.text, fontWeight: 600, lineHeight: 1.1, marginTop: 4 }}>{plan.arc.name || "The One Dollar Experiment"}</div>
          <div style={{ height: 10, borderRadius: 5, background: P.line, marginTop: 18, overflow: "hidden" }}><div style={{ height: "100%", width: `${Math.max(1.5, (100 * plan.arc.gifts) / plan.arc.target)}%`, background: P.accent }} /></div>
        </div>
        {tm > -0.05 && (
          <>
            <div style={{ position: "absolute", left: 72, right: 72, top: 400, height: M === "D" ? 880 : 770, display: "flex", justifyContent: "center", alignItems: M === "A" ? "flex-start" : "center", ...enter, opacity: (enter.opacity ?? 1) * (1 - urlP) }}>{body}</div>
            {M !== "D" && <div style={{ opacity: 1 - urlP }}><Strip stats={plan.today} at={S("cum") - 0.1} t={t} P={P} /></div>}
          </>
        )}
        <div style={{ position: "absolute", left: 72, right: 72, top: 640, height: 520, borderRadius: 36, background: P.card, border: `2px solid ${P.accent}`, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", gap: 16, opacity: urlP, transform: `scale(${0.96 + 0.04 * urlP})`, pointerEvents: "none" }}>
          <div style={{ fontFamily: FONT_BODY, fontSize: 34, color: P.muted, fontWeight: 600 }}>{plan.share}</div>
          <div style={{ fontFamily: FONT_DISPLAY, fontSize: 62, color: P.text, fontWeight: 600, textAlign: "center", lineHeight: 1.1 }}>{url}</div>
          <div style={{ fontFamily: FONT_BODY, fontSize: 30, color: P.muted, fontWeight: 600, textAlign: "center" }}>{plan.disclosure}</div>
        </div>
      </AbsoluteFill>
      <Captions words={words} t={t} fmt={FORMATS["9x16"]} />
      <Audio src={staticFile("onedollar/narration.wav")} />
    </AbsoluteFill>
  );
}
