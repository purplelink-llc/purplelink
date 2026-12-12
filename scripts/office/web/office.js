"use strict";
// Office page: a cozy office floor where each worker is a chibi dog. Where it stands and what it does comes from the
// worker's real state and events; nothing moves for show. Ben (Shiba Inu, CEO) sits in the corner office.
(() => {
  const TOKEN = document.querySelector('meta[name="office-token"]').content;
  const NS = "http://www.w3.org/2000/svg";
  const REDUCED = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const svg = document.getElementById("floor");
  const $ = (id) => document.getElementById(id);

  // ---------- cast ----------
  const BREEDS = {
    shiba: { label: "Shiba Inu", fur: "oklch(69% 0.15 52)", dark: "oklch(56% 0.14 45)", cream: "oklch(96% 0.025 85)",
      ears: "pointy", tail: "curl", mark: "urajiro" },
    golden: { label: "Golden Retriever", fur: "oklch(81% 0.11 80)", dark: "oklch(71% 0.12 68)", cream: "oklch(93% 0.05 88)",
      ears: "floppy", tail: "feather", mark: "muzzle" },
    shepherd: { label: "German Shepherd", fur: "oklch(67% 0.11 62)", dark: "oklch(27% 0.02 50)", cream: "oklch(84% 0.06 75)",
      ears: "tall", tail: "bushy", mark: "saddle" },
    corgi: { label: "Pembroke Welsh Corgi", fur: "oklch(73% 0.15 58)", dark: "oklch(61% 0.14 50)", cream: "oklch(98% 0.01 90)",
      ears: "big", tail: "stub", mark: "blaze" },
    collie: { label: "Border Collie", fur: "oklch(28% 0.02 280)", dark: "oklch(21% 0.02 280)", cream: "oklch(97% 0.01 90)",
      ears: "tipped", tail: "long", mark: "blaze", light: true },
  };
  const OUTFITS = {
    quarterzip: { label: "heather quarter-zip and round glasses", main: "oklch(64% 0.03 250)", dark: "oklch(50% 0.03 250)",
      pants: "oklch(40% 0.04 250)", glasses: true },
    turtleneck: { label: "charcoal turtleneck with an ID badge", main: "oklch(36% 0.02 270)", dark: "oklch(29% 0.02 270)",
      pants: "oklch(30% 0.02 270)", accent: "oklch(62% 0.18 25)" },
    cableknit: { label: "cream cable-knit sweater", main: "oklch(91% 0.035 85)", dark: "oklch(81% 0.05 80)",
      pants: "oklch(64% 0.06 70)" },
    argyle: { label: "argyle sweater vest over a white shirt", main: "oklch(56% 0.09 190)", dark: "oklch(40% 0.07 230)",
      shirt: "oklch(97% 0.005 250)", pants: "oklch(64% 0.06 70)" },
    blazer: { label: "navy blazer over a cream turtleneck", main: "oklch(36% 0.07 260)", dark: "oklch(28% 0.06 260)",
      shirt: "oklch(92% 0.03 85)", pants: "oklch(32% 0.05 260)", pocket: "oklch(66% 0.2 310)" },
  };
  const BEN = { id: "ben", name: "Ben", title: "CEO", breed: "shiba", outfit: "blazer",
    persona: "Confident, independent, decides fast. Signs off on anything that leaves the building." };

  const INK = "oklch(22% 0.03 30)";
  const PINK = "oklch(80% 0.08 15)";

  // ---------- layout (viewBox 1200 x 700) ----------
  const DESKS = [{ x: 200, y: 372 }, { x: 485, y: 372 }, { x: 200, y: 598 }, { x: 485, y: 598 }];
  const BEDS = [{ x: 770, y: 598 }, { x: 885, y: 632 }, { x: 1000, y: 598 }, { x: 1115, y: 632 }];
  const CEO = { x: 1040, y: 330 };
  const POSE_ICON = { reading: "Reading", typing: "Typing", running: "Running", browsing: "On the web",
    delegating: "Briefing", shift: "On shift" };

  let state = null;
  let openRole = null;
  let openCeo = false;
  const people = {};
  const events = {};
  const sayings = {};
  const L = {};   // layers: back, people, front

  // ---------- helpers ----------
  function el(name, attrs, parent) {
    const n = document.createElementNS(NS, name);
    for (const k in attrs || {}) if (attrs[k] !== undefined && attrs[k] !== null) n.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(n);
    return n;
  }
  function h(tag, props, ...kids) {
    const n = document.createElement(tag);
    for (const k in props || {}) {
      if (k === "on") for (const ev in props.on) n.addEventListener(ev, props.on[ev]);
      else if (k === "class") n.className = props[k];
      else if (props[k] !== undefined && props[k] !== null && props[k] !== false) n.setAttribute(k, props[k]);
    }
    for (const kid of kids.flat()) if (kid !== null && kid !== undefined && kid !== false)
      n.appendChild(typeof kid === "string" ? document.createTextNode(kid) : kid);
    return n;
  }
  // Mirror a path left-right (every "x y" pair gets -x). Paths here use only absolute pairs.
  const mirror = (d) => d.replace(/(-?\d+(?:\.\d+)?)(\s+)(-?\d+(?:\.\d+)?)/g, (m, x, sp, y) => `${-parseFloat(x)}${sp}${y}`);
  function ago(t) {
    if (!t) return "";
    const s = Math.max(0, Date.now() / 1000 - t);
    if (s < 60) return "just now";
    if (s < 3600) return `${Math.round(s / 60)} min ago`;
    if (s < 86400) return `${Math.round(s / 3600)} h ago`;
    return `${Math.round(s / 86400)} d ago`;
  }
  function clip(s, n) { s = String(s || "").replace(/\s+/g, " ").trim(); return s.length > n ? s.slice(0, n - 1) + "…" : s; }
  async function api(method, path, body) {
    const r = await fetch(path, { method, headers: { "X-Office-Token": TOKEN, "Content-Type": "application/json" },
      body: body ? JSON.stringify(body) : undefined });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || r.statusText);
    return d;
  }

  // ---------- the dog ----------
  // Origin is between the feet; the dog is about 135 units tall. Returns the parts that poses animate.
  function drawDog(parent, breedId, outfitId, seed) {
    const b = BREEDS[breedId] || BREEDS.shiba;
    const o = OUTFITS[outfitId] || OUTFITS.cableknit;
    const line = b.light ? "oklch(90% 0.01 90)" : INK;
    const g = el("g", {}, parent);

    const tail = el("g", { class: "tail" }, g);
    if (b.tail === "curl") {
      el("circle", { cx: 22, cy: -44, r: 11, fill: b.fur }, tail);
      el("circle", { cx: 22, cy: -44, r: 5.5, fill: b.cream }, tail);
    } else if (b.tail === "feather") {
      el("path", { d: "M14 -26 Q38 -30 44 -58 Q34 -46 16 -38 Z", fill: b.fur }, tail);
      el("path", { d: "M30 -36 Q40 -42 44 -58 Q38 -46 28 -40 Z", fill: b.cream }, tail);
    } else if (b.tail === "bushy") {
      el("path", { d: "M14 -20 Q36 -18 42 -42 Q32 -32 15 -32 Z", fill: b.fur }, tail);
      el("path", { d: "M22 -31 Q34 -32 42 -42 Q36 -30 24 -27 Z", fill: b.dark }, tail);
    } else if (b.tail === "stub") {
      el("circle", { cx: 19, cy: -22, r: 7.5, fill: b.fur }, tail);
      el("circle", { cx: 21, cy: -23, r: 3.5, fill: b.cream }, tail);
    } else {
      el("path", { d: "M14 -22 Q40 -20 44 -48 Q34 -34 15 -34 Z", fill: b.fur }, tail);
      el("circle", { cx: 43, cy: -47, r: 4.5, fill: b.cream }, tail);
    }

    const legL = el("g", {}, g);
    el("rect", { x: -13, y: -16, width: 11, height: 15, rx: 5, fill: o.pants }, legL);
    el("ellipse", { cx: -7.5, cy: -1, rx: 7.5, ry: 4.5, fill: b.cream }, legL);
    const legR = el("g", {}, g);
    el("rect", { x: 2, y: -16, width: 11, height: 15, rx: 5, fill: o.pants }, legR);
    el("ellipse", { cx: 7.5, cy: -1, rx: 7.5, ry: 4.5, fill: b.cream }, legR);

    const body = el("g", {}, g);
    const sleeve = drawOutfit(body, o);
    const armL = el("g", {}, body);
    el("rect", { x: -28, y: -49, width: 11, height: 27, rx: 5.5, fill: sleeve }, armL);
    el("circle", { cx: -22.5, cy: -22, r: 6, fill: b.cream }, armL);
    const armR = el("g", {}, body);
    el("rect", { x: 17, y: -49, width: 11, height: 27, rx: 5.5, fill: sleeve }, armR);
    el("circle", { cx: 22.5, cy: -22, r: 6, fill: b.cream }, armR);
    const armUp = el("g", { display: "none" }, body);
    const armUpInner = el("g", {}, armUp);
    el("rect", { x: 17, y: -86, width: 11, height: 36, rx: 5.5, fill: sleeve }, armUpInner);
    el("circle", { cx: 22.5, cy: -88, r: 6.5, fill: b.cream }, armUpInner);

    const head = el("g", {}, body);
    drawEars(head, b, false);
    el("ellipse", { cx: 0, cy: -80, rx: 31, ry: 27.5, fill: b.fur }, head);
    drawMarkings(head, b);
    drawEars(head, b, true);
    el("path", { d: "M-6 -105 Q-2 -115 2 -106 Q6 -113 9 -103 Z", fill: b.mark === "saddle" ? b.dark : b.fur }, head);
    for (const x of [-20, 20]) el("ellipse", { cx: x, cy: -69, rx: 5.5, ry: 3.2, fill: "oklch(76% 0.13 15 / 0.55)" }, head);
    const eyesOpen = el("g", { class: `eyes blink-${seed % 4}` }, head);
    for (const x of [-12, 12]) {
      el("ellipse", { cx: x, cy: -80, rx: 5.4, ry: 6.6, fill: "oklch(17% 0.02 30)" }, eyesOpen);
      el("ellipse", { cx: x, cy: -77.5, rx: 3.6, ry: 3.2, fill: "oklch(38% 0.07 50)" }, eyesOpen);
      el("circle", { cx: x + 1.8, cy: -83, r: 2.2, fill: "white" }, eyesOpen);
      el("circle", { cx: x - 1.8, cy: -77.5, r: 1, fill: "white" }, eyesOpen);
    }
    const eyesShut = el("g", { display: "none" }, head);
    for (const x of [-12, 12]) el("path", { d: `M${x - 5.5} -79 Q${x} -85 ${x + 5.5} -79`, stroke: line, "stroke-width": 2.6,
      fill: "none", "stroke-linecap": "round" }, eyesShut);
    el("ellipse", { cx: 0, cy: -71.5, rx: 4.8, ry: 3.4, fill: "oklch(20% 0.02 20)" }, head);
    el("ellipse", { cx: -1.4, cy: -72.6, rx: 1.4, ry: 0.9, fill: "oklch(70% 0.02 20)" }, head);
    const mouth = el("path", { d: "M-5.5 -66.5 Q-2.75 -63 0 -66 Q2.75 -63 5.5 -66.5", stroke: INK, "stroke-width": 1.7,
      fill: "none", "stroke-linecap": "round" }, head);
    const mouthOpen = el("g", { display: "none" }, head);
    el("path", { d: "M-5 -66.5 Q0 -57 5 -66.5 Z", fill: "oklch(42% 0.13 20)" }, mouthOpen);
    el("ellipse", { cx: 0, cy: -61.8, rx: 2.4, ry: 1.6, fill: PINK }, mouthOpen);
    if (o.glasses) {
      for (const x of [-12, 12]) el("circle", { cx: x, cy: -80, r: 9, fill: "oklch(95% 0.02 220 / 0.16)",
        stroke: "oklch(86% 0.02 90)", "stroke-width": 1.9 }, head);
      el("path", { d: "M-3 -81 Q0 -83 3 -81", stroke: "oklch(86% 0.02 90)", "stroke-width": 1.9, fill: "none" }, head);
    }
    return { dog: g, body, tail, legL, legR, armL, armR, armUp, armUpInner, eyesOpen, eyesShut, mouth, mouthOpen };
  }

  function drawEars(head, b, front) {
    if ((b.ears === "floppy") !== front) return;
    if (b.ears === "floppy") {
      for (const s of [-1, 1]) el("ellipse", { cx: 28 * s, cy: -74, rx: 10, ry: 19, fill: b.dark,
        transform: `rotate(${-16 * s} ${28 * s} -74)` }, head);
      return;
    }
    const shapes = {
      pointy: ["M-28 -92 L-24 -122 L-6 -103 Z", "M-24 -97 L-22 -114 L-12 -104 Z", b.fur],
      tall: ["M-28 -92 L-27 -132 L-6 -103 Z", "M-24 -98 L-24 -122 L-12 -104 Z", b.dark],
      big: ["M-31 -90 L-32 -134 L-4 -103 Z", "M-26 -96 L-27 -124 L-11 -104 Z", b.fur],
      tipped: ["M-28 -92 L-23 -119 L-7 -103 Z", "M-25 -97 L-22 -112 L-12 -104 Z", b.fur],
    };
    const [outer, inner, col] = shapes[b.ears];
    for (const d of [outer, mirror(outer)]) el("path", { d, fill: col, stroke: col, "stroke-width": 4, "stroke-linejoin": "round" }, head);
    for (const d of [inner, mirror(inner)]) el("path", { d, fill: PINK }, head);
    if (b.ears === "tipped") {
      const tip = "M-23 -119 L-14 -113 L-19 -108 Z";
      for (const d of [tip, mirror(tip)]) el("path", { d, fill: b.dark, stroke: b.dark, "stroke-width": 2, "stroke-linejoin": "round" }, head);
    }
  }

  function drawMarkings(head, b) {
    if (b.mark === "urajiro") {
      el("ellipse", { cx: 0, cy: -66, rx: 24, ry: 14.5, fill: b.cream }, head);
      for (const x of [-11, 11]) el("ellipse", { cx: x, cy: -92, rx: 4.2, ry: 2.6, fill: b.cream }, head);
    } else if (b.mark === "muzzle") {
      el("ellipse", { cx: 0, cy: -67, rx: 15, ry: 11, fill: b.cream }, head);
    } else if (b.mark === "saddle") {
      el("path", { d: "M-27 -94 Q0 -118 27 -94 Q14 -100 0 -100 Q-14 -100 -27 -94 Z", fill: b.dark }, head);
      el("path", { d: "M-5 -100 L5 -100 L7 -76 L-7 -76 Z", fill: b.dark }, head);
      el("ellipse", { cx: 0, cy: -67, rx: 14, ry: 10, fill: b.cream }, head);
      for (const x of [-11, 11]) el("ellipse", { cx: x, cy: -91, rx: 4, ry: 2.4, fill: b.cream }, head);
    } else if (b.mark === "blaze") {
      el("path", { d: "M-4 -107 Q0 -109 4 -107 L8 -76 L-8 -76 Z", fill: b.cream }, head);
      el("ellipse", { cx: 0, cy: -67, rx: 16, ry: 11.5, fill: b.cream }, head);
    }
  }

  function drawOutfit(g, o) {
    el("rect", { x: -20, y: -53, width: 40, height: 43, rx: 15, fill: o.shirt || o.main }, g);
    if (o === OUTFITS.quarterzip) {
      el("rect", { x: -11, y: -56, width: 22, height: 8, rx: 3.5, fill: o.dark }, g);
      el("line", { x1: 0, y1: -55, x2: 0, y2: -37, stroke: "oklch(86% 0.01 250)", "stroke-width": 1.6 }, g);
      el("rect", { x: -1.8, y: -39, width: 3.6, height: 5, rx: 1, fill: "oklch(86% 0.01 250)" }, g);
      el("rect", { x: -20, y: -16, width: 40, height: 6, rx: 3, fill: o.dark }, g);
      return o.main;
    }
    if (o === OUTFITS.turtleneck) {
      el("rect", { x: -12, y: -58, width: 24, height: 11, rx: 5, fill: o.dark }, g);
      el("path", { d: "M-9 -50 L-1 -31 M9 -50 L1 -31", stroke: o.accent, "stroke-width": 2, fill: "none" }, g);
      el("rect", { x: -6.5, y: -33, width: 13, height: 15, rx: 2, fill: "oklch(96% 0.01 250)" }, g);
      el("rect", { x: -4.5, y: -30, width: 9, height: 3, rx: 1, fill: o.accent }, g);
      el("rect", { x: -4.5, y: -25, width: 6, height: 1.6, rx: 0.8, fill: "oklch(70% 0.01 250)" }, g);
      return o.main;
    }
    if (o === OUTFITS.cableknit) {
      const collar = "M-10 -53 L-1 -46 L-3 -55 Z";
      for (const d of [collar, mirror(collar)]) el("path", { d, fill: "white" }, g);
      for (const x of [-9, 9]) el("path", { d: `M${x} -46 q3 4 0 8 q-3 4 0 8 q3 4 0 8`, stroke: o.dark, "stroke-width": 2.2,
        fill: "none", "stroke-linecap": "round" }, g);
      el("rect", { x: -20, y: -16, width: 40, height: 6, rx: 3, fill: o.dark }, g);
      return o.main;
    }
    if (o === OUTFITS.argyle) {
      el("path", { d: "M-20 -44 Q-20 -52 -13 -52 L0 -33 L13 -52 Q20 -52 20 -44 L20 -16 Q20 -10 14 -10 L-14 -10 Q-20 -10 -20 -16 Z", fill: o.main }, g);
      for (const [x, y] of [[-10, -28], [10, -28], [0, -18], [-10, -16], [10, -16]])
        el("path", { d: `M${x} ${y - 5} L${x + 4} ${y} L${x} ${y + 5} L${x - 4} ${y} Z`, fill: o.dark }, g);
      const collar = "M-10 -53 L-1 -45 L-4 -56 Z";
      for (const d of [collar, mirror(collar)]) el("path", { d, fill: "white", stroke: "oklch(85% 0.01 250)", "stroke-width": 0.8 }, g);
      return o.shirt;
    }
    // blazer
    el("rect", { x: -10, y: -58, width: 20, height: 10, rx: 4.5, fill: o.shirt }, g);
    const panel = "M-20 -44 Q-20 -52 -12 -52 L-4 -52 L-2 -30 L-3 -10 L-14 -10 Q-20 -10 -20 -16 Z";
    for (const d of [panel, mirror(panel)]) el("path", { d, fill: o.main }, g);
    const lapel = "M-12 -52 L-4 -52 L-7 -37 Z";
    for (const d of [lapel, mirror(lapel)]) el("path", { d, fill: o.dark }, g);
    el("rect", { x: 8, y: -45, width: 6, height: 3.5, rx: 1, fill: o.pocket }, g);
    el("circle", { cx: -3, cy: -24, r: 1.5, fill: "oklch(80% 0.1 85)" }, g);
    return o.main;
  }

  // ---------- scene ----------
  function drawRoom() {
    const defs = el("defs", {}, svg);
    const planks = el("pattern", { id: "planks", width: 160, height: 32, patternUnits: "userSpaceOnUse" }, defs);
    el("rect", { width: 160, height: 32, fill: "oklch(47% 0.07 55)" }, planks);
    el("rect", { width: 160, height: 16, fill: "oklch(50% 0.075 58)" }, planks);
    el("path", { d: "M0 16H160M0 32H160M60 0V16M140 16V32", stroke: "oklch(40% 0.06 50)", "stroke-width": 1.5 }, planks);
    const paper = el("pattern", { id: "paper", width: 28, height: 28, patternUnits: "userSpaceOnUse" }, defs);
    el("rect", { width: 28, height: 28, fill: "oklch(83% 0.04 75)" }, paper);
    el("rect", { width: 14, height: 28, fill: "oklch(80% 0.045 75)" }, paper);

    L.back = el("g", {}, svg);
    L.people = el("g", {}, svg);
    L.front = el("g", {}, svg);
    const B = L.back, F = L.front;

    // wall and floor
    el("rect", { x: 0, y: 0, width: 1200, height: 182, fill: "url(#paper)" }, B);
    el("rect", { x: 0, y: 150, width: 1200, height: 32, fill: "oklch(58% 0.07 55)" }, B);
    el("rect", { x: 0, y: 150, width: 1200, height: 4, fill: "oklch(66% 0.07 60)" }, B);
    el("rect", { x: 0, y: 182, width: 1200, height: 518, fill: "url(#planks)" }, B);
    el("rect", { x: 0, y: 182, width: 1200, height: 10, fill: "oklch(0% 0 0 / 0.12)" }, B);

    // windows show the real time of day
    drawRoom.skies = [];
    for (const x of [36, 226]) {
      el("rect", { x: x - 6, y: 24, width: 172, height: 106, rx: 8, fill: "oklch(52% 0.07 50)" }, B);
      const sky = el("rect", { x, y: 30, width: 160, height: 94, rx: 4 }, B);
      const stars = el("g", {}, B);
      for (let i = 0; i < 7; i++) el("circle", { cx: x + 12 + (i * 37) % 150, cy: 40 + (i * 23) % 70, r: 1.4, fill: "white" }, stars);
      const sun = el("circle", { cx: x + 120, cy: 60, r: 13 }, B);
      el("rect", { x: x + 77, y: 30, width: 6, height: 94, fill: "oklch(52% 0.07 50)" }, B);
      el("rect", { x, y: 74, width: 160, height: 5, fill: "oklch(52% 0.07 50)" }, B);
      el("rect", { x: x - 10, y: 126, width: 180, height: 9, rx: 3, fill: "oklch(60% 0.07 55)" }, B);
      drawRoom.skies.push({ sky, stars, sun });
    }
    // bookshelf
    el("rect", { x: 418, y: 30, width: 110, height: 150, rx: 6, fill: "oklch(45% 0.07 50)" }, B);
    const books = ["oklch(60% 0.14 25)", "oklch(60% 0.1 150)", "oklch(62% 0.12 260)", "oklch(78% 0.12 85)", "oklch(55% 0.15 310)"];
    for (let s = 0; s < 3; s++) {
      el("rect", { x: 426, y: 78 + s * 46, width: 94, height: 5, fill: "oklch(38% 0.06 50)" }, B);
      for (let i = 0; i < 7; i++) el("rect", { x: 430 + i * 12.5, y: 46 + s * 46 + (i % 3) * 2, width: 10, height: 32 - (i % 3) * 2,
        rx: 1.5, fill: books[(i + s * 2) % books.length] }, B);
    }
    // clock
    const c = el("g", { transform: "translate(580 78)" }, B);
    el("circle", { r: 32, fill: "oklch(52% 0.07 50)" }, c);
    el("circle", { r: 26, fill: "oklch(97% 0.01 85)" }, c);
    for (let i = 0; i < 12; i++) el("circle", { cx: 21 * Math.sin(i * Math.PI / 6), cy: -21 * Math.cos(i * Math.PI / 6), r: 1.4, fill: INK }, c);
    drawRoom.hourHand = el("line", { x1: 0, y1: 0, x2: 0, y2: -12, stroke: INK, "stroke-width": 3.2, "stroke-linecap": "round" }, c);
    drawRoom.minHand = el("line", { x1: 0, y1: 0, x2: 0, y2: -19, stroke: INK, "stroke-width": 2.2, "stroke-linecap": "round" }, c);
    el("circle", { r: 2.4, fill: "oklch(60% 0.18 25)" }, c);
    // approval board
    el("rect", { x: 640, y: 22, width: 214, height: 132, rx: 8, fill: "oklch(52% 0.07 50)" }, B);
    el("rect", { x: 648, y: 30, width: 198, height: 116, rx: 4, fill: "oklch(66% 0.08 65)" }, B);
    el("text", { x: 747, y: 47, "text-anchor": "middle", class: "board-title" }, B).textContent = "Waiting for Ben";
    drawRoom.notes = el("g", {}, B);

    // break room
    el("ellipse", { cx: 945, cy: 622, rx: 238, ry: 74, fill: "oklch(62% 0.08 145)" }, B);
    el("ellipse", { cx: 945, cy: 622, rx: 218, ry: 62, fill: "none", stroke: "oklch(72% 0.07 145)", "stroke-width": 4,
      "stroke-dasharray": "2 10", "stroke-linecap": "round" }, B);
    el("rect", { x: 1062, y: 432, width: 120, height: 52, rx: 6, fill: "oklch(55% 0.07 55)" }, B);
    el("rect", { x: 1062, y: 428, width: 120, height: 8, rx: 3, fill: "oklch(64% 0.07 58)" }, B);
    el("rect", { x: 1074, y: 396, width: 30, height: 34, rx: 5, fill: "oklch(32% 0.02 30)" }, B);
    el("rect", { x: 1081, y: 404, width: 16, height: 8, rx: 2, fill: "oklch(70% 0.14 150)" }, B);
    el("rect", { x: 1122, y: 402, width: 28, height: 28, rx: 7, fill: "oklch(90% 0.03 220 / 0.85)" }, B);
    el("rect", { x: 1120, y: 396, width: 32, height: 8, rx: 3, fill: "oklch(60% 0.14 25)" }, B);
    for (const [x, y] of [[1130, 414], [1140, 419], [1133, 423]])
      el("path", { d: `M${x - 4} ${y} h8 a2 2 0 0 1 0 3 h-8 a2 2 0 0 1 0 -3z`, fill: "oklch(72% 0.1 70)" }, B);
    el("text", { x: 1122, y: 506, "text-anchor": "middle", class: "area-title" }, B).textContent = "Break room";
    el("ellipse", { cx: 712, cy: 530, rx: 20, ry: 8, fill: "oklch(60% 0.14 25)" }, B);
    el("ellipse", { cx: 712, cy: 527, rx: 14, ry: 4.5, fill: "oklch(75% 0.08 220)" }, B);
    el("circle", { cx: 842, cy: 678, r: 9, fill: "oklch(85% 0.16 125)" }, B);
    el("path", { d: "M834 674 Q842 682 850 674", stroke: "white", "stroke-width": 1.6, fill: "none" }, B);
    BEDS.forEach((bd) => {
      el("ellipse", { cx: bd.x, cy: bd.y + 2, rx: 46, ry: 18, fill: "oklch(0% 0 0 / 0.18)" }, B);
      el("ellipse", { cx: bd.x, cy: bd.y - 4, rx: 44, ry: 17, fill: "oklch(55% 0.13 310)" }, B);
      el("ellipse", { cx: bd.x, cy: bd.y - 6, rx: 34, ry: 11, fill: "oklch(86% 0.04 310)" }, B);
      el("path", { d: `M${bd.x - 44} ${bd.y - 4} A44 17 0 0 0 ${bd.x + 44} ${bd.y - 4} L${bd.x + 40} ${bd.y + 4} A40 12 0 0 1 ${bd.x - 40} ${bd.y + 4} Z`,
        fill: "oklch(50% 0.13 310)" }, F);
    });
    // plant
    el("rect", { x: 26, y: 640, width: 40, height: 42, rx: 6, fill: "oklch(56% 0.12 40)" }, F);
    for (const [dx, dy, r] of [[46, 618, 24], [28, 606, 16], [64, 602, 16], [46, 596, 14]]) el("circle", { cx: dx, cy: dy, r, fill: "oklch(60% 0.13 145)" }, F);

    // desks: chair behind the dog, desk in front of it
    drawRoom.desks = DESKS.map((d) => {
      el("rect", { x: d.x - 56, y: d.y - 92, width: 52, height: 58, rx: 14, fill: "oklch(36% 0.03 280)" }, B);
      el("rect", { x: d.x - 50, y: d.y - 86, width: 40, height: 44, rx: 10, fill: "oklch(42% 0.03 280)" }, B);
      el("ellipse", { cx: d.x, cy: d.y + 46, rx: 125, ry: 10, fill: "oklch(0% 0 0 / 0.16)" }, F);
      el("rect", { x: d.x - 118, y: d.y - 24, width: 236, height: 70, rx: 8, fill: "oklch(64% 0.08 60)" }, F);
      el("rect", { x: d.x - 118, y: d.y - 24, width: 236, height: 12, rx: 6, fill: "oklch(72% 0.07 65)" }, F);
      el("rect", { x: d.x - 66, y: d.y - 20, width: 50, height: 7, rx: 2, fill: "oklch(88% 0.01 250)" }, F);
      el("rect", { x: d.x - 104, y: d.y - 34, width: 14, height: 16, rx: 3, fill: "oklch(95% 0.01 85)" }, F);
      el("path", { d: `M${d.x - 90} ${d.y - 30} q6 1 0 8`, stroke: "oklch(95% 0.01 85)", "stroke-width": 2.4, fill: "none" }, F);
      const mon = el("g", { transform: `translate(${d.x + 14} ${d.y - 78})` }, F);
      el("rect", { x: 30, y: 46, width: 10, height: 12, fill: "oklch(30% 0.02 280)" }, mon);
      el("rect", { x: 18, y: 56, width: 34, height: 5, rx: 2, fill: "oklch(30% 0.02 280)" }, mon);
      el("rect", { x: 0, y: 0, width: 70, height: 48, rx: 6, fill: "oklch(26% 0.02 280)" }, mon);
      const screen = el("svg", { x: 5, y: 5, width: 60, height: 38, viewBox: "0 0 60 38" }, mon);
      const bg = el("rect", { width: 60, height: 38, rx: 2, fill: "oklch(22% 0.02 280)" }, screen);
      const lines = el("g", {}, screen);
      el("rect", { x: d.x - 104, y: d.y + 6, width: 208, height: 26, rx: 7, fill: "oklch(95% 0.02 85)" }, F);
      const name = el("text", { x: d.x, y: d.y + 24, "text-anchor": "middle", class: "nameplate" }, F);
      const doing = el("text", { x: d.x, y: d.y + 68, "text-anchor": "middle", class: "doing" }, F);
      return { bg, lines, name, doing };
    });

    // corner office
    el("rect", { x: 878, y: 182, width: 322, height: 222, fill: "oklch(55% 0.06 50)" }, B);
    el("rect", { x: 878, y: 182, width: 322, height: 222, fill: "url(#planks)", opacity: 0.55 }, B);
    el("rect", { x: 954, y: 36, width: 172, height: 58, rx: 8, fill: "oklch(52% 0.07 50)" }, B);
    el("rect", { x: 961, y: 43, width: 158, height: 44, rx: 4, fill: "oklch(97% 0.01 85)" }, B);
    el("text", { x: 1040, y: 72, "text-anchor": "middle", class: "plaque" }, B).textContent = "Purplelink";
    el("text", { x: 1040, y: 118, "text-anchor": "middle", class: "board-title" }, B).textContent = "Ben's office";
    el("rect", { x: CEO.x - 62, y: CEO.y - 98, width: 64, height: 66, rx: 16, fill: "oklch(30% 0.05 20)" }, B);
    el("ellipse", { cx: CEO.x, cy: CEO.y + 48, rx: 130, ry: 11, fill: "oklch(0% 0 0 / 0.16)" }, F);
    el("rect", { x: CEO.x - 126, y: CEO.y - 26, width: 252, height: 70, rx: 8, fill: "oklch(38% 0.06 30)" }, F);
    el("rect", { x: CEO.x - 126, y: CEO.y - 26, width: 252, height: 12, rx: 6, fill: "oklch(46% 0.07 30)" }, F);
    el("rect", { x: CEO.x + 54, y: CEO.y - 34, width: 46, height: 12, rx: 3, fill: "oklch(66% 0.2 310)" }, F);
    drawRoom.paperStack = el("g", {}, F);
    drawRoom.ceoBadge = el("g", {}, F);
    el("rect", { x: CEO.x - 102, y: CEO.y - 36, width: 16, height: 16, rx: 3, fill: "oklch(97% 0.01 85)" }, F);
    el("text", { x: CEO.x - 94, y: CEO.y - 25, "text-anchor": "middle", class: "mug" }, F).textContent = "CEO";
    el("rect", { x: CEO.x - 78, y: CEO.y + 6, width: 156, height: 26, rx: 7, fill: "oklch(95% 0.02 85)" }, F);
    el("text", { x: CEO.x, y: CEO.y + 24, "text-anchor": "middle", class: "nameplate" }, F).textContent = "Ben · CEO";
    el("rect", { x: 870, y: 182, width: 10, height: 222, fill: "oklch(50% 0.04 260)" }, F);
    el("rect", { x: 870, y: 398, width: 230, height: 10, fill: "oklch(50% 0.04 260)" }, F);
    el("rect", { x: 880, y: 404, width: 220, height: 2, fill: "oklch(90% 0.03 220 / 0.5)" }, F);

    tickClock();
    setInterval(tickClock, 20000);
  }

  function tickClock() {
    const d = new Date();
    const m = d.getMinutes(), hr = d.getHours();
    drawRoom.minHand.setAttribute("transform", `rotate(${m * 6})`);
    drawRoom.hourHand.setAttribute("transform", `rotate(${((hr % 12) + m / 60) * 30})`);
    const night = hr < 6 || hr >= 20, dusk = !night && (hr >= 17 || hr < 8);
    for (const s of drawRoom.skies) {
      s.sky.setAttribute("fill", night ? "oklch(26% 0.07 275)" : dusk ? "oklch(68% 0.12 45)" : "oklch(82% 0.08 230)");
      s.stars.setAttribute("display", night ? "inline" : "none");
      s.sun.setAttribute("fill", night ? "oklch(94% 0.03 95)" : dusk ? "oklch(80% 0.15 60)" : "oklch(93% 0.13 95)");
    }
  }

  // ---------- people ----------
  function makePerson(w, i) {
    const g = el("g", { class: "person", tabindex: 0, role: "button", "aria-label": `${w.name}, ${w.title}` }, L.people);
    el("ellipse", { cx: 0, cy: 2, rx: 24, ry: 6.5, fill: "oklch(0% 0 0 / 0.2)" }, g);
    const parts = drawDog(g, w.breed, w.outfit, i);
    el("rect", { x: -40, y: -140, width: 80, height: 146, class: "hit" }, g);
    const badge = el("g", {}, g);
    const say = el("g", {}, g);
    const p = { ...parts, g, badge, say, pos: null, target: null, poseKey: "", walkT: 0, walking: false };
    const open = () => (w.id === "ben" ? openCeoPanel() : openPanel(w.id));
    g.addEventListener("click", open);
    g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } });
    people[w.id] = p;
    return p;
  }

  function show(n, on) { n.setAttribute("display", on ? "inline" : "none"); }

  function setPose(p, pose, extra) {
    const key = pose + "|" + (extra || "");
    if (p.poseKey === key) return;
    p.poseKey = key;
    const resting = pose === "idle" || pose === "content";
    const talking = pose === "hand";
    show(p.eyesOpen, !resting);
    show(p.eyesShut, resting);
    show(p.mouthOpen, talking);
    show(p.mouth, !talking);
    show(p.armR, !talking);
    show(p.armUp, talking);
    p.armUpInner.setAttribute("class", talking ? "wave" : "");
    p.body.setAttribute("class", ["thinking", "reading", "running", "browsing", "delegating", "shift", "idle", "content"].includes(pose) ? "bob" : "");
    p.armL.setAttribute("class", pose === "typing" ? "tap" : "");
    p.armR.setAttribute("class", pose === "typing" ? "tap tap-late" : "");
    p.tail.setAttribute("class", "tail " + (talking || pose === "walking" ? "wag-fast" : resting ? "wag-slow" : "wag"));
    p.badge.replaceChildren();
    if (talking) {
      el("circle", { cx: 30, cy: -126, r: 14, class: "alert" }, p.badge);
      el("text", { x: 30, y: -120, "text-anchor": "middle", class: "alert-text" }, p.badge).textContent = "!";
    } else if (pose === "thinking") {
      el("circle", { cx: 26, cy: -120, r: 3.5, class: "bubble" }, p.badge);
      el("circle", { cx: 33, cy: -130, r: 5, class: "bubble" }, p.badge);
      el("rect", { x: 30, y: -160, width: 48, height: 26, rx: 13, class: "bubble" }, p.badge);
      [43, 54, 65].forEach((x, k) => el("circle", { cx: x, cy: -147, r: 3.6, class: `bubble-dot dot${k + 1}` }, p.badge));
    } else if (pose === "idle") {
      [0, 1].forEach((k) => { el("text", { x: 22 + k * 10, y: -112 - k * 12, class: `zz zz${k + 1}` }, p.badge).textContent = "z"; });
    } else if (POSE_ICON[pose] || extra) {
      const label = extra || POSE_ICON[pose];
      const wdt = label.length * 7.2 + 22;
      el("path", { d: "M30 -133 l-6 9 l13 -9 z", class: "bubble" }, p.badge);
      el("rect", { x: 22, y: -158, width: wdt, height: 26, rx: 13, class: "bubble" }, p.badge);
      el("text", { x: 22 + wdt / 2, y: -140, "text-anchor": "middle", class: "bubble-text" }, p.badge).textContent = label;
    }
  }

  function setSaying(rid) {
    const p = people[rid];
    if (!p) return;
    p.say.replaceChildren();
    const s = sayings[rid];
    if (!s || s.until < Date.now()) return;
    const text = clip(s.text, 46);
    const wdt = Math.min(330, text.length * 6.4 + 24);
    el("rect", { x: -wdt / 2 + 3, y: -191, width: wdt, height: 30, rx: 10, fill: "oklch(0% 0 0 / 0.25)" }, p.say);
    el("rect", { x: -wdt / 2, y: -194, width: wdt, height: 30, rx: 10, class: "say" }, p.say);
    el("path", { d: "M-6 -165 l6 9 l6 -9 z", class: "say" }, p.say);
    el("text", { x: 0, y: -174, "text-anchor": "middle", class: "say-text" }, p.say).textContent = text;
  }

  function step() {
    const nowMs = Date.now();
    for (const rid in people) {
      const p = people[rid];
      if (!p.target) continue;
      if (!p.pos || REDUCED) p.pos = { ...p.target };
      const dx = p.target.x - p.pos.x, dy = p.target.y - p.pos.y;
      const dist = Math.hypot(dx, dy);
      const moving = dist > 1.5;
      if (moving) {
        const v = Math.min(dist, 3.6);
        p.pos.x += (dx / dist) * v; p.pos.y += (dy / dist) * v;
        p.walkT += 0.32;
        if (!p.walking) { p.walking = true; setPose(p, "walking"); }
      } else if (p.walking) {
        p.walking = false; p.poseKey = ""; render();
      }
      const sw = moving ? Math.sin(p.walkT) * 4 : 0;
      p.legL.setAttribute("transform", `translate(0 ${(-Math.max(0, sw)).toFixed(1)})`);
      p.legR.setAttribute("transform", `translate(0 ${Math.min(0, sw).toFixed(1)})`);
      const hop = moving ? -Math.abs(Math.sin(p.walkT)) * 3 : 0;
      p.g.setAttribute("transform", `translate(${p.pos.x.toFixed(1)} ${(p.pos.y + hop).toFixed(1)})`);
      p.dog.setAttribute("transform", moving && dx < 0 ? "scale(-1 1)" : "");
      if (sayings[rid] && sayings[rid].until < nowMs && p.say.firstChild) p.say.replaceChildren();
    }
    requestAnimationFrame(step);
  }

  // ---------- render ----------
  function render() {
    if (!state) return;
    $("pill-desks").textContent = `${state.running} of ${state.cap} at work`;
    $("pill-queue").textContent = `${state.queue_total} waiting for approval`;
    $("pill-paused").hidden = !state.paused;
    const asks = state.workers.filter((w) => w.needs_ben).length;
    const ceo = asks + state.unassigned_queue.length;
    $("ceo-count").textContent = ceo;

    const ben = people.ben || makePerson(BEN, 4);
    ben.target = { x: CEO.x - 30, y: CEO.y + 8 };
    setPose(ben, ceo ? "reading" : "content", ceo ? `${ceo} for you` : "");
    drawStack(ceo);

    let bed = 0;
    state.workers.forEach((w, i) => {
      const p = people[w.id] || makePerson(w, i);
      const d = DESKS[i % DESKS.length];
      const atDesk = ["working", "needs_ben"].includes(w.status) || w.pose === "shift";
      p.target = atDesk ? { x: d.x - 30, y: d.y + 6 } : BEDS[bed++ % BEDS.length];
      if (!p.walking) setPose(p, atDesk ? (w.needs_ben ? "hand" : w.pose) : "idle");
      const desk = drawRoom.desks[i % drawRoom.desks.length];
      desk.name.textContent = `${w.name} · ${w.title}`;
      desk.doing.textContent = clip(w.status === "working" ? w.label
        : w.needs_ben ? "has a question for you"
        : w.pose === "shift" ? "on a scheduled shift"
        : w.status === "waiting_slot" ? `napping until a desk frees up (${w.inbox.length})`
        : w.status === "held" ? `on hold (${w.inbox.length} waiting)`
        : w.last_result ? `napping · last done ${ago(w.last_result.t)}` : "napping", 42);
      const busy = w.status === "working" || w.pose === "shift";
      desk.bg.setAttribute("fill", busy ? "oklch(30% 0.06 250)" : "oklch(22% 0.02 280)");
      if (busy !== desk.busy) {
        desk.busy = busy;
        desk.lines.replaceChildren();
        if (busy) {
          desk.lines.setAttribute("class", "scroll");
          const cols = ["oklch(80% 0.13 150)", "oklch(80% 0.12 230)", "oklch(85% 0.12 85)", "oklch(78% 0.14 310)"];
          for (let k = 0; k < 7; k++)
            el("rect", { x: 5 + (k % 3) * 5, y: 5 + k * 6, width: 16 + ((k * 13) % 28), height: 2.8, rx: 1.4, fill: cols[k % 4] }, desk.lines);
        }
      }
    });
    drawNotes();
    renderRoster();
    if (openRole) renderPanel();
    else if (openCeo) renderCeo();
  }

  function drawStack(n) {
    const g = drawRoom.paperStack;
    g.replaceChildren();
    for (let k = 0; k < Math.min(n, 6); k++)
      el("rect", { x: CEO.x + 57 + (k % 2), y: CEO.y - 38 - k * 3.5, width: 40, height: 4, rx: 1, fill: "oklch(97% 0.01 85)",
        stroke: "oklch(80% 0.01 85)", "stroke-width": 0.6 }, g);
    const b = drawRoom.ceoBadge;
    b.replaceChildren();
    if (n) {
      el("circle", { cx: CEO.x + 102, cy: CEO.y - 58, r: 12, fill: "oklch(62% 0.2 25)" }, b);
      el("text", { x: CEO.x + 102, y: CEO.y - 53.5, "text-anchor": "middle", class: "count" }, b).textContent = n;
    }
  }

  function drawNotes() {
    const g = drawRoom.notes;
    g.replaceChildren();
    const counts = [];
    for (const w of state.workers) if (w.queue.length) counts.push([w.name, w.queue.length]);
    if (state.unassigned_queue.length) counts.push(["No owner", state.unassigned_queue.length]);
    const colors = ["oklch(90% 0.1 95)", "oklch(88% 0.07 150)", "oklch(88% 0.06 230)", "oklch(88% 0.07 20)", "oklch(89% 0.06 310)"];
    counts.slice(0, 6).forEach(([name, n], i) => {
      const x = 658 + (i % 3) * 63, y = 56 + Math.floor(i / 3) * 44;
      el("rect", { x, y, width: 56, height: 38, rx: 2, fill: colors[i % colors.length], transform: `rotate(${i % 2 ? 3 : -3} ${x + 28} ${y + 19})` }, g);
      el("circle", { cx: x + 28, cy: y + 4, r: 3, fill: "oklch(60% 0.18 25)" }, g);
      el("text", { x: x + 28, y: y + 21, "text-anchor": "middle", class: "note-text" }, g).textContent = name;
      el("text", { x: x + 28, y: y + 33, "text-anchor": "middle", class: "note-text" }, g).textContent = `${n} item${n > 1 ? "s" : ""}`;
    });
    if (!counts.length) el("text", { x: 747, y: 96, "text-anchor": "middle", class: "note-text" }, g).textContent = "All clear";
  }

  function statusWord(w) {
    return { working: "at work", idle: "napping", needs_ben: "question", waiting_slot: "waiting", held: "on hold" }[w.status] || w.status;
  }

  function portrait(w, size) {
    const s = document.createElementNS(NS, "svg");
    s.setAttribute("viewBox", "-48 -140 96 96");
    s.setAttribute("width", size);
    s.setAttribute("height", size);
    s.setAttribute("aria-hidden", "true");
    s.setAttribute("class", "portrait");
    drawDog(s, w.breed, w.outfit, 0);
    return s;
  }

  function renderRoster() {
    const ul = $("roster");
    const sig = state.workers.map((w) => w.id + w.status).join();
    if (ul.dataset.sig !== sig) {
      ul.dataset.sig = sig;
      ul.replaceChildren(...state.workers.map((w) => h("li", {},
        h("button", { type: "button", on: { click: () => openPanel(w.id) } },
          portrait(w, 48),
          h("span", { class: "who" }, h("strong", {}, w.name), h("span", {}, w.title)),
          h("span", { class: `st st-${w.status}` }, statusWord(w))))));
    }
    const sel = $("assign-role");
    if (!sel.options.length) for (const w of state.workers) sel.appendChild(h("option", { value: w.id }, `${w.name} (${w.title})`));
  }

  // ---------- panels ----------
  function openPanel(rid) {
    openRole = rid; openCeo = false;
    $("panel").hidden = false;
    loadEvents(rid).then(renderPanel);
    renderPanel();
  }
  function openCeoPanel() { openRole = null; openCeo = true; $("panel").hidden = false; renderCeo(); }
  function closePanel() { openRole = null; openCeo = false; $("panel").hidden = true; }

  async function loadEvents(rid) {
    try { const d = await api("GET", `/api/events/${rid}?n=80`); events[rid] = d.events || []; } catch (e) { /* the state shows errors */ }
  }

  function setHead(w, sub) {
    $("panel-portrait").replaceChildren(portrait(w, 72));
    $("panel-name").textContent = w.name;
    $("panel-title").textContent = sub;
  }

  function queueCard(q) {
    const out = h("p", { class: "out" });
    const reason = h("select", { "aria-label": "Reject reason" },
      ...["not-now", "tone", "wrong-target", "wrong-fact", "no-value", "risk"].map((r) => h("option", { value: r }, r)));
    const act = async (kind, btn) => {
      btn.disabled = true;
      try {
        const d = await api("POST", `/api/queue/${kind}`, { id: q.id, reason: reason.value });
        out.textContent = d.output || (d.ok ? "Done" : "Failed");
      } catch (e) { out.textContent = e.message; btn.disabled = false; }
    };
    const ok = h("button", { class: "btn btn-good btn-sm", type: "button" }, "Approve");
    const no = h("button", { class: "btn btn-danger btn-sm", type: "button" }, "Reject");
    ok.addEventListener("click", () => act("approve", ok));
    no.addEventListener("click", () => act("reject", no));
    return h("div", { class: "q" },
      h("p", {}, q.target || q.id),
      h("small", {}, `${q.id} · ${q.kind || ""} · ${q.job || ""}${q.expires ? " · expires " + q.expires : ""}`),
      h("div", { class: "row" }, ok, reason, no), out);
  }

  function renderPanel() {
    const w = state && state.workers.find((x) => x.id === openRole);
    if (!w) return;
    const b = BREEDS[w.breed] || {}, o = OUTFITS[w.outfit] || {};
    setHead(w, `${w.title} · ${statusWord(w)}`);
    const body = $("panel-body");
    const keepLog = body.querySelector(".log");
    const atBottom = !keepLog || keepLog.scrollTop + keepLog.clientHeight >= keepLog.scrollHeight - 30;
    const draft = body.querySelector("textarea");
    const draftText = draft ? draft.value : "";
    const hadFocus = draft && document.activeElement === draft;

    const msg = h("textarea", { "aria-label": `Message ${w.name}`, placeholder: w.status === "working"
      ? "Steer mid-task: delivered now" : "Goes as the next task, resuming where it left off" });
    msg.value = draftText;
    const send = h("button", { class: "btn btn-primary btn-sm", type: "button" }, w.status === "working" ? "Send now" : "Send");
    const fb = h("p", { class: "out" });
    send.addEventListener("click", async () => {
      if (!msg.value.trim()) return;
      send.disabled = true;
      try { const d = await api("POST", "/api/message", { role: w.id, text: msg.value }); msg.value = ""; fb.textContent = `Delivered: ${d.delivered}`; }
      catch (e) { fb.textContent = e.message; }
      send.disabled = false;
    });
    const hold = h("button", { class: "btn btn-sm", type: "button" }, w.held ? "Release" : "Hold");
    hold.addEventListener("click", () => api("POST", "/api/hold", { role: w.id, on: !w.held }).catch((e) => (fb.textContent = e.message)));
    const stop = h("button", { class: "btn btn-danger btn-sm", type: "button", disabled: w.status === "working" ? null : "" }, "Stop now");
    stop.addEventListener("click", () => api("POST", "/api/stop", { role: w.id }).catch((e) => (fb.textContent = e.message)));

    const evs = (events[w.id] || []).slice(-120);
    const log = h("ul", { class: "log", "aria-live": "off" }, ...evs.map((e) => h("li", {},
      h("span", { class: `k k-${e.kind}` }, e.kind + (e.tool ? " " + e.tool : "")), clip(e.text, 900))));
    const shift = w.shift || {};

    body.replaceChildren(
      h("p", { class: "persona" }, `${b.label || "Dog"} in a ${o.label || "sweater"}. ${w.persona || ""}`),
      w.needs_ben ? h("div", { class: "task ask" }, `Question for you: ${w.needs_ben}`) : null,
      h("h3", {}, "Now"),
      h("div", { class: "task" }, w.task ? w.task : (w.pose === "shift" ? `On shift: ${shift.active.title}` : "No task. Napping in the break room.")),
      w.inbox.length ? h("p", { class: "muted" }, `${w.inbox.length} waiting in the inbox${w.held ? " (held)" : ""}`) : null,
      h("div", { class: "row" }, hold, stop),
      h("h3", {}, "Talk to " + w.name), msg, h("div", { class: "row" }, send), fb,
      h("h3", {}, "Live"), evs.length ? log : h("p", { class: "muted" }, "Nothing yet this session."),
      w.last_result ? h("div", {}, h("h3", {}, `Last result, ${ago(w.last_result.t)}`), h("div", { class: "task" }, clip(w.last_result.text, 1500))) : null,
      h("h3", {}, "Scheduled shifts"),
      h("p", { class: "muted" }, shift.last ? `Last: ${shift.last.title}, ${ago(shift.last.t)}` : "None seen in the last 36 h."),
      h("h3", {}, `Waiting for your approval (${w.queue.length})`),
      ...(w.queue.length ? w.queue.map(queueCard) : [h("p", { class: "muted" }, "Nothing pending.")]),
    );
    const newLog = body.querySelector(".log");
    if (newLog && atBottom) newLog.scrollTop = newLog.scrollHeight;
    else if (newLog && keepLog) newLog.scrollTop = keepLog.scrollTop;
    if (hadFocus) { msg.focus(); msg.setSelectionRange(msg.value.length, msg.value.length); }
  }

  function renderCeo() {
    setHead(BEN, "CEO · your inbox");
    const asks = state.workers.filter((w) => w.needs_ben);
    $("panel-body").replaceChildren(
      h("p", { class: "persona" }, `Shiba Inu in a ${OUTFITS.blazer.label}. ${BEN.persona}`),
      h("h3", {}, `Questions (${asks.length})`),
      ...(asks.length ? asks.map((w) => h("div", { class: "task ask" }, h("strong", {}, w.name + ": "), w.needs_ben,
        h("div", { class: "row" }, h("button", { class: "btn btn-sm", type: "button", on: { click: () => openPanel(w.id) } }, "Answer"))))
        : [h("p", { class: "muted" }, "None.")]),
      h("h3", {}, `Approvals no worker owns (${state.unassigned_queue.length})`),
      ...state.unassigned_queue.map(queueCard),
    );
  }

  // ---------- live ----------
  function onEvent(rid, ev) {
    (events[rid] = events[rid] || []).push(ev);
    if (events[rid].length > 300) events[rid].splice(0, events[rid].length - 300);
    const txt = ev.kind === "tool" ? `${ev.tool}: ${ev.text}` : ["said", "thinking", "ben", "assigned"].includes(ev.kind) ? ev.text : null;
    if (txt) { sayings[rid] = { text: txt, until: Date.now() + 4500 }; setSaying(rid); }
    if (openRole === rid) renderPanel();
  }

  function connect() {
    const es = new EventSource(`/api/stream?token=${encodeURIComponent(TOKEN)}`);
    es.onopen = () => { $("pill-conn").hidden = true; };
    es.onmessage = (m) => {
      const d = JSON.parse(m.data);
      if (d.type === "state") {
        state = d.state;
        for (const w of state.workers) if (w.events && !events[w.id]) events[w.id] = w.events;
        render();
      } else if (d.type === "event") onEvent(d.role, d.event);
    };
    es.onerror = () => { $("pill-conn").hidden = false; };
  }

  $("panel-close").addEventListener("click", closePanel);
  $("btn-ceo").addEventListener("click", openCeoPanel);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("panel").hidden) closePanel(); });
  $("assign").addEventListener("submit", async (e) => {
    e.preventDefault();
    const task = $("assign-task").value.trim();
    if (!task) return;
    try { await api("POST", "/api/assign", { role: $("assign-role").value, task }); $("assign-task").value = ""; }
    catch (err) { $("pill-conn").hidden = false; $("pill-conn").textContent = err.message; }
  });

  drawRoom();
  connect();
  requestAnimationFrame(step);
})();
