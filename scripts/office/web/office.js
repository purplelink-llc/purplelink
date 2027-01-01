"use strict";
// Office page: a painted office floor where each worker is a chibi dog.
// Phone first: the scene pans sideways, the dock (inbox, floors, add) sits in the thumb zone, details open in a sheet. Where it sits and what it does comes from the
// worker's real state and events; nothing moves for show. Ben (Shiba Inu, CEO) sits in the glass corner office.
// The art is painted (scripts/office/build_art.py cuts it); live parts (screens, clock, notes, text) are drawn on top.
(() => {
  const NS = "http://www.w3.org/2000/svg";
  const REDUCED = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const svg = document.getElementById("floor");
  const $ = (id) => document.getElementById(id);
  const ARTDIR = "/static/art/";

  // ---------- cast ----------
  const BREED_LABEL = { shiba: "Shiba Inu", golden: "Golden Retriever", shepherd: "German Shepherd",
    corgi: "Pembroke Welsh Corgi", collie: "Border Collie", beagle: "Beagle", dachshund: "Dachshund",
    poodle: "Standard Poodle", pug: "Pug", husky: "Siberian Husky", jackrussell: "Jack Russell Terrier",
    bernese: "Bernese Mountain Dog", dalmatian: "Dalmatian", basset: "Basset Hound", bulldog: "English Bulldog",
    aussie: "Australian Shepherd", labrador: "Labrador Retriever", schnauzer: "Miniature Schnauzer", samoyed: "Samoyed" };
  const OUTFIT_LABEL = { quarterzip: "heather quarter-zip and round glasses", turtleneck: "charcoal turtleneck with an ID badge",
    cableknit: "cream cable-knit sweater", argyle: "argyle sweater vest over a white shirt",
    blazer: "navy blazer over a cream turtleneck", cardigan: "red cardigan", mustard: "mustard turtleneck",
    blackturtle: "black turtleneck", henley: "striped henley", flannel: "flannel overshirt", hoodie: "zip hoodie",
    tweed: "tweed blazer with elbow patches", labcoat: "lab coat over a sweater", vest: "knit vest and bow tie",
    fleece: "fleece vest", apron: "canvas workshop apron over a striped henley",
    safetyglasses: "grey polo with safety glasses pushed up", lanyard: "light-blue button-down with a lanyard",
    denim: "denim jacket and a mustard beanie" };
  const BEN = { id: "ben", name: "Ben", title: "CEO", breed: "shiba", outfit: "blazer",
    persona: "Confident, independent, decides fast. Signs off on anything that leaves the building." };

  // ---------- layout: measured on the painted room, scene 1200 x 675 ----------
  // cx = chair centre, top = front edge of the desk top. A sitting dog's feet go FEET below the desk edge, out of sight.
  const FEET = 32;
  // Every floor is painted on the same plan (four desks left, a feature corner top right, a break nook bottom right);
  // a floor that measured differently overrides its parts in LAYOUTS.
  const BASE = {
    desks: [
      { cx: 260, top: 320, x0: 78, x1: 347, scr: { x: 130, y: 258, w: 83, h: 50 } },
      { cx: 637, top: 320, x0: 455, x1: 727, scr: { x: 507, y: 258, w: 83, h: 50 } },
      { cx: 260, top: 510, x0: 70, x1: 355, scr: { x: 130, y: 448, w: 83, h: 50 } },
      { cx: 641, top: 510, x0: 450, x1: 735, scr: { x: 507, y: 443, w: 85, h: 50 } },
    ],
    beds: [{ x: 872, y: 512, rim: 500 }, { x: 975, y: 512, rim: 500 }, { x: 877, y: 582, rim: 572 }, { x: 998, y: 582, rim: 572 }],
    skies: [[110, 91, 133, 120], [610, 91, 130, 120]],
    clock: { x: 484, y: 74 },
    board: { x: 448, y: 136 },
    sign: { x: 1033, y: 54 },
    help: { x: 402, y: 648 },      // the help desk, in the aisle (visible on a phone): a failed run waits here until seen
    front: [],
  };
  // The department floors were painted from one plan, measured on office-room-video.png.
  const STUDIO = {
    desks: [
      { cx: 318, top: 305, x0: 75, x1: 392, h: 50, mug: [310, 280, 68, 52], scr: { x: 176, y: 227, w: 88, h: 68 } },
      { cx: 688, top: 308, x0: 460, x1: 768, h: 50, mug: [684, 284, 68, 46], scr: { x: 544, y: 229, w: 92, h: 70 } },
      { cx: 291, top: 457, x0: 22, x1: 380, h: 50, mug: [292, 432, 72, 62], scr: { x: 131, y: 360, w: 113, h: 95 } },
      { cx: 695, top: 462, x0: 450, x1: 785, h: 50, mug: [700, 436, 64, 60], scr: { x: 539, y: 363, w: 110, h: 93 } },
    ],
    beds: [{ x: 888, y: 451, rim: 440 }, { x: 1004, y: 451, rim: 440 }, { x: 922, y: 531, rim: 520 }, { x: 1060, y: 531, rim: 520 }],
    skies: [[25, 20, 105, 265], [145, 20, 95, 265]],
    clock: { x: 392, y: 78, r: 36 },
    board: { x: 326, y: 140 },
    sign: { x: 1000, y: 30 },
    help: { x: 418, y: 648 },
    bedClip: [136, 48],
    twoLinePlate: true,
  };
  const LAYOUTS = {
    hq: { front: [[888, 230, 290, 100], [920, 206, 70, 26], [1078, 182, 72, 50]] },   // Ben's desk, tray, plant
    marketing: STUDIO, video: STUDIO, game: STUDIO, lab: STUDIO, back: STUDIO,
    rnd: {},   // R&D lab: an edit of the HQ painting (print farm where Ben's office is), so HQ's measurements hold
  };
  // A floor made on the page borrows a department painting (its art) and that painting's plan.
  const artOf = (id) => ((state && state.rooms) || []).find((r) => r.id === id)?.art || (ART.rooms || []).find((r) => r === id) || "hq";
  const layoutFor = (room) => ({ ...BASE, ...(LAYOUTS[room] || LAYOUTS[artOf(room)] || {}) });
  const CEO = { cx: 1033, top: 233 };
  let room = "hq";
  let view = "overview";   // "overview" (the default tab) or "floor" (the illustrated floors)
  let lay = layoutFor("hq");
  const POSE_ICON = { reading: "Reading", typing: "Typing", running: "Running", browsing: "On the web",
    delegating: "Briefing", shift: "On shift" };

  let state = null;
  let ART = {};
  const people = {};
  const events = {};
  const sayings = {};
  const L = {};   // layers: back, people, front
  const scene = {};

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
  function ago(t) {
    if (!t) return "";
    const s = Math.max(0, Date.now() / 1000 - t);
    if (s < 60) return "just now";
    if (s < 3600) return `${Math.round(s / 60)} min ago`;
    if (s < 86400) return `${Math.round(s / 3600)} h ago`;
    return `${Math.round(s / 86400)} d ago`;
  }
  // a task as a title: the self-start prompt is a paragraph, so it gets a short name; others keep their first line
  function taskTitle(t) {
    t = String(t || "");
    if (/^Self-start\b/.test(t)) return "Picked its own task";
    return t.split("\n")[0];
  }
  function clip(s, n) { s = String(s || "").replace(/\s+/g, " ").trim(); return s.length > n ? s.slice(0, n - 1) + "…" : s; }
  // long results: keep line breaks, drop markdown marks (bold, code ticks, table rules) so they read as text
  function plain(s, n) {
    s = String(s || "").replace(/\r/g, "")
      .replace(/^[ \t]*\|?[ \t]*:?-{3,}[^\n]*\n?/gm, "")
      .replace(/^[ \t]*\|([^\n]*)\|[ \t]*$/gm, (_, row) => row.split("|").map((c) => c.trim()).filter(Boolean).join(" · "))
      .replace(/\*\*|__|`/g, "").replace(/^#{1,6}\s+/gm, "")
      .replace(/\n{3,}/g, "\n\n").trim();
    return s.length > n ? s.slice(0, n - 1) + "…" : s;
  }
  async function api(method, path, body) {
    const r = await OfficeLive.call(path, { method, headers: { "Content-Type": "application/json" },
      body: body ? JSON.stringify(body) : undefined, keepalive: method === "POST" });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || r.statusText);
    return d;
  }
  const breedOf = (w) => (w.id === "ben" ? "shiba" : ART[`${w.breed}-sit`] ? w.breed : "golden");
  const roomOf = (w) => w.room || "hq";
  const roomName = (id) => ((state && state.rooms) || []).find((r) => r.id === id)?.name || "HQ";

  // ---------- the room ----------
  function drawRoom() {
    lay = layoutFor(room);
    for (const k in people) delete people[k];
    svg.replaceChildren(svg.querySelector("title"));
    const art = artOf(room);
    const img = ART.rooms && ART.rooms.includes(art) ? `room-${art}.webp` : "room-hq.webp";
    const defs = el("defs", {}, svg);
    // The front layer is the same painting again, shown only where furniture stands in front of a dog.
    const clipId = `front-${room}`;
    const front = el("clipPath", { id: clipId }, defs);
    for (const d of lay.desks) {
      el("rect", { x: d.x0 - 4, y: d.top - 3, width: d.x1 - d.x0 + 8, height: d.h || 62 }, front);
      const [mx, my, mw, mh] = d.mug || [d.cx + 30, d.top - 32, 42, 32];   // the mug
      el("rect", { x: mx, y: my, width: mw, height: mh }, front);
    }
    for (const [x, y, width, height] of lay.front) el("rect", { x, y, width, height }, front);
    const [bw, bh] = lay.bedClip || [120, 40];
    for (const b of lay.beds) el("rect", { x: b.x - bw / 2, y: b.rim, width: bw, height: bh }, front);

    L.back = el("g", {}, svg);
    el("image", { href: ARTDIR + img, width: 1200, height: 675, preserveAspectRatio: "none" }, L.back);
    L.people = el("g", {}, svg);
    L.front = el("g", {}, svg);
    el("image", { href: ARTDIR + img, width: 1200, height: 675, preserveAspectRatio: "none", "clip-path": `url(#${clipId})` }, L.front);
    // lights down when nobody on this floor is working
    scene.dim = el("rect", { width: 1200, height: 675, class: "dim" }, L.front);
    // partner threads (ASK / HANDOFF) are drawn above everything else
    L.links = el("g", { class: "links", "aria-hidden": "true" }, svg);
    const B = L.back, F = L.front;

    // windows: the painting is daytime, so tint the glass by the real hour
    scene.skies = lay.skies.map(([x, y, w, hh]) => {
      const tint = el("rect", { x, y, width: w, height: hh, rx: 3 }, B);
      const stars = el("g", {}, B);
      for (let i = 0; i < 6; i++) el("circle", { cx: x + 12 + (i * 41) % (w - 20), cy: y + 12 + (i * 29) % (hh - 30), r: 1.5, fill: "white" }, stars);
      return { tint, stars };
    });
    // the painted clock shows a fixed time: cover its face and draw live hands
    const c = el("g", { transform: `translate(${lay.clock.x} ${lay.clock.y}) scale(${(lay.clock.r || 29) / 29})` }, B);
    el("circle", { r: 29, fill: "oklch(95% 0.02 85)" }, c);
    for (let i = 0; i < 12; i++) el("rect", { x: -1.2, y: -26, width: 2.4, height: i % 3 ? 3 : 6, fill: "oklch(30% 0.03 40)", transform: `rotate(${i * 30})` }, c);
    scene.hourHand = el("line", { x1: 0, y1: 0, x2: 0, y2: -13, stroke: "oklch(26% 0.03 40)", "stroke-width": 3.4, "stroke-linecap": "round" }, c);
    scene.minHand = el("line", { x1: 0, y1: 0, x2: 0, y2: -20, stroke: "oklch(26% 0.03 40)", "stroke-width": 2.2, "stroke-linecap": "round" }, c);
    el("circle", { r: 2.4, fill: "oklch(55% 0.17 25)" }, c);
    // cork board: what waits for Ben, per worker
    const bd = lay.board;
    el("rect", { x: bd.x, y: bd.y, width: 123, height: 83, rx: 3, fill: "oklch(67% 0.085 65)" }, B);
    el("text", { x: bd.x + 61, y: bd.y + 14, "text-anchor": "middle", class: "board-title" }, B).textContent = "For Ben";
    scene.notes = el("g", {}, B);
    // signs
    const label = room === "hq" ? "Ben's office" : roomName(room);
    const sw = label.length * 7.2 + 26;
    el("rect", { x: lay.sign.x - sw / 2, y: lay.sign.y - 12, width: sw, height: 24, rx: 6, class: "plate" }, B);
    el("text", { x: lay.sign.x, y: lay.sign.y + 5, "text-anchor": "middle", class: "plate-text" }, B).textContent = label;

    // the help desk (2026-12-13): shown while a failed worker on this floor waits to be seen
    scene.help = el("g", { display: "none", class: "help-sign" }, svg);     // above the dogs and the furniture
    el("rect", { x: lay.help.x - 46, y: lay.help.y + 2, width: 92, height: 22, rx: 6, class: "plate help-plate" }, scene.help);
    el("text", { x: lay.help.x, y: lay.help.y + 17.5, "text-anchor": "middle", class: "plate-text help-text" }, scene.help).textContent = "Help desk";
    // desks: a live screen and a nameplate. A free desk is a "+" that opens Add for this floor.
    scene.desks = lay.desks.map((d) => {
      const s = d.scr;
      const screen = el("svg", { x: s.x, y: s.y, width: s.w, height: s.h, viewBox: `0 0 ${s.w} ${s.h}` }, B);
      const bg = el("rect", { width: s.w, height: s.h, rx: 3, fill: "transparent" }, screen);
      const lines = el("g", {}, screen);
      const mid = (d.x0 + d.x1) / 2, py = d.top + (lay.twoLinePlate ? 20 : 34);
      const plate = el("g", { class: "desk-plate" }, F);
      el("rect", { x: mid - 78, y: py, width: 156, height: 28, rx: 8, class: "plate" }, plate);
      const name = el("text", { x: mid, y: py + 19.5, "text-anchor": "middle", class: "nameplate" }, plate);
      const add = el("g", { class: "free", tabindex: 0, role: "button", "aria-label": "Free desk: add a worker here", display: "none" }, F);
      el("rect", { x: mid - 70, y: d.top - 120, width: 140, height: 150, class: "hit" }, add);
      el("circle", { cx: mid, cy: d.top - 40, r: 30, class: "free-ring" }, add);
      el("path", { d: `M${mid - 13} ${d.top - 40}h26M${mid} ${d.top - 53}v26`, class: "free-plus" }, add);
      const go = () => openAdd("worker", room);
      add.addEventListener("click", go);
      add.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } });
      return { bg, lines, name, plate, add, w: s.w, h: s.h };
    });
    // Ben's paper stack and count
    scene.paperStack = el("g", {}, F);
    scene.ceoBadge = el("g", {}, F);

    tickClock();
    scene.named = !!(state && state.rooms);
  }

  function tickClock() {
    const d = new Date();
    const m = d.getMinutes(), hr = d.getHours();
    scene.minHand.setAttribute("transform", `rotate(${m * 6})`);
    scene.hourHand.setAttribute("transform", `rotate(${((hr % 12) + m / 60) * 30})`);
    const night = hr < 6 || hr >= 20, dusk = !night && (hr >= 17 || hr < 8);
    for (const s of scene.skies) {
      s.tint.setAttribute("fill", night ? "oklch(22% 0.07 275 / 0.82)" : dusk ? "oklch(62% 0.14 45 / 0.38)" : "transparent");
      s.stars.setAttribute("display", night ? "inline" : "none");
    }
  }

  // ---------- people ----------
  // Each dog is a group whose origin is its feet. Every pose is its own painted image; a pose change only flips display.
  function makePerson(w) {
    const g = el("g", { class: "person", tabindex: 0, role: "button",
      "aria-label": w.id === "ben" ? `${w.name}, ${w.title}: give the office an idea` : `${w.name}, ${w.title}` }, L.people);
    const ring = el("ellipse", { cx: 0, cy: 0, rx: 46, ry: 13, class: "team-ring", display: "none" }, g);   // a squad's color
    const flip = el("g", {}, g);
    const breed = breedOf(w);
    const poses = w.id === "ben" ? ["read", "sip", "wave"] : ["sit", "hand", "sleep", "walk"];
    const img = {};
    for (const pose of poses) {
      const a = ART[`${breed}-${pose}`];
      if (!a) continue;
      img[pose] = el("image", { href: `${ARTDIR}${breed}-${pose}.webp`, x: -a.ax, y: -a.h, width: a.w, height: a.h, display: "none" }, flip);
    }
    const hit = el("rect", { x: -48, y: -140, width: 96, height: 146, class: "hit" }, g);
    const badge = el("g", {}, g);
    const say = el("g", {}, g);
    const fan = el("g", { class: "fan" }, g);      // "fanning out to N" under the feet of a fan-out run
    const p = { g, flip, img, hit, badge, say, ring, fan, fanKey: "", pos: null, target: null, poseKey: "", walkT: 0, walking: false, shown: null };
    const open = () => (w.id === "ben" ? openIdea() : openDog(w.id));
    g.addEventListener("click", open);
    g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } });
    if (w.id === "ben") {
      const wave = (on) => { p.waving = on; p.poseKey = ""; render(); };
      for (const [a, b] of [["mouseenter", true], ["mouseleave", false], ["focus", true], ["blur", false]]) g.addEventListener(a, () => wave(b));
    }
    people[w.id] = p;
    return p;
  }

  function showSprite(p, name, cls) {
    if (p.shown !== name) {
      if (p.shown && p.img[p.shown]) p.img[p.shown].setAttribute("display", "none");
      if (p.img[name]) p.img[name].setAttribute("display", "inline");
      p.shown = name;
    }
    if (p.img[name]) p.img[name].setAttribute("class", cls || "");
  }

  function setPose(p, pose, extra) {
    const key = pose + "|" + (extra || "");
    if (p.poseKey === key) return;
    p.poseKey = key;
    const sleeping = pose === "idle";
    if (p.img.read) {   // Ben
      showSprite(p, p.waving ? "wave" : pose === "content" ? "sip" : "read", "bob");
    } else {
      const sprite = pose === "walking" ? "walk" : sleeping ? "sleep" : pose === "hand" ? "hand" : "sit";
      showSprite(p, sprite, pose === "typing" ? "tap" : sleeping ? "breathe" : pose === "walking" ? "" : "bob");
    }
    const a = p.img[p.shown];
    if (a) {
      const hh = +a.getAttribute("height"), ww = +a.getAttribute("width");
      p.hit.setAttribute("x", -ww / 2); p.hit.setAttribute("width", ww);
      p.hit.setAttribute("y", -hh); p.hit.setAttribute("height", hh + 4);
    }
    const top = sleeping ? -48 : -134;
    p.badge.replaceChildren();
    if (pose === "hand") {
      el("circle", { cx: 34, cy: top - 4, r: 14, class: "alert" }, p.badge);
      el("text", { x: 34, y: top + 2, "text-anchor": "middle", class: "alert-text" }, p.badge).textContent = "!";
    } else if (pose === "thinking") {
      el("circle", { cx: 28, cy: top + 6, r: 3.5, class: "bubble" }, p.badge);
      el("circle", { cx: 35, cy: top - 4, r: 5, class: "bubble" }, p.badge);
      el("rect", { x: 32, y: top - 34, width: 48, height: 26, rx: 13, class: "bubble" }, p.badge);
      [45, 56, 67].forEach((x, k) => el("circle", { cx: x, cy: top - 21, r: 3.6, class: `bubble-dot dot${k + 1}` }, p.badge));
    } else if (sleeping) {
      [0, 1].forEach((k) => { el("text", { x: 20 + k * 10, y: top - k * 12, class: `zz zz${k + 1}` }, p.badge).textContent = "z"; });
    } else if (POSE_ICON[pose] || extra) {
      const label = extra || POSE_ICON[pose];
      const wdt = label.length * 7.2 + 22;
      el("path", { d: `M32 ${top - 7} l-6 9 l13 -9 z`, class: "bubble" }, p.badge);
      el("rect", { x: 24, y: top - 32, width: wdt, height: 26, rx: 13, class: "bubble" }, p.badge);
      el("text", { x: 24 + wdt / 2, y: top - 14, "text-anchor": "middle", class: "bubble-text" }, p.badge).textContent = label;
    }
  }

  // Swarm marks (2026-12-13): a ring in the squad's color under each member; one pill for a fan-out run.
  function teamMark(p, w) {
    p.ring.setAttribute("display", w.swarm ? "inline" : "none");
    if (w.swarm) p.ring.setAttribute("class", `team-ring team-${w.swarm.color % 6}`);
    const f = w.fanout, key = f ? String(f.used || f.n) : "";
    if (key === p.fanKey) return;
    p.fanKey = key;
    p.fan.replaceChildren();
    if (!f) return;
    const text = `fanning out to ${key}`, wdt = text.length * 6.6 + 22;
    el("rect", { x: -wdt / 2, y: 6, width: wdt, height: 22, rx: 11, class: "fan-pill" }, p.fan);
    el("text", { x: 0, y: 21.5, "text-anchor": "middle", class: "fan-text" }, p.fan).textContent = text;
  }
  function setSaying(rid) {
    const p = people[rid];
    if (!p) return;
    p.say.replaceChildren();
    const s = sayings[rid];
    if (!s || s.until < Date.now()) return;
    const text = clip(s.text, 46);
    const wdt = Math.min(330, text.length * 6.4 + 24);
    const y = p.shown === "sleep" ? -110 : -196;
    el("rect", { x: -wdt / 2 + 3, y: y + 3, width: wdt, height: 30, rx: 10, fill: "oklch(0% 0 0 / 0.25)" }, p.say);
    el("rect", { x: -wdt / 2, y, width: wdt, height: 30, rx: 10, class: "say" }, p.say);
    el("path", { d: `M-6 ${y + 29} l6 9 l6 -9 z`, class: "say" }, p.say);
    el("text", { x: 0, y: y + 20, "text-anchor": "middle", class: "say-text" }, p.say).textContent = text;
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
        const v = Math.min(dist, 3.2);
        p.pos.x += (dx / dist) * v; p.pos.y += (dy / dist) * v;
        p.walkT += 0.3;
        if (!p.walking) { p.walking = true; setPose(p, "walking"); }
      } else if (p.walking) {
        p.walking = false; p.poseKey = ""; render();
      }
      const hop = moving ? -Math.abs(Math.sin(p.walkT)) * 4 : 0;
      p.g.setAttribute("transform", `translate(${p.pos.x.toFixed(1)} ${(p.pos.y + hop).toFixed(1)})`);
      p.flip.setAttribute("transform", moving && dx < 0 ? "scale(-1 1)" : "");
      if (sayings[rid] && sayings[rid].until < nowMs && p.say.firstChild) p.say.replaceChildren();
    }
    if (linksMoving()) drawLinks();
    requestAnimationFrame(step);
  }

  // ---------- render ----------
  const STATUS = { working: "Working", idle: "Napping", needs_ben: "Asks", waiting_slot: "Queued", held: "On hold" };
  const SHORT = { hq: "HQ", marketing: "Marketing", video: "Video", game: "Game", lab: "Lab", back: "Back office", rnd: "R&D" };
  const ORIGIN = { ben: "you", backlog: "backlog", trigger: "event", self: "self-started", proposal: "proposal",
    partner: "partner", project: "project" };
  const nameOf = (rid) => ((state.workers || []).find((w) => w.id === rid) || {}).name || rid;
  const workerOf = (rid) => (state.workers || []).find((w) => w.id === rid);
  const statusOf = (w) => (w.pose === "shift" && w.status !== "working" ? "working" : w.status);
  const desks = () => state.desks || 4;

  // One line saying what a worker is doing. Full text lives in the sheet.
  function doingLine(w) {
    if (w.perm_request) return `Wants ${w.perm_request.patterns.join(", ")}`;
    if (w.needs_ben) return w.needs_ben;
    if (w.status === "working") return w.task ? taskTitle(w.task) : w.label || "Working";
    if (w.pose === "shift") return (w.shift && w.shift.active && w.shift.active.title) || "Scheduled shift";
    if (w.status === "held") return `${w.inbox.length} waiting`;
    if (w.status === "waiting_slot") return "Next free desk";
    return w.last_result ? `Done ${ago(w.last_result.t)}` : "Ready";
  }

  // ---------- overview tab (Overview, overview.js): the default view; the floors stay one click away ----------
  const OVSEEN = "office.overviewSeen";
  const ovHost = $("overview");
  let ovSince = 0, ovSig = "";
  function ovSeen(set) {
    try { if (set) localStorage.setItem(OVSEEN, String(Date.now() / 1000)); return Number(localStorage.getItem(OVSEEN)) || 0; } catch (e) { return 0; }
  }
  function ovOpen(o) {
    const w = o && o.kind === "dog" && workerOf(o.id);
    if (o && o.kind === "inbox") openNeeds(o.key);
    else if (w && PHONE.matches && (w.perm_request || w.needs_ben)) openNeeds(needKey(w));
    else if (w) openDog(o.id);
  }
  function renderOverview() {
    const on = view === "overview";
    document.body.classList.toggle("ov-on", on);
    ovHost.hidden = !on;
    if (!on) return;
    const sig = JSON.stringify(Object.assign({}, state.overview || null, { t: 0 })) + ovSince + Math.floor(Date.now() / 60000);
    if (sig === ovSig) return;
    ovSig = sig;
    const faceOf = (rid, size) => { const w = workerOf(rid); return w ? portrait(w, size) : null; };
    Overview.render(ovHost, state.overview, { open: ovOpen, inbox: () => openNeeds(), since: ovSince, phone: PHONE.matches, face: faceOf,
      dog: () => dogPic(), app: OfficeApp.box, appOn: OfficeApp.mode() === "on" });
  }
  // One of the office's dogs, sitting: whoever needs Ben, or is at work, or the first on the list.
  function dogPic() {
    const w = state.workers.find((x) => x.perm_request || x.needs_ben) || state.workers.find((x) => x.status === "working") || state.workers[0];
    return w ? h("img", { src: `${ARTDIR}${breedOf(w)}-sit.webp`, alt: "", class: "app-dog" }) : null;
  }
  const tops1 = {};               // how far each tab was scrolled, so going back lands where it was left
  function homeEnter() {          // the blocks settle in once per visit, never on a live update
    ovHost.classList.add("enter");
    setTimeout(() => ovHost.classList.remove("enter"), 600);
  }
  function goOverview() {
    if (view === "overview") return;
    tops1[view] = scrollY;
    view = "overview";
    ovSince = ovSeen(); ovSig = "";
    history.replaceState(null, "", "#overview");
    render();
    scrollTo(0, tops1.overview || 0);
    homeEnter();
    $("announce").textContent = "Overview";
  }
  document.addEventListener("visibilitychange", () => {
    if (view !== "overview") return;
    if (document.hidden) ovSeen(true);          // leaving the page counts as looking
    else { ovSince = ovSeen(); ovSig = ""; if (state) renderOverview(); }
  });

  function render() {
    if (!state) return;
    if (state.rooms && !state.rooms.some((r) => r.id === room)) { room = "hq"; drawRoom(); }
    else if (!scene.named) drawRoom();   // the floor's sign needs its name from the first state
    renderChips();
    renderOverview();
    const ceo = inboxItems().length;
    document.title = ceo ? `(${ceo > 99 ? "99+" : ceo}) Office · Purplelink` : "Office · Purplelink";
    const badge = $("inbox-count");
    badge.textContent = ceo > 99 ? "99+" : String(ceo);
    badge.hidden = !ceo;
    $("btn-inbox").setAttribute("aria-label", ceo ? `Inbox, ${ceo} waiting` : "Inbox");
    permBadge();
    OfficeApp.badge(ceo);
    renderTabs();

    renderFloors();
    if (room === "hq") {
      const ben = people.ben || makePerson(BEN);
      ben.target = { x: CEO.cx, y: CEO.top + FEET + 8 };
      setPose(ben, ceo ? "reading" : "content", ceo ? String(ceo) : "");
    }
    drawStack(room === "hq" ? ceo : 0);

    let bed = 0;
    const here = state.workers.filter((w) => roomOf(w) === room);
    const lit = here.some((w) => w.status === "working" || w.status === "needs_ben" || w.pose === "shift");
    scene.dim.setAttribute("class", lit ? "dim" : "dim on");
    scene.desks.forEach((desk, i) => {
      const free = !here[i];
      desk.plate.setAttribute("display", free ? "none" : "inline");
      desk.add.setAttribute("display", free && i === here.length ? "inline" : "none");   // one "+" per floor
    });
    const help = new Set(Inbox.helpDesk(here, helpSeen()));
    let hn = 0;
    scene.help.setAttribute("display", help.size ? "inline" : "none");
    here.forEach((w, i) => {
      const p = people[w.id] || makePerson(w);
      const d = lay.desks[i % lay.desks.length];
      const atDesk = ["working", "needs_ben"].includes(w.status) || w.pose === "shift";
      const atHelp = !atDesk && help.has(w.id);
      const b = lay.beds[bed % lay.beds.length];
      if (!atDesk && !atHelp) bed++;
      p.target = atDesk ? { x: d.cx, y: d.top + FEET } : atHelp ? { x: lay.help.x + (hn++ - (help.size - 1) / 2) * 64, y: lay.help.y }
        : { x: b.x, y: b.y };
      if (!p.walking) setPose(p, atDesk ? (w.needs_ben ? "hand" : w.pose) : atHelp ? "hand" : "idle");
      teamMark(p, w);
      const desk = scene.desks[i % scene.desks.length];
      desk.name.textContent = w.name;
      const busy = w.status === "working" || w.pose === "shift";
      if (busy !== desk.busy) {
        desk.busy = busy;
        desk.bg.setAttribute("fill", busy ? "oklch(32% 0.07 250)" : "transparent");
        desk.lines.replaceChildren();
        if (busy) {
          desk.lines.setAttribute("class", "scroll");
          const cols = ["oklch(82% 0.13 150)", "oklch(82% 0.12 230)", "oklch(87% 0.12 85)", "oklch(80% 0.14 310)"];
          for (let k = 0; k < 9; k++)
            el("rect", { x: 7 + (k % 3) * 6, y: 7 + k * 7, width: 20 + ((k * 13) % 34), height: 3.2, rx: 1.6, fill: cols[k % 4] }, desk.lines);
        }
      }
    });
    drawNotes();
    drawLinks();
    renderRoster();
    if (sheet.kind) renderSheet();
  }

  function renderChips() {
    const at = state.workers.filter((w) => w.status === "working").length;
    const c = $("chip-desks");
    c.textContent = `${at}/${state.cap} desks`;
    c.className = "chip chip-desks" + (at ? " on" : "");
    c.title = `${at} of ${state.cap} desks at work`;
    c.setAttribute("aria-label", c.title);
    const u = state.usage || {}, g = state.gate || {}, chip = $("chip-usage");
    chip.hidden = !state.usage;
    if (state.usage) {
      const known = u.pct !== null && u.pct !== undefined;
      const p = u.pace, day = p ? new Date(p.reset * 1000).toLocaleDateString([], { weekday: "short" }) : "";
      const narrow = window.matchMedia("(max-width: 600px)").matches;   // the full line on a phone would crowd the bar
      chip.textContent = !known ? "? plan" : !p ? `${Math.round(u.pct)}% plan`
        : narrow ? `${Math.round(u.pct)}% · today ${p.budget.toFixed(1)}%`
        : `${Math.round(u.pct)}% of week · resets ${day} · today's budget ${p.budget.toFixed(1)}%`;
      chip.className = "chip chip-usage " + (g.open ? "ok" : known ? "warn" : "bad");
      chip.title = (known ? `${Math.round(u.pct)}% of the weekly plan used. ` : "Plan usage unknown. ")
        + (p ? `Today ${p.used.toFixed(1)}% used of a ${p.budget.toFixed(1)}% budget. ` : "")
        + (g.open ? `Backlogs and self-start run until ${u.limit}%.` : `Backlogs and self-start stopped: ${g.why}.`)
        + " Your own tasks always run.";
      chip.setAttribute("aria-label", chip.title);
    }
    $("chip-paused").hidden = !state.paused;
    $("chip-update").hidden = !state.draining;
    const live = (state.swarms || []).filter(Swarm.active);
    const sb = $("btn-swarm");
    sb.hidden = !live.length;
    if (live.length) {
      const s0 = live.find((x) => x.state === "plan_ready") || live[0];
      sb.textContent = `${Swarm.LABEL[s0.shape]} ${Swarm.SHORT[s0.state]}` + (live.length > 1 ? ` +${live.length - 1}` : "");
      sb.setAttribute("aria-label", `${Swarm.LABEL[s0.shape]}: ${Swarm.STATE[s0.state]}. Open it`);
      sb.className = "chip chip-swarm" + (s0.state === "plan_ready" ? " chip-warn" : "");
      sb.dataset.id = s0.id;
    }
    // sign-in guard (2026-12-13): one red banner while the CLI has no claude.ai login; nothing starts until it is back
    const so = $("banner-signout");
    // out of plan usage (2026-12-13): the same red banner, with the account and when it resets
    const ban = state.out_of_usage || state.signed_out;
    if (so) { so.hidden = !ban; so.textContent = ban ? String(ban.text || "Office signed out") : ""; }
    const ac = $("acct");
    if (ac) { ac.hidden = !state.account; ac.textContent = state.account ? `Workers run as ${state.account}` : ""; }
  }

  function portrait(w, size) {
    return h("img", { src: `${ARTDIR}portrait-${breedOf(w)}.webp`, width: size, height: size, alt: "", class: "portrait" });
  }
  function chip(w) {
    const s = statusOf(w);
    return h("span", { class: `st st-${s}` }, STATUS[s] || s);
  }

  function renderRoster() {
    const ul = $("roster");
    const here = state.workers.filter((w) => roomOf(w) === room);
    const sig = room + here.map((w) => w.id + statusOf(w) + doingLine(w) + w.name).join("|") + here.length;
    if (ul.dataset.sig === sig) return;
    ul.dataset.sig = sig;
    const rows = here.map((w) => h("li", {},
      h("button", { type: "button", class: "row-btn", on: { click: () => { panTo(w.id); openDog(w.id); } } },
        portrait(w, 44),
        h("span", { class: "who" }, h("strong", {}, w.name), h("span", { class: "doing" }, clip(doingLine(w), 28))),
        chip(w))));
    if (here.length < desks())
      rows.push(h("li", {}, h("button", { type: "button", class: "row-btn row-add", on: { click: () => openAdd("worker", room) } },
        h("span", { class: "plus", "aria-hidden": "true" }, "+"), h("span", { class: "who" }, h("strong", {}, "Add a worker")))));
    ul.replaceChildren(...rows);
  }

  // On a phone the scene is wider than the screen: bring a dog into view when its row is tapped.
  function panTo(rid) {
    const st = $("stage"), p = people[rid];
    if (!p || st.scrollWidth <= st.clientWidth) return;
    const x = (p.target || p.pos || { x: 0 }).x * (svg.clientWidth / 1200);
    st.scrollTo({ left: Math.max(0, x - st.clientWidth / 2), behavior: REDUCED ? "auto" : "smooth" });
  }

  // ---------- floors: the dock ----------
  function renderFloors() {
    const nav = $("floors");
    const items = (state.rooms || []).map((r) => {
      const ws = state.workers.filter((w) => roomOf(w) === r.id);
      const busy = ws.filter((w) => w.status === "working" || w.pose === "shift").length;
      const asks = ws.filter((w) => w.needs_ben).length + ws.reduce((n, w) => n + w.queue.length, 0)
        + (r.id === "hq" ? state.unassigned_queue.length : 0);
      const linked = liveLinks().some((x) => {
        const f = workerOf(x.from), t = workerOf(x.to);
        return f && t && roomOf(f) !== roomOf(t) && [roomOf(f), roomOf(t)].includes(r.id);
      });
      return { r, n: ws.length, busy, asks, linked };
    });
    const need = Overview.needCount(state.overview);
    const sig = view + room + need + items.map((x) => `${x.r.id}${x.r.name}${x.busy}${x.asks}${x.linked}`).join();
    if (nav.dataset.sig === sig) return;
    nav.dataset.sig = sig;
    const tab = h("div", { role: "listitem" }, h("button", {
      type: "button", class: `floor floor-overview${view === "overview" ? " here" : ""}`, "aria-current": view === "overview" ? "page" : null,
      "aria-label": need ? `Overview, ${need} waiting for you` : "Overview", on: { click: goOverview } },
      h("span", { class: "floor-name" }, "Overview"),
      need ? h("span", { class: "badge", "aria-hidden": "true" }, String(need)) : null));
    nav.replaceChildren(tab, ...items.map(({ r, n, busy, asks, linked }) => {
      const label = [r.name, busy ? `${busy} at work` : n ? "" : "empty", asks ? `${asks} waiting for you` : ""].filter(Boolean).join(", ");
      return h("div", { role: "listitem" }, h("button", {
        type: "button", class: `floor${view === "floor" && r.id === room ? " here" : ""}${busy ? " lit" : ""}${linked ? " linked" : ""}`,
        "aria-current": view === "floor" && r.id === room ? "page" : null, "aria-label": label, on: { click: () => goFloor(r.id) } },
        h("span", { class: "floor-dot", "aria-hidden": "true" }),
        h("span", { class: "floor-name" }, SHORT[r.id] || r.name),
        asks ? h("span", { class: "badge", "aria-hidden": "true" }, String(asks)) : null));
    }));
    const here = nav.querySelector(".here");
    if (here && nav.scrollWidth > nav.clientWidth) here.scrollIntoView({ block: "nearest", inline: "nearest" });
  }

  function goFloor(id) {
    if (id === room && view === "floor") return;
    if (view === "overview") ovSeen(true);       // leaving the overview counts as looking
    const back = view === "overview" && id === room;
    tops1[view] = scrollY;
    view = "floor";
    room = id;
    history.replaceState(null, "", `#${id}`);
    drawRoom();
    $("roster").dataset.sig = "";
    $("stage").scrollLeft = 0;
    render();
    if (PHONE.matches) scrollTo(0, back ? tops1.floor || 0 : 0);
    $("announce").textContent = roomName(id);
  }

  // ---------- the tab bar on a phone: Home, Decide, Team, Chats ----------
  // It is drawn twice: once on the page and once inside the sheet, because an open dialog covers everything else.
  const TABS = [
    ["home", "Home", "M4 11.5L12 5l8 6.5V19a1 1 0 0 1-1 1h-4.5v-5h-5v5H5a1 1 0 0 1-1-1z"],
    ["decide", "Decide", "M8 4h10a2 2 0 0 1 2 2v10M4 9.5A1.5 1.5 0 0 1 5.5 8h9A1.5 1.5 0 0 1 16 9.5v9a1.5 1.5 0 0 1-1.5 1.5h-9A1.5 1.5 0 0 1 4 18.5z M7 14l2.2 2.2L13 12"],
    ["team", "Team", "M9 11a3.2 3.2 0 1 0 0-6.4a3.2 3.2 0 1 0 0 6.4z M3 19.5c.4-3.3 2.8-5.3 6-5.3s5.6 2 6 5.3 M16 5a3 3 0 0 1 0 5.8 M17.5 14.5c2 .6 3.2 2.3 3.5 5"],
    ["chats", "Chats", "M5 5h14a1.5 1.5 0 0 1 1.5 1.5v8A1.5 1.5 0 0 1 19 16h-7l-4.5 3.8V16H5a1.5 1.5 0 0 1-1.5-1.5v-8A1.5 1.5 0 0 1 5 5z"],
  ];
  const chatsNow = { open: false, unread: 0 };
  const tabNow = () => (chatsNow.open ? "chats" : sheet.kind === "deck" ? "decide" : view === "overview" ? "home" : "team");
  function goTab(t) {
    if (chatsNow.open) { if (t !== "chats") OfficeChats.close(() => goTab(t)); return; }
    if (t === "decide") { if (sheet.kind !== "deck") openNeeds(); return; }
    sheet.back = null;                       // the tab is where the focus goes, not what opened the sheet
    closeSheet();
    if (t === "chats") OfficeChats.open("chats");
    else if (t === tabNow()) scrollTo({ top: 0, behavior: calm() ? "auto" : "smooth" });
    else if (t === "home") goOverview();
    else goFloor(room);
  }
  function renderTabs() {
    const at = tabNow(), n = { decide: state ? inboxItems().length : 0, chats: chatsNow.unread };
    const sig = at + JSON.stringify(n);
    for (const nav of [$("tabs"), $("sheet-tabs")]) {
      if (nav.dataset.sig === sig) continue;
      const had = nav.contains(document.activeElement) ? document.activeElement.dataset.tab : null;
      nav.dataset.sig = sig;
      nav.replaceChildren(...TABS.map(([id, label, d]) => h("button", { type: "button", class: "tab", "data-tab": id, "aria-current": id === at ? "page" : null,
        "aria-label": n[id] ? `${label}, ${n[id]} ${id === "chats" ? "unread" : "waiting"}` : null, on: { click: () => goTab(id) } },
        h("span", { class: "tab-ico" }, svgIcon(d), n[id] ? h("span", { class: "badge", "aria-hidden": "true" }, n[id] > 99 ? "99+" : String(n[id])) : null),
        h("span", { class: "tab-name" }, label))));
      if (had) nav.querySelector(`[data-tab="${had}"]`).focus({ preventScroll: true });
    }
  }
  window.addEventListener("office-chats", (e) => {
    chatsNow.open = e.detail.open;
    if (e.detail.unread !== undefined) chatsNow.unread = e.detail.unread;
    renderTabs();
  });

  // ---------- partner threads ----------
  // An ASK or HANDOFF between two workers is a dashed line between the two dogs. When the other dog is on another
  // floor, the line runs up to the elevator bar with a tag naming that floor; clicking the tag goes there.
  const LINK_WORD = { ask: "asks", handoff: "hands to" };
  const LINK_STATE = { waiting: "waiting", working: "on it", answered: "answered", done: "done" };
  const liveLinks = () => ((state && state.links) || []).filter((x) => x.state !== "refused");
  function linksMoving() {
    return liveLinks().some((x) => (people[x.from] && people[x.from].walking) || (people[x.to] && people[x.to].walking));
  }
  function headOf(rid) {
    const p = people[rid];
    const at = p && (p.pos || p.target);
    if (!at) return null;
    return { x: at.x, y: at.y - (p.shown === "sleep" ? 60 : 150) };   // just above the head
  }
  function drawLinks() {
    const g = L.links;
    if (!g || !state) return;
    g.replaceChildren();
    const byId = Object.fromEntries(state.workers.map((w) => [w.id, w]));
    for (const x of liveLinks()) {
      const a = byId[x.from], b = byId[x.to];
      if (!a || !b) continue;
      const aHere = roomOf(a) === room, bHere = roomOf(b) === room;
      if (!aHere && !bHere) continue;
      const cls = `link link-${x.kind} link-${x.state}`;
      const label = `${a.name} ${LINK_WORD[x.kind] || x.kind} ${b.name} · ${LINK_STATE[x.state] || x.state}`;
      if (aHere && bHere) {
        const p = headOf(a.id), q = headOf(b.id);
        if (!p || !q) continue;
        const mx = (p.x + q.x) / 2, my = Math.min(p.y, q.y) - 60;
        el("path", { d: `M${p.x} ${p.y} Q${mx} ${my} ${q.x} ${q.y}`, class: cls }, g);
        tag(g, mx, my + 26, label, null);
      } else {
        const here = aHere ? a : b, other = aHere ? b : a;
        const p = headOf(here.id);
        if (!p) continue;
        el("path", { d: `M${p.x} ${p.y} C${p.x} ${p.y - 90} ${p.x + 40} 40 ${p.x + 60} 8`, class: cls }, g);
        tag(g, p.x + 60, 30, `${label} · ${roomName(roomOf(other))}`, roomOf(other));
      }
    }
  }
  function tag(g, x, y, text, floor) {
    const t = clip(text, 52), wdt = t.length * 6.6 + 22;
    const left = Math.max(4, Math.min(1196 - wdt, x - wdt / 2));
    const grp = el("g", floor ? { class: "link-tag go", tabindex: 0, role: "button", "aria-label": `Go to ${roomName(floor)}` } : { class: "link-tag" }, g);
    el("rect", { x: left, y: y - 15, width: wdt, height: 24, rx: 12 }, grp);
    el("text", { x: left + wdt / 2, y: y + 2, "text-anchor": "middle" }, grp).textContent = t;
    if (floor) {
      grp.addEventListener("click", () => goFloor(floor));
      grp.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); goFloor(floor); } });
    }
  }

  function drawStack(n) {
    const g = scene.paperStack;
    g.replaceChildren();
    for (let k = 0; k < Math.min(n, 6); k++)
      el("rect", { x: 930 + (k % 2) * 2, y: 210 - k * 3.5, width: 52, height: 4, rx: 1, fill: "oklch(97% 0.01 85)",
        stroke: "oklch(78% 0.01 85)", "stroke-width": 0.6 }, g);
    scene.ceoBadge.replaceChildren();   // the count rides on Ben's bubble and the inbox badge
  }

  function drawNotes() {
    const g = scene.notes;
    g.replaceChildren();
    const counts = [];
    for (const w of state.workers) if (roomOf(w) === room && w.queue.length) counts.push([w.name, w.queue.length]);
    if (room === "hq" && state.unassigned_queue.length) counts.push(["No owner", state.unassigned_queue.length]);
    const colors = ["oklch(90% 0.1 95)", "oklch(88% 0.07 150)", "oklch(88% 0.06 230)", "oklch(88% 0.07 20)", "oklch(89% 0.06 310)"];
    counts.slice(0, 6).forEach(([name, n], i) => {
      const x = lay.board.x + 6 + (i % 3) * 39, y = lay.board.y + 21 + Math.floor(i / 3) * 31;
      el("rect", { x, y, width: 35, height: 28, rx: 2, fill: colors[i % colors.length], transform: `rotate(${i % 2 ? 3 : -3} ${x + 17} ${y + 14})` }, g);
      el("circle", { cx: x + 17.5, cy: y + 3, r: 2.4, fill: "oklch(58% 0.18 25)" }, g);
      el("text", { x: x + 17.5, y: y + 17, "text-anchor": "middle", class: "note-count" }, g).textContent = n;
      el("text", { x: x + 17.5, y: y + 25, "text-anchor": "middle", class: "note-text" }, g).textContent = clip(name, 8);
    });
  }
  // ---------- sheets: one dialog, a bottom sheet on a phone and a side panel on a desktop ----------
  const dlg = $("sheet");
  const sheet = { kind: null, arg: null, tab: null, open: new Set(), compose: false, back: null, sig: "" };
  let grow = null;          // /api/grow: floors with free desks, the kit, skills
  let pending = null;       // a worker or floor just made: open it when the state shows it

  function openSheet(kind, arg, tab) {
    if (!dlg.open) sheet.back = document.activeElement;
    Object.assign(sheet, { kind, arg, tab: tab || null, compose: false, sig: "" });
    sheet.open.clear();
    $("sheet-body").replaceChildren();
    renderSheet();
    if (!dlg.open) dlg.showModal();
    if (kind === "deck") $("sheet-body").focus({ preventScroll: true });      // the card, not the first button in the bar
    document.documentElement.classList.add("locked");
    $("sheet-body").scrollTop = 0;
    renderTabs();
  }
  function closeSheet() { if (dlg.open) dlg.close(); }
  dlg.addEventListener("close", () => {
    flushUndo();          // leaving the inbox is the next action: a waiting approval goes through now
    sheet.kind = null; sheet.confirm = null; sheet.reject = null;
    document.documentElement.classList.remove("locked");
    if (sheet.back && sheet.back.isConnected) sheet.back.focus({ preventScroll: true });
    renderTabs();
  });
  dlg.addEventListener("click", (e) => { if (e.target === dlg) closeSheet(); });   // the backdrop

  const HELP = "office.helpSeen";
  function helpSeen() {
    try { return JSON.parse(localStorage.getItem(HELP) || "{}"); } catch (e) { return {}; }
  }
  function openDog(rid) {
    const w = workerOf(rid);
    if (w && Inbox.failed(w)) {      // seen: the dog leaves the help desk
      const s = helpSeen();
      s[rid] = (w.last_result || {}).t || w.error;
      try { localStorage.setItem(HELP, JSON.stringify(s)); } catch (e) { /* no memory */ }
      render();                      // the dog walks back from the help desk now, not at the next update
    }
    openSheet("dog", rid);
    const body = $("sheet-body");
    const first = body.querySelector(".card-ask .rec") || body.querySelector(".card-ask button, .card-ask textarea, .card-ask input")
      || body.querySelector("button");
    if (first) first.focus({ preventScroll: true });
    loadEvents(rid).then(() => { sheet.sig = ""; renderSheet(); }); }
  function openIdea() {
    sheet.removed = new Set();
    openSheet("idea", null, null);
    const t = $("sheet-body").querySelector("textarea");
    if (t) t.focus({ preventScroll: true });
  }
  function openInbox(key) {
    openSheet("inbox", null, null);
    if (key && rowItems.has(key)) { sheet.open.add(key); sheet.sig = ""; renderSheet(); }   // the row he tapped, opened
    const body = $("sheet-body");
    const at = key && [...body.querySelectorAll(".irow")].find((x) => x.dataset.row === key);
    const r = at || body.querySelector(".irow");
    if (r) r.focus({ preventScroll: true });
    if (at) at.scrollIntoView({ block: "start" });
  }
  // What needs Ben: one card at a time below the desktop width, the list from there up. Nothing waiting: the list,
  // which also holds the history.
  const PHONE = window.matchMedia("(max-width: 1023px)");
  const needKey = (w) => (w.perm_request ? `perm-${w.id}-${w.perm_request.id}` : `ask-${w.id}`);
  function openNeeds(key) {
    if (PHONE.matches && (deckItems(null).length || !key)) openDeck(key);
    else openInbox(key);
  }
  PHONE.addEventListener("change", () => { ovSig = ""; render(); });
  function openAdd(tab, floor) {
    grow = null;   // floors and desks change: never fill the form from an old answer
    openSheet("add", floor || room, tab || "worker");
    api("GET", "/api/grow").then((g) => { grow = g; sheet.sig = ""; renderSheet(); }).catch((e) => say(e.message));
  }

  function head(pic, title, sub, extra) {
    const close = h("button", { class: "icon-btn", type: "button", "aria-label": "Close", on: { click: closeSheet } },
      svgIcon("M6 6l12 12M18 6L6 18"));
    $("sheet-head").replaceChildren(pic || h("span"), h("div", { class: "head-who" },
      h("h2", { id: "sheet-title" }, title), sub ? h("p", { class: "head-sub" }, ...[].concat(sub)) : null), extra || h("span"), close);
  }
  function svgIcon(d) {
    const s = document.createElementNS(NS, "svg");
    s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("class", "ico"); s.setAttribute("aria-hidden", "true");
    const p = document.createElementNS(NS, "path"); p.setAttribute("d", d); s.appendChild(p);
    return s;
  }

  // The sheet rebuilds when its data changes. Typed text, focus, open sections and the scroll position survive.
  function renderSheet() {
    if (!sheet.kind || !state) return;
    const body = $("sheet-body");
    if (sheet.kind === "deck" && sheet.dk.drag) { sheet.dk.late = true; return; }   // never swap a card under a finger
    const sig = sheet.kind + JSON.stringify(sheetData()) + sheet.tab + sheet.compose + [...sheet.open].join() + (grow ? 1 : 0);
    if (sig === sheet.sig) return;
    sheet.sig = sig;
    const vals = {}, opened = {};
    let focus = null;
    for (const n of body.querySelectorAll("[data-keep]")) {
      if (n.tagName === "DETAILS") opened[n.dataset.keep] = n.open;
      else if (n.type === "checkbox" || n.type === "radio") vals[n.dataset.keep] = n.checked;
      else vals[n.dataset.keep] = n.value;
      if (document.activeElement === n) focus = n.dataset.keep;
    }
    const act0 = document.activeElement;
    const rowFocus = act0 && act0.classList && act0.classList.contains("irow") && body.contains(act0) ? act0.dataset.row : null;
    const btns0 = [...body.querySelectorAll("button")];
    const btnFocus = act0 && act0.tagName === "BUTTON" && body.contains(act0) ? [btns0.indexOf(act0), act0.textContent] : null;
    const top = body.scrollTop;
    const logEl = body.querySelector(".log");
    const logBottom = !logEl || logEl.scrollTop + logEl.clientHeight >= logEl.scrollHeight - 30;
    const kids = sheet.kind === "dog" ? dogSheet() : sheet.kind === "inbox" ? inboxSheet() : sheet.kind === "perms" ? permsSheet()
      : sheet.kind === "deck" ? deckSheet()
      : sheet.kind === "log" ? logSheet() : sheet.kind === "swarm" ? swarmSheet()
      : sheet.kind === "idea" ? ideaSheet() : addSheet();
    if (!kids) return;
    dlg.dataset.kind = sheet.kind;
    body.replaceChildren(...kids.flat().filter(Boolean));
    for (const n of body.querySelectorAll("[data-keep]")) {
      const k = n.dataset.keep;
      if (n.tagName === "DETAILS") { if (k in opened) n.open = opened[k]; }
      else if (k in vals) { if (n.type === "checkbox" || n.type === "radio") n.checked = vals[k]; else n.value = vals[k]; n.dispatchEvent(new Event("restored")); }
      if (focus === k) { n.focus({ preventScroll: true }); if (n.setSelectionRange && n.value !== undefined) try { n.setSelectionRange(n.value.length, n.value.length); } catch (e) { /* not a text field */ } }
    }
    body.scrollTop = top;
    if (btnFocus && !focus && !focusKey) {
      const b = body.querySelectorAll("button")[btnFocus[0]];
      if (b && b.textContent === btnFocus[1]) b.focus({ preventScroll: true });
    }
    const want = focusKey || (!focus && rowFocus);
    if (want) {
      const r = [...body.querySelectorAll(".irow")].find((x) => x.dataset.row === want) || (focusKey ? body.querySelector(".irow") : null);
      if (r) r.focus({ preventScroll: false });
      focusKey = null;
    }
    if (sheet.kind === "deck") deckDrawn();
    const newLog = body.querySelector(".log");
    if (newLog && logBottom) newLog.scrollTop = newLog.scrollHeight;
  }
  function sheetData() {
    if (sheet.kind === "dog") { const w = workerOf(sheet.arg); return [w, (events[sheet.arg] || []).length]; }
    if (sheet.kind === "inbox") return [state.workers.map((w) => [w.needs_ben, w.recommend, w.ask_ctx, w.perm_request, w.queue]), state.done, state.proposals,
      state.jobs, state.unassigned_queue, state.digest && state.digest.t, state.gate];
    if (sheet.kind === "perms") { permBadge(); return [permQueue().map((c) => c.key), [...gone].filter((k) => k.startsWith("pq:")), sheet.pq]; }
    if (sheet.kind === "deck") {
      const q = deckItems(sheet.dk), i = q[0];
      return [q.map((x) => x.key), i && [i.line, i.say, i.runBy, i.q, i.d, i.p, i.type === "ask" && [i.w.ask_ctx, i.w.ask_cmds]]];
    }
    if (sheet.kind === "log") return [hoursList.length, hoursList[0] && hoursList[0].key, sheet.logSeen];
    if (sheet.kind === "swarm") return [(state.swarms || []).find((x) => x.id === sheet.arg), state.workers.map((w) => w.status)];
    if (sheet.kind === "idea") return [state.ideas, state.router_busy, inboxItems().length, [...(sheet.removed || [])], sheet.routing];
    return [state.rooms];
  }

  function say(text) { $("announce").textContent = text; }
  function out() { return h("p", { class: "out", role: "status" }); }
  function btn(label, cls, onClick, extra) {
    const b = h("button", { class: `btn ${cls || ""}`, type: "button", ...(extra || {}) }, label);
    b.addEventListener("click", onClick);
    return b;
  }
  // Images pasted, dropped or picked into a message box: uploaded to the office, then named in the text, so the
  // worker opens the file with Read. The thumbnails are drawn from the text, so they survive a redraw of the sheet.
  const IMG_TYPES = /^image\/(png|jpeg|gif|webp)$/;
  const IMG_REF = /\/uploads\/(\d{8}-\d{6}-[0-9a-f]{8}\.(?:png|jpg|gif|webp))\]/g;
  function imageBox(ta, o) {
    const strip = h("div", { class: "thumbs" });
    const sync = () => strip.replaceChildren(...[...ta.value.matchAll(IMG_REF)].map((m) =>
      h("img", { src: OfficeLive.url(`/api/upload/${m[1]}`), alt: "Attached image", loading: "lazy" })));
    const add = async (files) => {
      for (const f of files) {
        if (!IMG_TYPES.test(f.type)) { if (o) o.textContent = "Only PNG, JPEG, GIF or WebP images"; continue; }
        if (o) o.textContent = "Attaching image…";
        try {
          const r = await OfficeLive.call("/api/upload", { method: "POST", headers: { "Content-Type": f.type }, body: f });
          const d = await r.json().catch(() => ({}));
          if (!r.ok) throw new Error(d.error || r.statusText);
          ta.value = `${ta.value.replace(/\s+$/, "")}\n[Image attached, open it with Read: ${d.path}]`.replace(/^\n/, "");
          sync();
          if (o) o.textContent = "Image attached";
        } catch (e) { if (o) o.textContent = `Image not attached: ${e.message}`; }
      }
    };
    const imgs = (list) => [...(list || [])].filter((f) => f.type.startsWith("image/"));
    ta.addEventListener("paste", (e) => { const f = imgs(e.clipboardData && e.clipboardData.files); if (f.length) { e.preventDefault(); add(f); } });
    ta.addEventListener("dragover", (e) => { if (e.dataTransfer && [...e.dataTransfer.types].includes("Files")) e.preventDefault(); });
    ta.addEventListener("drop", (e) => { const f = imgs(e.dataTransfer && e.dataTransfer.files); if (f.length) { e.preventDefault(); add(f); } });
    ta.addEventListener("input", sync);
    ta.addEventListener("restored", sync);
    const file = h("input", { type: "file", accept: "image/png,image/jpeg,image/gif,image/webp", multiple: "", hidden: "" });
    file.addEventListener("change", () => { add([...file.files]); file.value = ""; });
    return { strip, file, pick: btn("Add image", "", () => file.click()) };
  }
  // Runs a call with the button disabled; errors land in the out line.
  function act(b, o, fn) {
    return async () => {
      b.disabled = true;
      try { const r = await fn(); if (o) o.textContent = (r && (r.status || r.output)) || ""; }
      catch (e) { if (o) o.textContent = e.message; b.disabled = false; return; }
      b.disabled = false;
    };
  }
  function section(key, title, count, ...kids) {
    return h("details", { class: "sec", "data-keep": key },
      h("summary", {}, h("span", {}, title), count !== null && count !== undefined ? h("span", { class: "count" }, String(count)) : null),
      h("div", { class: "sec-body" }, ...kids));
  }

  // ---------- the dog sheet ----------
  function dogSheet() {
    const w = workerOf(sheet.arg);
    if (!w) { closeSheet(); return null; }
    head(portrait(w, 56), w.name, [w.title, " ", chip(w)]);
    const o = out();
    const kids = [w.perm_request || w.needs_ben ? null : h("p", { class: "now" }, clip(w.status === "working" && w.task ? w.task : doingLine(w), 160))];
    const ap0 = (w.auto_perms || [])[0];
    if (ap0 && Date.now() / 1000 - ap0.t < 86400)     // what the office allowed by itself, newest first
      kids.push(h("p", { class: "muted small auto-line" }, `Auto-approved ${ap0.pattern} ${ap0.scope === "always" ? "for good" : "for one task"}`
        + ((w.auto_perms || []).length > 1 ? ` · ${w.auto_perms.length - 1} more` : ""), h("span", { class: "sr-only" }, `. ${ap0.why}`)));
    if (w.perm_request) kids.push(permCard(w));
    else if (w.needs_ben) {
      const ta = h("textarea", { rows: 2, "data-keep": `reply-${w.id}`, "aria-label": `Answer ${w.name}` });
      const send = btn("Send", "btn-primary", () => {});
      const go = act(send, o, async () => {
        if (!ta.value.trim()) return null;
        const d = await api("POST", "/api/message", { role: w.id, text: ta.value });
        ta.value = "";
        return { status: d.delivered === "now" ? "Sent" : "Queued as the next task" };
      });
      send.addEventListener("click", go);
      const im = imageBox(ta, o);
      kids.push(h("div", { class: "card card-ask" }, h("p", {}, w.needs_ben), askContext(w, ta), suggestBox(ta, w.recommend || "", go),
        im.strip, h("div", { class: "acts" }, send, im.pick), im.file));
    }
    for (const q of w.queue) kids.push(queueCard(q));

    const msg = h("textarea", { "data-keep": `msg-${w.id}`, rows: 3, "aria-label": `Message ${w.name}`,
      placeholder: w.status === "working" ? "Steer now" : "Next task" });
    const pick = w.status === "working" || w.swarm ? null : swarmPicker(`dog-${w.id}`);
    const sv = pick && pick.get();
    const send = btn(sv ? `Start ${Swarm.LABEL[sv.shape].toLowerCase()}` : w.status === "working" ? "Send now" : "Send", "btn-primary", () => {});
    send.addEventListener("click", act(send, o, async () => {
      if (!msg.value.trim()) return null;
      const v = pick && pick.get();     // read now: the item count may have changed since this was drawn
      if (v) {
        await startSwarm(`dog-${w.id}`, w.id, msg.value, v);
        msg.value = ""; sheet.compose = false;
        return { status: "Swarm started" };
      }
      const d = await api("POST", "/api/message", { role: w.id, text: msg.value });
      msg.value = ""; sheet.compose = false; sheet.sig = "";
      setTimeout(renderSheet);
      return { status: d.delivered === "now" ? "Sent" : "Queued as the next task" };
    }));
    kids.push(h("div", { class: "grid" },
      btn("Message", "btn-big btn-primary span2", () => compose(w), { "aria-expanded": String(sheet.compose) }),
      btn(w.held ? "Release" : "Hold", "btn-big", () => api("POST", "/api/hold", { role: w.id, on: !w.held }).catch((e) => (o.textContent = e.message))),
      w.status === "working" ? btn("Stop", "btn-big btn-danger", () => {
        if (window.confirm(`Stop ${w.name} now?`)) api("POST", "/api/stop", { role: w.id }).catch((e) => (o.textContent = e.message));
      }) : null,
      btn(`Permissions`, "btn-big", () => { const d = $("sheet-body").querySelector('[data-keep="perm"]'); if (d) { d.open = true; d.scrollIntoView({ block: "start", behavior: REDUCED ? "auto" : "smooth" }); } })));
    const im = imageBox(msg, o);
    kids.push(h("div", { class: "composer", hidden: sheet.compose ? null : "" }, msg, im.strip, pick ? pick.node : null,
      h("div", { class: "acts" }, send, im.pick), im.file), o);
    if (w.swarm) kids.splice(1, 0, h("button", { class: `card swarm-link team-edge-${w.swarm.color % 6}`, type: "button",
      on: { click: () => openSwarm(w.swarm.id) } }, w.swarm.lead ? "Leading a swarm" : "In a swarm", h("small", {}, " · open")));

    const evs = (events[w.id] || []).slice(-60);
    kids.push(
      backlogSection(w),
      section("log", "Activity", evs.length || null, evs.length
        ? h("ul", { class: "log", "aria-live": "off" }, ...evs.map((e) => h("li", {},
          h("span", { class: `k k-${e.kind}` }, e.kind === "tool" ? e.tool || "tool" : e.kind), clip(e.text, 300))))
        : h("p", { class: "muted" }, "Quiet so far.")),
      w.last_result ? section("result", `Last result · ${ago(w.last_result.t)}`, null, h("div", { class: "text" }, plain(w.last_result.text, 3000))) : null,
      permSection(w),
      skillSection(w),
      (w.partners || []).length ? section("partners", "Partners", w.partners.length, h("p", {}, w.partners.map(nameOf).join(", "))) : null,
      section("about", "About", null,
        h("p", { class: "muted" }, `${BREED_LABEL[w.breed] || "Golden Retriever"}, ${OUTFIT_LABEL[w.outfit] || "sweater"}.`),
        w.persona ? h("p", {}, w.persona) : null,
        h("p", { class: "muted" }, `${roomName(roomOf(w))} · ${w.model} · ${w.runs} runs`),
        w.retirable ? h("div", { class: "acts" }, retireBtn(w)) : null),
    );
    return kids;
  }

  function compose(w) {
    sheet.compose = true;
    const box = $("sheet-body").querySelector(".composer");
    if (box) { box.hidden = false; const ta = box.querySelector("textarea"); ta.focus(); ta.scrollIntoView({ block: "nearest" }); }
    sheet.sig = "";
  }

  function retireBtn(w) {
    const o = out();
    const b = btn("Retire", "btn-danger", () => {});
    b.addEventListener("click", () => {
      if (!window.confirm(`Retire ${w.name}? The desk frees up; the role file moves to roles/_retired.`)) return;
      act(b, o, async () => { await api("POST", "/api/create/retire", { role: w.id }); closeSheet(); return null; })();
    });
    return h("span", {}, b, o);
  }

  function backlogSection(w) {
    const o = out();
    const items = w.backlog || [];
    const call = (path, body) => api("POST", path, body).then(() => (o.textContent = "")).catch((e) => (o.textContent = e.message));
    const input = h("input", { type: "text", "data-keep": `bl-${w.id}`, "aria-label": `Add to ${w.name}'s backlog`, placeholder: "New task", autocomplete: "off" });
    const add = btn("Add", "", () => {});
    add.addEventListener("click", act(add, o, async () => {
      if (!input.value.trim()) return null;
      await api("POST", "/api/backlog/add", { role: w.id, task: input.value });
      input.value = "";
      return null;
    }));
    const cool = w.cooldown_until ? h("p", { class: "muted" }, `Cooling down until ${new Date(w.cooldown_until * 1000)
      .toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}: its last run ended at once or was blocked. Your messages still run.`) : null;
    return section("backlog", "Backlog", items.length, cool,
      items.length ? h("ol", { class: "list" }, ...items.map((it, i) => h("li", {},
        h("span", { class: "list-text" }, clip(it.text, 140),
          it.waits && !it.ready ? h("span", { class: "wait-note" }, `Waiting for: ${clip(it.waits, 90)}`) : null),
        h("span", { class: "list-acts" },
          h("button", { class: "icon-btn", type: "button", "aria-label": `Move up: ${clip(it.text, 40)}`, disabled: i === 0 ? "" : null,
            on: { click: () => call("/api/backlog/move", { role: w.id, id: it.id, to: "up" }) } }, svgIcon("M6 15l6-6 6 6")),
          h("button", { class: "icon-btn", type: "button", "aria-label": `Remove: ${clip(it.text, 40)}`,
            on: { click: () => call("/api/backlog/remove", { role: w.id, id: it.id }) } }, svgIcon("M6 6l12 12M18 6L6 18"))))))
        : h("p", { class: "muted" }, "Empty."),
      h("div", { class: "inline" }, input, add), o);
  }

  // Grants: the server says when a pattern is wide; then Ben confirms a second time here.
  async function permCall(action, w, pattern, o) {
    const send = (confirm) => api("POST", `/api/perm/${action}`, { role: w.id, pattern, confirm });
    try { await send(false); o.textContent = ""; }
    catch (e) {
      if (/second time/.test(e.message) && window.confirm(`${pattern}: ${e.message}. Grant it to ${w.name}?`)) {
        try { await send(true); o.textContent = ""; } catch (e2) { o.textContent = e2.message; }
      } else o.textContent = e.message;
    }
  }
  function permCard(w) {
    const req = w.perm_request, o = out(), rec = (req.suggest || {}).patterns || {};
    return h("div", { class: "card card-ask" },
      h("p", {}, h("strong", {}, "Needs permission")),
      ...req.patterns.map((pat) => {
        const blocked = ((req.cards || []).find((c) => c.pattern === pat) || {}).blocked ? (req.cards.find((c) => c.pattern === pat).why) : null;
        return h("div", { class: "perm-ask" }, h("code", {}, pat), blocked ? h("p", { class: "muted small" }, blocked) : null,
          blocked ? null : h("div", { class: "acts" },
            markRec(btn("Allow once", "", () => permCall("once", w, pat, o)), rec[pat] === "once"),
            markRec(btn("Always allow", "", () => permCall("always", w, pat, o)), rec[pat] === "always")));
      }),
      h("div", { class: "acts" }, markRec(btn("Deny", "btn-danger", () => permCall("deny", w, null, o)), (req.suggest || {}).action === "deny")),
      req.refused && req.refused.length ? h("p", { class: "muted small" }, `Never grantable: ${req.refused.join(", ")}`) : null, o);
  }
  function permSection(w) {
    const o = out();
    const input = h("input", { type: "text", "data-keep": `perm-${w.id}`, "aria-label": `Add a permission for ${w.name}`,
      placeholder: "Bash(npm test:*)", autocomplete: "off", spellcheck: "false", autocapitalize: "off" });
    const add = btn("Add", "", () => {});
    add.addEventListener("click", async () => {
      const pat = input.value.trim();
      if (!pat) return;
      add.disabled = true;
      await permCall("add", w, pat, o);
      if (!o.textContent) input.value = "";
      add.disabled = false;
    });
    return section("perm", "Permissions", (w.tools || []).length,
      h("ul", { class: "tags" }, ...(w.tools || []).map((t) => h("li", {}, h("code", {}, t),
        h("button", { class: "tag-x", type: "button", "aria-label": `Remove ${t}`, on: { click: () => permCall("remove", w, t, o) } }, svgIcon("M7 7l10 10M17 7L7 17"))))),
      h("div", { class: "inline" }, input, add),
      h("p", { class: "muted small" }, "Pushing, posting, mail, uploads, approvals and launchd can never be granted."), o);
  }

  function skillSection(w) {
    const mine = w.skills || [];
    const sec = section("skills", "Skills", mine.length || null,
      mine.length ? h("ul", { class: "tags" }, ...mine.map((s) => h("li", {}, h("code", {}, s)))) : h("p", { class: "muted" }, "None."),
      h("div", { class: "acts" }, btn("Change skills", "", () => openAdd("skills", w.id))));
    return sec;
  }

  function queueCard(q) {
    const o = out();
    const reason = h("select", { "aria-label": "Reason", "data-keep": `why-${q.id}` },
      ...["not-now", "tone", "wrong-target", "wrong-fact", "no-value", "risk"].map((r) => h("option", { value: r }, r.replace("-", " "))));
    const ok = btn("Approve", "btn-good", () => {}), no = btn("Reject", "btn-danger", () => {});
    ok.addEventListener("click", act(ok, o, async () => { const d = await api("POST", "/api/queue/approve", { id: q.id }); return { output: d.ok ? "Approved" : clip(d.output, 200) }; }));
    no.addEventListener("click", act(no, o, async () => { const d = await api("POST", "/api/queue/reject", { id: q.id, reason: reason.value }); return { output: d.ok ? "Rejected" : clip(d.output, 200) }; }));
    return card(`q-${q.id}`, null, q.target || q.id, q.kind || q.job || "", null,
      [h("p", { class: "muted small" }, [q.id, q.job, q.expires ? `expires ${q.expires}` : ""].filter(Boolean).join(" · ")), reason],
      [ok, no], o);
  }

  // A compact card: who, one line, age, actions. Tapping the line opens the full text.
  function card(key, w, line, meta, t, more, actions, o) {
    const open = sheet.open.has(key);
    const toggle = h("button", { class: "card-line", type: "button", "aria-expanded": typeof more === "function" ? null : String(open),
      on: { click: () => { if (typeof more === "function") return more(); sheet.open[open ? "delete" : "add"](key); renderSheet(); } } },
      w ? portrait(w, 28) : null,
      h("span", { class: "card-text" }, h("span", { class: open ? "" : "clamp1" }, line),
        meta || t ? h("small", {}, [meta, t ? ago(t) : ""].filter(Boolean).join(" · ")) : null));
    return h("div", { class: "card" }, toggle, open && more && typeof more !== "function" ? h("div", { class: "card-more" }, ...[].concat(more)) : null,
      actions && actions.length ? h("div", { class: "acts" }, ...actions) : null, o || null);
  }

  // ---------- suggestions: a pre-fill only, never sent or approved without Ben's own key, click or tap ----------
  // Ghost text in the box; Tab (or the "Use suggestion" chip on a phone) fills it in; Enter sends; Esc clears.
  function suggestBox(field, text, onSend, allowEmpty) {
    const chip = text ? h("button", { type: "button", class: "chip-suggest", on: { click: () => {
      field.value = text; sync(); field.focus(); } } }, "Use suggestion") : null;
    const sync = () => { if (chip) chip.hidden = !!field.value; };
    if (text) {
      field.placeholder = text;
      field.classList.add("ghost");
      field.setAttribute("aria-description", `Suggested: ${text}. Tab fills it in.`);
    }
    field.addEventListener("input", sync);
    field.addEventListener("restored", sync);
    field.addEventListener("keydown", (e) => {
      if (e.key === "Tab" && !e.shiftKey && text && !field.value) { e.preventDefault(); field.value = text; sync(); }
      else if (e.key === "Escape" && field.value) { e.preventDefault(); e.stopPropagation(); field.value = ""; sync(); }
      else if (e.key === "Enter" && !e.shiftKey && !e.isComposing && onSend) { e.preventDefault(); if (field.value.trim() || allowEmpty) onSend(); }
    });
    sync();
    return chip ? h("div", { class: "suggest-wrap" }, chip, field) : field;
  }
  // The context behind a question, compact: one "why" line, the worker's options as tap-to-fill choices with what
  // each one does, and up to three things it found. The full report stays one tap away.
  // Commands a worker asks Ben to run: one block each with Copy, and "Done, check it" (the worker then checks,
  // read-only). The office never runs them itself.
  // Run from the page (Ben 2026-12-14): each Run tap opens a confirm sheet with the command verbatim, who asked and
  // what it writes; only Confirm runs it, one command at a time, and the server checks everything again.
  function cmdRunBlocks(v, doneId, who) {
    const copy = (c) => navigator.clipboard.writeText(c).then(() => toast("Copied", null)).catch(() => toast("Copy failed: select the text", null));
    const rows = v.items.map((it, i) => {
      const box = h("div", { class: "cmd-box" });
      const res = it.run ? h("div", { class: "cmd-out" }, h("p", { class: "small" }, it.run.rc === 0 ? "Ran: exit 0" : `Ran: exit ${it.run.rc}`),
        it.run.out ? h("pre", {}, it.run.out) : null) : null;
      const confirmSheet = () => {
        box.replaceChildren(h("div", { class: "cmd-confirm", role: "group", "aria-label": "Confirm the command" },
          h("p", { class: "small" }, `${who || "A worker"} asks you to run this on the Mac, as you, in your home folder:`),
          h("pre", {}, h("code", {}, it.cmd)),
          it.writes.length ? h("p", { class: "small" }, "Writes: ", ...it.writes.flatMap((p, k) => [k ? ", " : "", h("code", {}, p)])) : h("p", { class: "small" }, "Writes: nothing that a plain reading shows."),
          h("div", { class: "acts" },
            btn("Confirm and run", "btn-primary", (e) => { e.target.disabled = true; e.target.textContent = "Running";
              api("POST", "/api/cmd/run", { ask_id: doneId, idx: i, sha: it.sha, confirm: true })
                .then((r) => toast(r.rc === 0 ? "Ran: exit 0" : `Exit ${r.rc}`, null)).catch((er) => { toast(er.message, null); box.replaceChildren(); }); }),
            btn("Cancel", "", () => box.replaceChildren()))));
      };
      return h("div", { class: "cmd-row" },
        h("div", { class: "cmd" }, h("pre", {}, h("code", {}, it.cmd)), btn("Copy", "", () => copy(it.cmd)),
          it.refuse ? null : btn(it.run && it.run.rc === 0 ? "Run again" : "Run", "", confirmSheet)),
        it.refuse ? h("p", { class: "small cmd-refuse" }, /no \.bak copy/.test(it.refuse) && v.items.some((x, k) => k < i && !x.refuse && !(x.run && x.run.rc === 0))
          ? "Run the .bak step above first." : `Run this in Terminal yourself: ${it.refuse}.`) : null, res, box);
    });
    const cr = v.check_run;
    return h("div", { class: "cmds" },
      h("p", { class: "muted small" }, v.items.length > 1 ? `${v.items.length} commands, in order. Each runs only after you confirm it.` : "Runs only after you confirm it."),
      ...rows,
      v.check ? h("p", { class: "muted small" }, "Check: ", h("code", {}, v.check), cr ? ` · exit ${cr.rc}` : "") : null,
      cr && cr.out ? h("pre", { class: "cmd-out" }, cr.out) : null,
      h("div", { class: "acts" }, btn("I ran them in Terminal, check it", "", (e) => api("POST", "/api/done/ran", { id: doneId })
        .then(() => { toast("Sent: it will check and report back", null); e.target.disabled = true; }).catch((er) => toast(er.message, null)))));
  }

  function cmdBlocks(cmds, check, doneId, view, who) {
    if (!cmds || !cmds.length) return null;
    if (view && view.items) return cmdRunBlocks(view, doneId, who);
    const copy = (c) => navigator.clipboard.writeText(c).then(() => toast("Copied", null)).catch(() => toast("Copy failed: select the text", null));
    const done = btn("Done, check it", "btn-primary", () => api("POST", "/api/done/ran", { id: doneId })
      .then(() => { toast("Sent: it will check and report back", null); done.disabled = true; }).catch((e) => toast(e.message, null)));
    return h("div", { class: "cmds" },
      h("p", { class: "muted small" }, cmds.length > 1 ? `Run these ${cmds.length} commands in Terminal, in order:` : "Run this in Terminal:"),
      ...cmds.map((c) => h("div", { class: "cmd" }, h("pre", {}, h("code", {}, c)), btn("Copy", "", () => copy(c)))),
      check ? h("p", { class: "muted small" }, "It will check with: ", h("code", {}, check)) : null,
      h("div", { class: "acts" }, done));
  }

  function askFound(w, open) {
    const c = w.ask_ctx || {}, more = [];
    if ((c.found || []).length) more.push(h("ul", { class: "ctx-found" }, ...c.found.map((f) => h("li", {}, f))));
    if (w.last_result) more.push(h("details", { class: "ctx-full", "data-keep": `ctx-full-${w.id}` }, h("summary", {}, "Full report"),
      h("div", { class: "text" }, plain(w.last_result.text, 3000))));
    return more.length ? h("details", { class: "ctx-more", "data-keep": `ctx-more-${w.id}`, open: open ? "" : null },
      h("summary", {}, "What it found"), ...more) : null;
  }
  function askContext(w, field) {
    const c = w.ask_ctx;
    if (!c || !(c.why || (c.options || []).length || (c.found || []).length)) return null;
    const kids = [];
    if (c.why) kids.push(h("p", { class: "ctx-why" }, c.why));
    if ((c.options || []).length) {
      kids.push(h("div", { class: "ctx-opts", role: "list", "aria-label": "Options" }, ...c.options.map((o, i) =>
        h("button", { class: "ctx-opt" + (i === 0 ? " rec" : ""), type: "button", role: "listitem",
          on: { click: () => { field.value = o.label; field.dispatchEvent(new Event("input")); field.focus(); } } },
          h("span", { class: "ctx-label" }, o.label, i === 0 ? h("span", { class: "sr" }, ", suggested") : null),
          o.effect ? h("small", {}, o.effect) : null))));
    }
    kids.push(askFound(w, !(c.options || []).length));
    if (w.ask_cmds) kids.unshift(cmdBlocks(w.ask_cmds.commands, w.ask_cmds.check, w.ask_cmds.done, w.ask_cmds, w.name));
    return h("div", { class: "ctx" }, ...kids);
  }

  // The suggested button among several: marked, and the one Enter takes.
  function markRec(b, on) {
    if (!on) return b;
    b.classList.add("rec");
    b.appendChild(h("span", { class: "sr" }, ", suggested"));
    return b;
  }

  // ---------- the inbox: one list, cleared from the row ----------
  const gone = new Set();          // rows whose action waits out the undo window or is on its way
  let undo = null;                 // { keys, run, timer, label }
  let rowItems = new Map();        // row key -> item, rebuilt with the list
  let focusKey = null;             // the row to focus after the next render
  const runBy = {};                // idea id -> the worker Ben picked to run it

  function inboxItems() {
    const it = [];
    for (const w of state.workers) {
      if (w.perm_request) {
        const pr = w.perm_request, s = (pr.suggest || {}).patterns || {};
        const one = pr.patterns.length === 1 && !(pr.wide || {})[pr.patterns[0]] ? pr.patterns[0] : null;
        it.push({ key: `perm-${w.id}-${pr.id}`, type: "perm", w, line: `Wants ${pr.patterns.join(", ")}`, t: pr.t,
          one, rec: one ? s[one] : null });
      } else if (w.needs_ben) it.push({ key: `ask-${w.id}`, gk: `ask-${w.id}|${w.needs_ben}`, type: "ask", w, line: w.needs_ben, say: w.recommend, rec: w.recommend ? "send" : null });
    }
    for (const q of [...state.workers.flatMap((w) => w.queue), ...state.unassigned_queue]) {
      const s = q.suggest || {};
      it.push({ key: `q-${q.id}`, type: "queue", q, w: workerOf(q.role), line: q.ask || q.target || q.id,
        meta: [q.kind, q.target, q.risk && q.risk !== "low" ? `${q.risk} risk` : ""].filter(Boolean).join(" · "),
        rec: s.action, reason: s.reason && s.reason !== "not-now" ? s.reason : "not now",
        group: s.batch ? `q:${q.job}` : null, groupName: q.job });
    }
    const asking = new Map(state.workers.filter((w) => w.needs_ben).map((w) => [w.id, w.needs_ben]));
    for (const d of (state.done || []).filter((x) => x.status === "new" && !(x.needs_ben && asking.get(x.role) === x.needs_ben))) {
      const s = d.suggest || {};
      it.push({ key: `d-${d.id}`, type: "done", d, w: workerOf(d.role), line: taskTitle(d.task), t: d.t,
        meta: `${nameOf(d.role)} · ${d.decided ? `decided for you: ${clip(d.decided.reply, 60)}` : "done"}${d.ok ? "" : " · error"}`,
        rec: s.action, reason: s.reason || "",
        group: s.action === "approve" && d.ok && !d.needs_ben ? `d:${d.role}` : null, groupName: `${nameOf(d.role)}, finished` });
    }
    for (const p of state.proposals || []) {
      const s = p.suggest || {};
      it.push({ key: `p-${p.id}`, type: "idea", p, runBy: runBy[p.id] || null, w: workerOf(p.from_role), line: p.title || "Idea", t: p.t,
        meta: `idea from ${nameOf(p.from_role)}`, rec: s.action, reason: s.reason || "" });
    }
    Inbox.prune(gone, new Set([...it.map((x) => x.gk).filter(Boolean),
      ...state.workers.flatMap((w) => (w.perm_request ? (w.perm_request.cards || []).map((c) => c.pattern).concat(w.perm_request.patterns || []) : [])
        .map((p) => `pq:${w.id}|${p}`))]));
    const live = it.filter((x) => !gone.has(x.gk || x.key));
    const size = {};
    for (const x of live) if (Inbox.isOutward(x)) x.group = null;
    for (const x of live) if (x.group) size[x.group] = (size[x.group] || 0) + 1;
    for (const x of live) if (x.group && size[x.group] < 2) x.group = null;     // a group of one is just a row
    for (const x of live) if (Inbox.isOutward(x)) x.group = null;               // an outward draft is only ever approved alone
    return live;
  }

  function serverCall(item, action, reason) {
    if (item.type === "queue") return api("POST", `/api/queue/${action}`, { id: item.q.id, reason, rev: item.q.rev })   // rev: the version Ben saw; the server refuses a changed draft
      .then((d) => { if (!d.ok) throw new Error(clip(d.output, 160) || "Refused"); });
    if (item.type === "done") return api("POST", `/api/done/${action}`, { id: item.d.id, text: reason });
    if (item.type === "idea") return api("POST", `/api/proposals/${action}`, { id: item.p.id, role: item.runBy || (item.p.owner ? null : Inbox.ownerOf(item)) });
    return Promise.reject(new Error("not a decision"));
  }

  // Approve and reject run on the server only once the 5-second undo window closes, or at once on the next action.
  function decide(list, action, reason) {
    list = list.filter((i) => ["queue", "done", "idea"].includes(i.type));
    if (!list.length) return;
    if (action === "approve" && list.some((i) => i.type === "idea" && !Inbox.ownerOf(i))) {   // the server would refuse it
      pickOwner(list.find((i) => i.type === "idea" && !Inbox.ownerOf(i)));
      return;
    }
    if (action === "approve" && !Inbox.bulkAllowed(list)) { toast("Outward drafts are approved one at a time", null); return; }
    flushUndo();
    const rows = [...$("sheet-body").querySelectorAll(".irow")].map((r) => r.dataset.row);
    const after = rows.slice(rows.indexOf(list[list.length - 1].key) + 1).find((k) => !list.some((i) => i.key === k))
      || rows.slice(0, rows.indexOf(list[0].key)).reverse().find((k) => !list.some((i) => i.key === k));
    list.forEach((i) => gone.add(i.key));
    if (sheet.dk) list.forEach((i) => sheet.dk.handled.add(i.key));
    const verb = action === "approve" ? "Approved" : "Rejected";
    const label = list.length > 1 ? `${verb} ${list.length}` : `${verb}: ${clip(list[0].line, 36)}`;
    // every call starts at once (keepalive), so a page that hides mid-batch still sends the whole batch
    const run = async () => {
      const res = await Promise.allSettled(list.map((i) => serverCall(i, action, reason || undefined)));
      const bad = list.filter((_, n) => res[n].status === "rejected");
      bad.forEach((i) => { gone.delete(i.key); if (sheet.dk) sheet.dk.handled.delete(i.key); });
      if (bad.length) {
        const why = res.find((r) => r.status === "rejected").reason.message;
        say(`${bad.length} not done: ${why}`);
        toast(`${bad.length} not done: ${clip(why, 60)}`, null);
      }
      sheet.sig = ""; renderSheet();
    };
    undo = { keys: list.map((i) => i.key), run, timer: setTimeout(flushUndo, 5000) };
    // the decision waits while a reason is written: it is undone first, then sent with the reason
    const why = action === "reject" && sheet.kind === "deck" && list.length === 1 && list[0].type !== "idea";
    toast(label, undoNow, why ? ["Add a reason", () => { undoNow(); askReason(list[0]); }] : null);
    say(label);
    focusKey = after || null;
    sheet.confirm = null; sheet.reject = null;
    sheet.sig = ""; renderSheet();
  }
  function flushUndo() {
    if (!undo) return;
    clearTimeout(undo.timer);
    const r = undo.run;
    undo = null;
    toast(null);
    r();
  }
  function undoNow() {
    if (!undo) return;
    clearTimeout(undo.timer);
    undo.keys.forEach((k) => gone.delete(k));
    focusKey = undo.keys[0];
    if (sheet.dk) {                  // the card comes back to the front
      const back = undo.pq ? `card-${undo.pq}` : undo.keys[0].split("|")[0];
      sheet.dk.handled.delete(back);
      sheet.dk.skipped = sheet.dk.skipped.filter((k) => k !== back);
      sheet.dk.cur = back;
      sheet.dk.back = sheet.dk.last && sheet.dk.last.key === back ? sheet.dk.last.dir : 0;     // from the side it left by
    }
    undo = null;
    toast(null);
    say("Undone");
    sheet.sig = ""; renderSheet();
  }
  window.addEventListener("pagehide", flushUndo);
  // An iPhone freezes an app that is left, often without a pagehide: what was decided goes out now.
  document.addEventListener("visibilitychange", () => { if (document.hidden && PHONE.matches) flushUndo(); });

  function toast(text, onUndo, more) {          // more: [label, what it does], a second button
    const t = $("toast");
    if (!text) { t.hidden = true; return; }
    const home = dlg.open ? dlg : document.body;
    if (t.parentNode !== home) home.appendChild(t);
    $("toast-text").textContent = text;
    const b = $("toast-undo");
    b.hidden = !onUndo;
    b.onclick = onUndo || null;
    const m = $("toast-more");
    m.hidden = !more;
    m.textContent = more ? more[0] : "";
    m.onclick = more ? more[1] : null;
    t.hidden = false;
    if (!onUndo) setTimeout(() => { if ($("toast-text").textContent === text) t.hidden = true; }, 4000);
  }

  // What Enter does on a row: the suggested action.
  function takeRec(item) {
    if (!Inbox.enterAccepts(item)) { expand(item); return; }       // never an outward draft, never a queue item
    if (item.type === "ask") { openReply(item); return; }
    if (item.type === "perm") { if (item.one && item.rec) permRow(item, item.rec); else openDog(item.w.id); return; }
    if (item.rec === "approve") decide([item], "approve");
    else if (item.rec === "reject") askReason(item);
    else expand(item);
  }
  function askReason(item) {
    if (item.type === "idea") return decide([item], "reject");
    sheet.reject = item.key; focusKey = null; sheet.sig = ""; renderSheet();
    const f = $("sheet-body").querySelector(`[data-keep="why-${item.key}"]`);
    if (f) f.focus();
  }
  function openReply(item) {
    sheet.open.add(item.key); sheet.sig = ""; renderSheet();
    const ta = $("sheet-body").querySelector(`[data-keep="reply-${item.w.id}"]`);
    if (ta) ta.focus();
  }
  // An idea nobody clearly owns: show who can take it instead of a yes the server would refuse.
  function pickOwner(item) {
    if (sheet.kind === "inbox" && !sheet.open.has(item.key)) { sheet.open.add(item.key); sheet.sig = ""; renderSheet(); }
    const s = $("sheet-body").querySelector(`[data-keep="runby-${item.p.id}"]`);
    if (s) { s.focus(); s.scrollIntoView({ block: "center" }); }
    toast("Pick who does it first", null);
  }
  function ownerSelect(item) {
    const own = Inbox.ownerOf(item);
    return h("select", { "aria-label": "Who does it", "data-keep": `runby-${item.p.id}`,
      on: { change: (e) => { runBy[item.p.id] = e.target.value || null; sheet.sig = ""; renderSheet(); } } },
      own ? null : h("option", { value: "", selected: "" }, "Pick who does it"),
      ...state.workers.map((w) => h("option", { value: w.id, selected: w.id === own ? "" : null },
        item.p.owner || w.id !== item.p.owner_suggest ? w.name : `${w.name} (proposed it)`)));
  }
  const approveWord = (item) => (item.type === "idea" ? (Inbox.ownerOf(item) ? `Approve for ${nameOf(Inbox.ownerOf(item))}` : "Pick who does it") : "Approve");
  function expand(item) {
    sheet.open[sheet.open.has(item.key) ? "delete" : "add"](item.key);
    focusKey = item.key; sheet.sig = ""; renderSheet();
  }
  async function sendReply(item, text) {
    flushUndo();
    try {
      const d = await api("POST", "/api/message", { role: item.w.id, text });
      toast(d.delivered === "now" ? `Sent to ${item.w.name}` : `Queued for ${item.w.name}`, null);
    } catch (e) { toast(e.message, null); }
  }
  // A question answered from a card waits out the same five seconds as an approval, with the same Undo.
  function answer(item, text) {
    if (!text) return;
    flushUndo();
    gone.add(item.gk);
    if (sheet.dk) sheet.dk.handled.add(item.key);
    const run = async () => {
      try { await api("POST", "/api/message", { role: item.w.id, text, ask: item.line }); }
      catch (e) {
        gone.delete(item.gk);
        if (sheet.dk) sheet.dk.handled.delete(item.key);
        say(`Not sent: ${e.message}`); toast(`Not sent: ${clip(e.message, 60)}`, null);
      }
      sheet.sig = ""; renderSheet();
    };
    undo = { keys: [item.gk], run, timer: setTimeout(flushUndo, 5000) };
    const label = `To ${item.w.name}: ${clip(text, 60)}`;
    toast(label, undoNow); say(label);
    sheet.sig = ""; renderSheet();
  }
  async function permRow(item, action) {
    flushUndo();
    if (action === "deny") await permCall("deny", item.w, null, { set textContent(v) { if (v) toast(v, null); } });
    else await permCall(action, item.w, item.one, { set textContent(v) { if (v) toast(v, null); } });
  }

  function prBadgeEl(pr) {
    const b = Inbox.prBadge(pr);
    return b ? h("span", { class: `prb prb-${b.cls}` }, b.label) : null;
  }
  function rejectBlock(item) {
    if (sheet.reject !== item.key) return null;
    const f = h("input", { type: "text", "data-keep": `why-${item.key}`, "aria-label": "Reason (optional)",
      autocomplete: "off", maxlength: 200 });
    const go = () => decide([item], "reject", f.value.trim());
    f.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); sheet.reject = null; focusKey = item.key; sheet.sig = ""; renderSheet(); } });
    return h("div", { class: "inline why" }, suggestBox(f, item.reason || "", go, true), btn("Reject", "btn-danger", go));
  }

  // Outward drafts: the whole text, the account and the destination on one card, and buttons named for what they do.
  // Approve never sends from here for a paste-by-hand item; it only tells the queue Ben will paste it himself.
  const seen = Inbox.seenTracker(), keys = Inbox.keyGuard(), tops = new Set();
  let seenIO = null;
  const seenKey = (item) => `${item.key}@${String(item.q.rev || "").slice(0, 12)}`;     // an edited draft starts its wait again
  function watchDraft(box, k) {
    if (typeof IntersectionObserver === "undefined") return;
    seenIO = seenIO || new IntersectionObserver((es) => {
      for (const e of es) {
        const key = e.target.dataset.seen, r = e.boundingClientRect, vh = (e.rootBounds || { height: innerHeight }).height;
        if (e.intersectionRect.top <= r.top + 1 && e.isIntersecting) tops.add(key);
        const whole = r.height <= vh ? e.intersectionRect.height >= r.height - 1
          : tops.has(key) && e.intersectionRect.bottom >= r.bottom - 1;
        if (e.isIntersecting && whole && document.visibilityState === "visible") seen.show(key, e.time);
        else { seen.hide(key); tops.delete(key); }
      }
    }, { threshold: Array.from({ length: 21 }, (_, i) => i / 20) });
    box.dataset.seen = k;
    seenIO.observe(box);
  }
  document.addEventListener("visibilitychange", () => { if (document.visibilityState !== "visible") { seen.clear(); tops.clear(); } });
  dlg.addEventListener("keyup", (e) => keys.up(e.key));
  function draftRow(item) {
    const q = item.q, v = Inbox.draftView(q);
    const box = h("div", { class: "draft-box" }, h("pre", { class: "draft-text", tabindex: "0", "aria-label": "Draft text" }, v.content));
    watchDraft(box, seenKey(item));
    const meta = h("dl", { class: "draft-meta" },
      v.account ? [h("dt", {}, "Account"), h("dd", {}, v.account)] : null,
      v.destination ? [h("dt", {}, v.email ? "To" : "Where"), h("dd", {}, v.destination)] : null);
    const acts = [];
    if (v.copyLabel) acts.push(btn(v.copyLabel, "", () => {
      const t = v.content;
      (navigator.clipboard ? navigator.clipboard.writeText(t) : Promise.reject(new Error("no clipboard")))
        .then(() => toast("Comment copied", null)).catch(() => toast("Could not copy; select the text above", null));
    }));
    if (v.openLabel) acts.push(h("a", { class: "btn", href: v.url, target: "_blank", rel: "noopener noreferrer" }, v.openLabel));
    acts.push(v.clipped ? h("span", { class: "muted small" }, "Too long to check here: open it in the queue")
      : btn(v.approveLabel, "btn-good", () => decide([item], "approve")), btn("Reject", "btn-danger", () => askReason(item)));
    const kids = [
      h("div", { class: "draft-head" }, h("span", { class: "chan" }, v.channel), h("span", { class: "card-text" },
        h("span", { class: "clamp1" }, q.target || q.id), h("small", {}, [q.job, q.expires ? `expires ${q.expires}` : "", q.id].filter(Boolean).join(" · ")))),
      meta, box, h("div", { class: "acts irow-acts" }, ...acts)];
    const why = rejectBlock(item);
    if (why) kids.push(why);
    return h("div", { class: "irow card irow-draft", "data-row": item.key, tabindex: "-1", role: "group",
      "aria-label": `${v.channel} draft: ${clip(q.target || q.id, 80)}` }, ...kids);
  }
  function row(item) {
    if (Inbox.isOutward(item)) return draftRow(item);
    const open = sheet.open.has(item.key);
    const kids = [];
    const line = h("button", { class: "irow-line", type: "button", "aria-expanded": String(open), on: { click: () => (PHONE.matches ? openDeck(item.key) : expand(item)) } },
      item.w ? portrait(item.w, 32) : h("span", { class: "dot-ben", "aria-hidden": "true" }),
      h("span", { class: "card-text" }, h("span", { class: open ? "" : "clamp1" }, item.line),
        h("small", { class: "wait" }, Inbox.waitFor(item)),
        h("small", {}, [item.meta || (item.w ? item.w.name : ""), item.t ? ago(item.t) : ""].filter(Boolean).join(" · "))),
      prBadgeEl(item.d && (item.d.pr || (item.d.branch ? {} : null))));
    kids.push(line);
    const acts = [];
    if (item.type === "ask") {
      acts.push(btn("Reply", item.say ? "btn-primary" : "", () => openReply(item)));
    } else if (item.type === "perm") {
      if (item.one) {
        acts.push(markRec(btn("Once", "", () => permRow(item, "once")), item.rec === "once"),
          markRec(btn("Always", "btn-good", () => permRow(item, "always")), item.rec === "always"),
          markRec(btn("Deny", "btn-danger", () => permRow(item, "deny")), item.rec === "deny"));
      } else acts.push(btn("Review", "", () => openDog(item.w.id)));
    } else {
      if (item.d && item.d.pr && item.d.pr.url)
        acts.push(h("a", { class: "btn", href: item.d.pr.url, target: "_blank", rel: "noopener noreferrer" }, "Open PR"));
      acts.push(markRec(btn(approveWord(item), "btn-good", () => decide([item], "approve")), item.rec === "approve"),
        markRec(btn("Reject", "btn-danger", () => askReason(item)), item.rec === "reject"));
    }
    kids.push(h("div", { class: "acts irow-acts" }, ...acts));
    if (open) kids.push(h("div", { class: "card-more" }, ...detail(item)));
    const why = rejectBlock(item);
    if (why) kids.push(why);
    const r = h("div", { class: "irow card", "data-row": item.key, tabindex: "-1", role: "group", "aria-label": clip(item.line, 80), "data-rec": item.rec === "approve" || item.rec === "always" || item.rec === "once" || item.rec === "send" ? "right" : item.rec === "reject" || item.rec === "deny" ? "left" : null }, ...kids);
    swipe(r, item);
    return r;
  }
  function detail(item) {
    if (item.type === "ask") {
      const ta = h("textarea", { rows: 2, "data-keep": `reply-${item.w.id}`, "aria-label": `Reply to ${item.w.name}` });
      const send = () => { const v = ta.value.trim(); if (v) { ta.value = ""; sendReply(item, v); } };
      const im = imageBox(ta, null);
      return [askContext(item.w, ta), suggestBox(ta, item.say || "", send), im.strip,
        h("div", { class: "acts" }, btn("Send", "btn-primary", send), im.pick, btn("Open", "", () => openDog(item.w.id))), im.file];
    }
    if (item.type === "perm") return [h("p", { class: "muted small" }, (item.w.perm_request.task || "").slice(0, 300)),
      h("div", { class: "acts" }, btn("Open", "", () => openDog(item.w.id)))];
    if (item.type === "queue") { const q = item.q; return [h("p", { class: "muted small" }, [q.id, q.job, q.expires ? `expires ${q.expires}` : ""].filter(Boolean).join(" · "))]; }
    if (item.type === "done") {
      const d = item.d, more = [h("div", { class: "text" }, plain(d.text, 2000))];
      if (d.cmd_view) more.unshift(cmdBlocks(d.commands, d.check, d.id, d.cmd_view, nameOf(d.role)));
      if (d.status === "ran") more.unshift(h("p", { class: "muted small" }, "You ran its commands; it is checking."));
      if (d.pr) more.push(h("p", {}, h("a", { href: d.pr.url, target: "_blank", rel: "noopener noreferrer" }, `PR #${d.pr.number || ""}`), ` · ${d.pr.state}`));
      if (d.branch) more.push(h("p", { class: "muted small" }, d.branch));
      const ta = h("textarea", { rows: 2, "data-keep": `fu-${d.id}`, "aria-label": "Follow-up question" });
      const ask = () => { const v = ta.value.trim(); if (v) api("POST", "/api/done/followup", { id: d.id, text: v }).then(() => toast("Asked", null)).catch((e) => toast(e.message, null)); };
      more.push(h("div", { class: "inline" }, suggestBox(ta, "", ask), btn("Ask", "", ask)));
      return more;
    }
    return [h("div", { class: "text" }, clip(item.p.text, 2000)), item.p.owner && item.p.owner_why ? h("p", { class: "muted small" }, `Owner: ${nameOf(item.p.owner)}, ${item.p.owner_why}`) : null, h("label", { class: "field" }, h("span", {}, "Who does it"), ownerSelect(item)), trialNote(item.p)];
  }
  // the hold-rule trial (Ben 2026-12-31): a label only, from hold_trial.py
  function trialNote(p) { return p.trial === true ? h("p", { class: "muted small" }, "Trial: the new rule would have started this.") : null; }

  // Phone: swipe right approves, left rejects (with the suggested reason). The suggested side is hinted.
  function swipe(r, item) {
    if (!["queue", "done", "idea"].includes(item.type) || Inbox.isOutward(item)) return;   // a swipe never approves a draft
    let x0 = null, y0 = 0, dx = 0, id = null;
    r.addEventListener("pointerdown", (e) => {
      if (e.pointerType === "mouse" || e.target.closest(".irow-acts, .card-more, .why, a, input, textarea, select")) return;
      x0 = e.clientX; y0 = e.clientY; dx = 0; id = e.pointerId;
    });
    r.addEventListener("pointermove", (e) => {
      if (x0 === null || e.pointerId !== id) return;
      dx = e.clientX - x0;
      if (Math.abs(e.clientY - y0) > 24 && Math.abs(dx) < 24) { x0 = null; r.style.removeProperty("--dx"); return; }
      if (Math.abs(dx) > 8) { try { r.setPointerCapture(id); } catch (err) { /* a pointer the browser no longer tracks */ } r.classList.add("dragging"); r.style.setProperty("--dx", `${dx}px`);
        r.dataset.swipe = dx > 0 ? "right" : "left"; }
    });
    const end = () => {
      if (x0 === null) return;
      if (Math.abs(dx) > 8) r.addEventListener("click", (ev) => { ev.preventDefault(); ev.stopPropagation(); }, { capture: true, once: true });
      x0 = null; r.classList.remove("dragging"); r.style.removeProperty("--dx"); delete r.dataset.swipe;
      if (dx > 96) decide([item], "approve");
      else if (dx < -96) decide([item], "reject", item.type === "queue" ? "" : item.reason);
    };
    r.addEventListener("pointerup", end);
    r.addEventListener("pointercancel", () => { x0 = null; r.classList.remove("dragging"); r.style.removeProperty("--dx"); delete r.dataset.swipe; });
  }

  function groupBlock(key, members) {
    const open = sheet.open.has(key), n = members.length, sure = sheet.confirm === key;
    const name = members[0].groupName || "Similar items";
    const actions = sure
      ? [btn(`Confirm ${n}`, "btn-good", () => decide(members, "approve")),
         btn("Cancel", "", () => { sheet.confirm = null; sheet.sig = ""; renderSheet(); })]
      : [btn(`Approve these ${n}`, "", () => { flushUndo(); sheet.confirm = key; sheet.sig = ""; renderSheet();
          const c = $("sheet-body").querySelector(`[data-group="${CSS.escape(key)}"] .btn-good`); if (c) c.focus(); })];
    return h("div", { class: "igroup", "data-group": key },
      h("div", { class: "igroup-head" },
        h("button", { class: "irow-line", type: "button", "aria-expanded": String(open), on: { click: () => { sheet.open[open ? "delete" : "add"](key); sheet.sig = ""; renderSheet(); } } },
          members[0].w ? portrait(members[0].w, 32) : h("span", { class: "dot-ben", "aria-hidden": "true" }),
          h("span", { class: "card-text" }, h("span", { class: "clamp1" }, name), h("small", {}, `${n} waiting · ${open ? "hide" : "show"}`))),
        h("div", { class: "acts" }, ...actions)),
      open ? h("div", { class: "igroup-rows" }, ...members.map(row)) : null);
  }

  // ---------- ideas: Ben gives the office an idea; one plan call proposes who does what; nothing goes until Send ----------
  function ideaSheet() {
    const n = inboxItems().length;
    head(portrait({ id: "ben" }, 56), "Ideas", null,
      h("button", { class: "btn", type: "button", on: { click: openInbox } }, n ? `Inbox ${n}` : "Inbox"));
    const ideas = state.ideas || [];
    const plan = ideas.find((x) => x.status === "proposed");
    const ta = h("textarea", { rows: 3, maxlength: 2000, "data-keep": "idea-text", "aria-label": "Give the office an idea",
      placeholder: "Give the office an idea" });
    const o = out();
    const go = h("button", { class: "btn btn-primary", type: "button", disabled: sheet.routing || state.router_busy ? "" : null },
      sheet.routing ? "Routing…" : "Route");
    const route = async () => {
      const text = ta.value.trim();
      if (!text) { o.textContent = "Type an idea first."; ta.focus(); return; }
      sheet.routing = true; renderSheet();
      try {
        await api("POST", "/api/idea/route", { text });
        const box = $("sheet-body").querySelector('[data-keep="idea-text"]');
        if (box) box.value = "";
        sheet.removed = new Set();
        say("Routing ready. Check it, then send.");
      } catch (e) { say(e.message); sheet.err = e.message; }
      sheet.routing = false; sheet.sig = ""; renderSheet();
    };
    go.addEventListener("click", route);
    ta.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); route(); } });
    if (sheet.err) { o.textContent = sheet.err; sheet.err = null; }
    const blocks = [h("div", { class: "idea-box" }, ta, h("div", { class: "acts" }, go), o)];
    if (plan) blocks.push(ideaPlan(plan));
    const past = ideas.filter((x) => x !== plan);
    if (past.length) blocks.push(section("ideas", "Ideas", past.length, ...past.map((x) => card(`idea-${x.id}`, null, x.text,
      x.status === "sent" ? `Sent to ${x.sent.map((s) => nameOf(s.role)).join(", ")}` : x.status === "dropped" ? "Dropped" : x.status,
      x.t_sent || x.t, x.status === "sent" ? x.sent.map((s) => h("p", { class: "small" }, h("strong", {}, `${nameOf(s.role)}: `), s.task)) : null))));
    return blocks;
  }
  // ---------- swarm mode (2026-12-13) ----------
  // The Swarm toggle is off by default and per box. Shape and size chips; the estimate shows before anything starts.
  const swarmSel = {};
  function swarmPicker(key, hint) {
    const sel = swarmSel[key] || (swarmSel[key] = { on: false, shape: hint ? hint.name : "fanout", size: hint ? hint.size : 10 });
    const redo = () => { sheet.sig = ""; renderSheet(); };
    const tog = h("label", { class: "swarm-toggle" }, h("input", { type: "checkbox", checked: sel.on ? "" : null,
      on: { change: (e) => { sel.on = e.target.checked; redo(); } } }), "Swarm");
    const tip = hint ? h("small", { class: "muted swarm-hint" }, `Suggested: ${Swarm.LABEL[hint.name]}. ${hint.why}`) : null;
    if (!sel.on) return { node: h("div", { class: "swarm-pick" }, tog, tip), get: () => null };
    const pill = (label, on, click) => h("button", { class: `chip-btn${on ? " on" : ""}`, type: "button", "aria-pressed": String(on),
      on: { click } }, label);
    const shapes = ["fanout", "best", "squad"].map((s) => pill(Swarm.LABEL[s], sel.shape === s, () => {
      sel.shape = s; sel.size = Swarm.SIZES[s][0]; redo(); }));
    const est = h("p", { class: "swarm-est" });
    const showEst = () => { est.textContent = Swarm.estimate(sel.shape, sel.size, state.swarm_calib).text; };
    let sizes;
    if (sel.shape === "fanout") {
      const n = h("input", { type: "number", min: 10, max: 200, value: sel.size, class: "swarm-items", "aria-label": "Number of items" });
      n.addEventListener("input", () => { sel.size = Math.max(10, Math.min(200, Math.round(+n.value || 10))); showEst(); });
      sizes = h("label", { class: "swarm-size" }, n, " items");
    } else {
      sizes = h("div", { class: "chip-row", role: "group", "aria-label": "Size" }, ...Swarm.SIZES[sel.shape].map((n) =>
        pill(Swarm.SIZE_LABEL[sel.shape](n), sel.size === n, () => { sel.size = n; redo(); })));
    }
    showEst();
    const u = state.usage || {};
    const over = u.pct === null || u.pct === undefined || u.pct >= state.swarm_limit;
    return {
      node: h("div", { class: "swarm-pick on" }, tog, tip,
        h("div", { class: "chip-row", role: "group", "aria-label": "Shape" }, ...shapes), sizes, est,
        h("p", { class: "muted small" }, Swarm.HINT[sel.shape]),
        over ? h("p", { class: "swarm-over" }, u.pct === null || u.pct === undefined ? "Plan usage cannot be read now, so a swarm will not start."
          : `Plan usage is ${Math.round(u.pct)}%, at or over the swarm limit of ${state.swarm_limit}%. A swarm will not start.`) : null),
      get: () => ({ shape: sel.shape, size: sel.size }),
    };
  }
  async function startSwarm(key, role, task, v) {
    const d = await api("POST", "/api/swarm/start", { role, task, shape: v.shape, size: v.size });
    swarmSel[key].on = false;
    say(`${Swarm.LABEL[v.shape]} started. ${Swarm.STATE[d.state] || ""}`);
    setTimeout(() => openSwarm(d.id), 300);
    return d;
  }
  function openSwarm(id) { if (id) openSheet("swarm", id); }
  function swarmSheet() {
    const s = (state.swarms || []).find((x) => x.id === sheet.arg);
    if (!s) { closeSheet(); return null; }
    const lead = workerOf(s.lead) || { id: s.lead, name: s.lead };
    head(portrait(lead, 56), `${Swarm.LABEL[s.shape]}${s.shape === "best" ? ` of ${s.size}` : ""}`,
      [Swarm.STATE[s.state] || s.state, s.why && ["waiting", "stopped", "done"].includes(s.state) ? ` · ${s.why}` : ""]);
    const o = out();
    const end = s.t_end || Date.now() / 1000;
    const mins = s.t_launch ? Math.max(0, Math.round((end - s.t_launch) / 60)) : 0;
    const counter = h("p", { class: "swarm-counter", "aria-live": "off" },
      h("strong", {}, `${s.runs} run${s.runs === 1 ? "" : "s"}`),
      ` · ${mins} min${s.shape === "fanout" ? "" : " of 60"}`,
      s.agents ? ` · ${s.agents} subagent${s.agents === 1 ? "" : "s"}` : "",
      s.running && s.running.length ? ` · ${s.running.length} working now` : "");
    const kids = [h("div", { class: `card swarm-card team-edge-${s.color % 6}` },
      h("p", {}, clip(s.task, 500)), counter, h("p", { class: "muted small" }, s.est.text))];
    kids.push(h("h3", { class: "ihead" }, s.shape === "fanout" ? "Worker" : "Members"),
      h("ul", { class: "swarm-members" }, ...s.members.map((rid) => {
        const w = workerOf(rid) || { id: rid, name: rid };
        return h("li", {}, h("span", { class: `team-dot team-${s.color % 6}`, "aria-hidden": "true" }), portrait(w, 32),
          h("span", {}, w.name, rid === s.lead && s.shape === "squad" ? " (lead)" : ""),
          h("small", { class: "muted" }, (s.running || []).includes(rid) ? "working" : Swarm.active(s) ? "between tasks" : ""));
      })));
    if (s.tasks && s.tasks.length) {
      kids.push(h("h3", { class: "ihead" }, s.state === "plan_ready" ? "The lead's plan" : "Task list",
        h("span", { class: "count" }, String(s.tasks.length))), h("ul", { class: "swarm-tasks" }, ...s.tasks.map((t) =>
        h("li", { class: `sw-${t.state}` }, h("span", { class: "sw-state" }, t.state === "claimed" ? `${nameOf(t.by)} on it` :
          t.state === "done" ? `Done · ${nameOf(t.by)}` : t.state === "blocked" ? "Blocked" : "Open"),
          h("span", {}, t.text), h("small", { class: "muted" }, t.files.join(", ")),
          t.why ? h("small", { class: "sw-why" }, t.why) : null))));
    }
    if (s.shape === "best" && (s.tries || []).length) {
      kids.push(h("h3", { class: "ihead" }, "Tries"), h("ul", { class: "swarm-tasks" }, ...s.tries.map((t) =>
        h("li", { class: `sw-${t.state}` }, h("span", { class: "sw-state" }, `Try ${t.k} · ${nameOf(t.rid)}`),
          h("span", {}, t.state === "done" ? clip(t.text, 200) : `Blocked: ${t.why}`)))));
    }
    if (s.judge) kids.push(h("div", { class: "card" }, h("p", {}, h("strong", {}, s.judge.winner ? `Judge picked try ${s.judge.winner}` : "No winner")),
      h("p", { class: "small" }, s.judge.why)));
    if ((s.jobs || []).length) kids.push(h("p", { class: "small" }, `Sent to the manager's review: ${s.jobs.map((j) => `${j.branch} (${nameOf(j.rid)})`).join(", ")}`));
    if ((s.kept || []).length) kids.push(h("p", { class: "muted small" }, `Kept for you to look at: ${s.kept.join(", ")}`));
    const acts = [];
    if (s.state === "plan_ready") {
      const ok = btn("Approve the plan", "btn-good btn-big span2", () => {});
      ok.addEventListener("click", act(ok, o, async () => { await api("POST", "/api/swarm/approve", { id: s.id }); return { status: "Started" }; }));
      acts.push(ok);
    }
    if (Swarm.active(s)) {
      const stop = btn("Stop the whole swarm", "btn-danger btn-big span2", () => {});
      stop.addEventListener("click", act(stop, o, async () => {
        if (!window.confirm(`Stop every member of this ${Swarm.LABEL[s.shape].toLowerCase()} now?`)) return null;
        await api("POST", "/api/swarm/stop", { id: s.id });
        return { status: "Stopped" };
      }));
      acts.push(stop);
    }
    if (acts.length) kids.push(h("div", { class: "grid" }, ...acts));
    kids.push(o);
    return kids;
  }
  function ideaPlan(idea) {
    const keep = idea.routes.filter((r) => !sheet.removed.has(`${idea.id}:${r.role}`));
    const o = out();
    const cards = keep.map((r) => {
      const w = workerOf(r.role) || { id: r.role, name: r.role };
      const t = h("textarea", { rows: 3, maxlength: 2000, "data-keep": `it-${idea.id}-${r.role}`, "aria-label": `Task for ${w.name}` });
      t.value = r.task;
      const x = h("button", { class: "tag-x", type: "button", "aria-label": `Remove ${w.name}`,
        on: { click: () => { sheet.removed.add(`${idea.id}:${r.role}`); renderSheet(); } } }, svgIcon("M6 6l12 12M18 6L6 18"));
      return h("div", { class: "card idea-card" },
        h("div", { class: "idea-who" }, portrait(w, 40), h("div", { class: "idea-name" }, h("strong", {}, w.name),
          r.why ? h("small", {}, r.why) : null), x), t);
    });
    const pick = keep.length ? swarmPicker(`idea-${idea.id}`, idea.shape) : null;
    const sv = pick && pick.get();
    const send = h("button", { class: "btn btn-primary", type: "button", disabled: keep.length ? null : "" },
      sv ? `Start ${Swarm.LABEL[sv.shape].toLowerCase()} with ${nameOf(keep[0].role)}` : keep.length > 1 ? `Send all ${keep.length}` : "Send");
    send.addEventListener("click", act(send, o, async () => {
      const body = $("sheet-body");
      const routes = keep.map((r) => ({ role: r.role, task: (body.querySelector(`[data-keep="it-${idea.id}-${r.role}"]`) || {}).value || r.task }));
      const v = pick && pick.get();
      if (v) {         // the router only suggested it; Ben starts it here, led by the first worker
        await startSwarm(`idea-${idea.id}`, routes[0].role, routes[0].task, v);
        await api("POST", "/api/idea/drop", { id: idea.id });
        return { output: "" };
      }
      const d = await api("POST", "/api/idea/send", { id: idea.id, routes });
      say(`Sent to ${d.sent.map((s) => nameOf(s.role)).join(", ")}`);
      return { output: "" };
    }));
    const drop = h("button", { class: "btn", type: "button" }, "Drop");
    drop.addEventListener("click", act(drop, o, async () => { await api("POST", "/api/idea/drop", { id: idea.id }); return { output: "" }; }));
    return h("div", { class: "idea-plan" },
      h("p", { class: "muted small" }, clip(idea.text, 160)),
      ...cards,
      idea.none ? h("div", { class: "card idea-card" }, h("p", {}, idea.answer === "no_eligible_worker" || !idea.answer ? `No worker fits. ${idea.none}` : idea.none)) : null,
      idea.ben_steps && idea.ben_steps.length ? h("div", { class: "card idea-card" }, h("p", { class: "muted small" }, "Your steps"), ...idea.ben_steps.map((t) => h("p", {}, t))) : null,
      !keep.length && !idea.none && !idea.hire ? h("p", { class: "muted small" }, "Everyone removed.") : null,
      pick ? pick.node : null,
      keep.length ? h("div", { class: "acts" }, send) : null,
      idea.hire ? hireCard(idea) : null,
      h("div", { class: "acts" }, drop), o);
  }
  // Ben 2026-12-13: when nobody fits, the router proposes a new worker; one tap hires it and sends the idea.
  function hireCard(idea) {
    const hr = idea.hire, o = out();
    const name = h("input", { type: "text", maxlength: 24, "data-keep": `hire-${idea.id}`, "aria-label": "New worker's name",
      class: "hire-name", autocomplete: "off" });
    name.value = hr.name;
    const lines = hr.brief.split("\n").map((x) => x.replace(/^[-*#\s]+/, "").trim()).filter((x) => x && !/^Hard limits/.test(x));
    const go = h("button", { class: "btn btn-primary", type: "button" }, "Hire and send");
    go.addEventListener("click", act(go, o, async () => {
      const v = (($("sheet-body").querySelector(`[data-keep="hire-${idea.id}"]`) || {}).value || hr.name).trim();
      const d = await api("POST", "/api/idea/hire", { id: idea.id, name: v });
      say(`Hired ${v}. The idea is their first task.`);
      setTimeout(() => openDog(d.id), 600);
      return { output: "" };
    }));
    return h("div", { class: "card idea-card hire-card" },
      h("p", { class: "hire-kicker" }, idea.routes.length ? "Or hire someone new" : "Nobody fits well. Hire someone new"),
      h("div", { class: "idea-who" }, portrait({ id: "new", breed: hr.breed }, 56),
        h("div", { class: "idea-name" }, name, h("small", {}, `${hr.title} · ${hr.floor ? `new floor: ${hr.room_name}` : hr.room_name}`))),
      h("p", { class: "hire-brief small" }, lines.slice(0, 2).join(" ")),
      hr.why ? h("p", { class: "muted small" }, hr.why) : null,
      h("div", { class: "acts" }, go), o);
  }

  // What the office approved by itself in the last 48 h; one tap takes it back.
  function autoCard(a) {
    const kind = { perm: "Permission", ask: "Answered for you", proposal: "Started a proposal" }[a.kind] || a.kind;
    const acts = a.undone ? [] : [btn("Take back", "", (e) => api("POST", "/api/auto/undo", { id: a.id })
      .then((d) => { say(d.result); toast(clip(d.result, 60), null); }).catch((ex) => toast(ex.message, null)))];
    return card(`auto-${a.id}`, workerOf(a.role), `${kind}: ${a.text}`,
      `${nameOf(a.role)}${a.undone ? " · taken back" : ""}`, a.t, null, acts, null);
  }
  function inboxSheet() {
    const lay = Inbox.layout(inboxItems()), items = Inbox.flat(lay);   // the display order: J/K follow it
    rowItems = new Map(items.map((i) => [i.key, i]));
    const older = (state.done || []).filter((d) => d.status !== "new").slice(0, 20), jobs = state.jobs || [];
    const working = state.workers.filter((w) => w.status === "working");
    const np = permQueue().length;
    head(portrait({ id: "ben" }, 56), "Inbox", items.length ? `${items.length} waiting` : null);
    const blocksOf = (list0) => {
      const blocks = [], seen = new Set();
      for (const it of list0) {
        if (!it.group) { blocks.push(row(it)); continue; }
        if (seen.has(it.group)) continue;
        seen.add(it.group);
        blocks.push(groupBlock(it.group, list0.filter((x) => x.group === it.group)));
      }
      return blocks;
    };
    const head2 = (t, n) => h("h3", { class: "ihead" }, t, h("span", { class: "count" }, String(n)));
    const nDrafts = lay.drafts.reduce((n, g) => n + g.items.length, 0);
    const list = items.length ? h("div", { class: "ilist" },
      ...(lay.decisions.length ? [head2("Decisions", lay.decisions.length), ...blocksOf(lay.decisions)] : []),
      ...(lay.missing.length ? [head2("Missing inputs", lay.missing.length), ...lay.missing.map(row)] : []),
      ...(nDrafts ? [head2("Outward drafts", nDrafts), ...lay.drafts.flatMap((g) =>
        [h("h4", { class: "ihead-sub" }, g.channel, h("span", { class: "count" }, String(g.items.length))), ...g.items.map(row)])] : []))
      : h("div", { class: "clear" }, svgIcon("M5 12.5l4.5 4.5L19 7.5"), h("p", {}, "All clear"));
    const workingList = working.length ? h("div", { class: "ilist" }, head2("Working", working.length),
      ...working.map((w) => card(`wk-${w.id}`, w, taskTitle(w.task || ""), `Waiting for the run to finish · ${w.label || "working"}`,
        w.started, () => openDog(w.id), [], null))) : null;
    const auto = state.auto_recent || [];
    const g = state.gate || {};
    return [np > 1 || items.length > 1 ? h("div", { class: "acts" },
      items.length > 1 ? btn("Decide one at a time", "btn-primary", () => openDeck()) : null,
      np > 1 ? btn(`Allow ${np} one by one`, "", () => openPerms()) : null) : null, list,
      h("p", { class: "keys muted small" }, "J K move · A approve (a draft only after it has been in view a moment, one at a time) · R reject · Enter takes the suggestion on a decision · E open"),
      workingList,
      section("history", "History", older.length + auto.length + jobs.length,
        older.length ? section("recent", "Done, accepted by the office", older.length, ...older.map(doneCard)) : null,
        auto.length ? section("auto", "Recently auto-approved", auto.length, ...auto.map(autoCard)) : null,
        jobs.length ? section("prs", "Office PRs", jobs.length, ...jobs.map((j) => card(`j-${j.id}`, workerOf(j.role), j.branch,
          `${nameOf(j.role)} · ${j.state.replace("_", " ")}`, null, j.why ? h("p", {}, j.why) : null,
          j.pr_url ? [h("a", { class: "btn", href: j.pr_url, target: "_blank", rel: "noopener noreferrer" }, "Open PR")] : []))) : null,
        section("digest", "Digest", null,
          h("p", { class: "muted" }, g.open ? `Self-start on until ${(state.usage || {}).limit}% of the plan.` : `Self-start stopped: ${g.why}.`),
          state.digest ? h("div", { class: "text digest" }, state.digest.text) : h("p", { class: "empty" }, "The first digest is written at 08:00.")))];
  }

  // ---------- one card at a time (Ben 2026-12-31: "doesn't feel easily navigatable on the phone") ----------
  // Everything that needs Ben on one path: the whole question, who asks and why, and the answers as big buttons. A tap
  // decides, the next card comes up, Undo stays five seconds. "Later" sends a card to the back. Outward drafts keep
  // their rule: the buttons come after the whole text, and a draft counts as read only once its end was on screen.
  const permCardKey = (g) => `card-${g.key}`;
  function deckItems(dk) {
    if (!state) return [];
    const perms = PermQ.queue(state.workers, gone, []).map((g) => ({ key: permCardKey(g), type: "permcard", g, w: g.who[0].w }));
    return Inbox.deck(inboxItems(), perms, dk && dk.cur, dk && dk.skipped);
  }
  function openDeck(key) {
    flushUndo();
    const m = /^perm-(.+)-[^-]+$/.exec(key || "");
    const g = m && PermQ.queue(state.workers, gone, []).find((x) => x.who.some((y) => y.w.id === m[1]));
    sheet.pq = { done: 0, skipped: [], dir: 0, cleared: false };
    sheet.dk = { cur: g ? permCardKey(g) : key || null, skipped: [], handled: new Set(), shown: null, at: 0, write: null };
    openSheet("deck", null, null);
  }
  function deckLater(item) {
    const dk = sheet.dk;
    flushUndo();
    dk.cur = null;
    dk.skipped = [...dk.skipped.filter((k) => k !== item.key), item.key];
    say("Moved to the end"); sheet.sig = ""; renderSheet();
  }
  // One question, one version of a draft: when its text changes, the card starts over (pick, reading, settling).
  const deckId = (item) => item.gk || (item.type === "queue" ? seenKey(item) : item.key);
  const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
  function deckSheet() {
    const dk = sheet.dk, q = deckItems(dk), item = q[0];
    const done = dk.handled.size + sheet.pq.done, total = done + q.length;
    const was = $("sheet-body").querySelector(".dk-card");
    if (was) dk.top = was.scrollTop;
    head(h("span", { class: "dk-count" }, item ? `${done + 1} of ${total}` : "Done"), "Needs you", null,
      btn("See all", "", () => { flushUndo(); openInbox(); }));
    $("sheet-title").classList.add("vh");
    const bar = h("progress", { class: "dk-bar", max: Math.max(total, 1), value: done, "aria-label": "Decided" });
    if (!item || dk.late1) return deckEnd(bar, item, done);
    dk.cur = item.key;
    const fresh = dk.shown !== deckId(item);
    if (fresh) {
      dk.shown = deckId(item); dk.at = performance.now(); dk.write = dk.pick = null; dk.fresh = true;
    }
    const on = (fn) => () => { if (Inbox.settled(dk.at, performance.now())) fn(); };
    const later = { btn: "Later", label: "Later", kind: "later", need: q.length > 1 ? null : "Nothing else is waiting", run: () => deckLater(item) };
    const v = deckCard(item, on);
    v.no = v.no || later;
    const act = (dir) => {
      const side = dir > 0 ? v.yes() : v.no;
      if (side.need) { toast(side.need, null); return; }
      deckFly(dir);
      dk.last = { key: item.key, dir };
      side.run();
    };
    const from = fresh && dk.back ? (dk.back > 0 ? " dk-from-r" : " dk-from-l") : fresh && done + dk.skipped.length ? " dk-in" : "";
    if (fresh) dk.back = 0;
    const card = h("article", { class: `dk-card${from}`, "data-deck": item.key },
      h("div", { class: "dk-who" }, item.w ? portrait(item.w, 40) : null,
        h("p", {}, h("strong", {}, v.who), h("small", {}, [v.kind, item.t ? ago(item.t) : ""].filter(Boolean).join(" · ")))),
      h("h3", { class: "dk-title", tabindex: "-1" }, v.title), ...v.body);
    card.addEventListener("scroll", draftEnd, { passive: true });
    const stamp = h("p", { class: "dk-stamp", "aria-hidden": "true" });
    const why = rejectBlock(item), y = v.yes();
    if (!why) deckSwipe(card, stamp, item, v, act);
    const side = (s, dir, cls) => h("button", { type: "button", class: `btn ${cls}`, "aria-disabled": s.need ? "true" : null, on: { click: on(() => act(dir)) } },
      dir < 0 ? svgIcon("M19 12H5M11 6l-6 6 6 6") : null, h("span", {}, s.btn), dir > 0 ? svgIcon("M5 12h14M13 6l6 6-6 6") : null);
    return [bar, h("div", { class: `dk-stage${q.length > 1 ? " dk-more" : ""}` }, card, stamp),
      h("div", { class: "dk-acts" }, ...(why ? [why, btn("Cancel", "", () => { sheet.reject = null; sheet.sig = ""; renderSheet(); })]
        : [side(v.no, -1, v.no === later ? "dk-later" : "btn-danger"),
          v.no === later || later.need ? null : btn("Later", "dk-later", on(() => { deckFly(-1); deckLater(item); })),
          y.btn ? side(y, 1, "btn-good dk-yes") : null]))];
  }
  // Nothing left to decide, or an alert about something that was decided meanwhile (dk.late1). It says what is still open,
  // and another card only comes up on a tap, so nobody decides the wrong thing.
  function deckEnd(bar, item, done) {
    const dk = sheet.dk, hands = ((state.overview || {}).needs_ben || {}).inputs_n || 0;
    dk.shown = null;
    const at = nextRound(((state.attn || {}).windows || ""), new Date());
    const lines = dk.late1 ? [] : [done ? `${done} decided just now.` : "", at ? `The next round of questions comes at ${at}.` : ""].filter(Boolean);
    return [bar, h("div", { class: "dk-end" }, dogPic(), h("h3", {}, dk.late1 ? "That one is already decided" : done ? "All decided" : "Nothing to decide"),
      ...lines.map((t) => h("p", { class: "muted" }, t)),
      dk.late1 && item ? btn("Next decision", "btn-primary btn-big btn-wide", () => { dk.late1 = false; sheet.sig = ""; renderSheet(); })
        : hands ? btn(`${hands} step${hands === 1 ? "" : "s"} need${hands === 1 ? "s" : ""} your hands`, "btn-primary btn-big btn-wide", () => {
          goTab("home");
          const s = ovHost.querySelector(".hm-hands");
          if (s) s.scrollIntoView({ block: "start" });
        }) : btn("Home", "btn-big btn-wide", () => goTab("home")))];
  }
  function nextRound(spec, d) {
    const now1 = d.getHours() * 60 + d.getMinutes();
    const all = String(spec).split(",").map((s) => s.split(":").map(Number)).filter((p) => p.length === 2 && p.every(Number.isFinite));
    if (!all.length) return "";
    const [hh, mm] = all.find((p) => p[0] * 60 + p[1] > now1) || all[0];
    return new Date(2000, 0, 1, hh, mm).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  }
  // The decided card leaves by the side it was sent to. It is a copy, so the next card is there at once.
  function deckFly(dir) {
    const c = $("sheet-body").querySelector(".dk-card");
    if (!c || calm() || !c.animate) return;
    const r = c.parentNode.getBoundingClientRect(), g = c.cloneNode(true), at = c.style.transform || "none";
    g.querySelectorAll("[data-keep], [data-draft]").forEach((n) => { n.removeAttribute("data-keep"); n.removeAttribute("data-draft"); });
    g.className = "dk-card dk-ghost"; g.inert = true; g.setAttribute("aria-hidden", "true"); g.removeAttribute("data-deck");
    Object.assign(g.style, { left: `${r.left}px`, top: `${r.top}px`, width: `${r.width}px`, height: `${c.offsetHeight}px` });
    dlg.appendChild(g);
    g.scrollTop = c.scrollTop;
    const gone1 = () => g.remove();
    g.animate([{ transform: at }, { transform: `translateX(${dir * (r.width + 80)}px) rotate(${dir * 9}deg)` }], { duration: 220, easing: "cubic-bezier(0.3, 0.6, 0.6, 1)" })
      .finished.then(gone1, gone1);
  }
  // Drag the card: it follows the finger, the stamp says in words what letting go does, and nothing happens before that.
  function deckSwipe(card, stamp, item, v, act) {
    const dk = sheet.dk, id = deckId(item);
    let p = null;
    const side = (dx) => (dx > 0 ? v.yes() : v.no);
    const speed = () => { const a = p.track[0], z = p.track[p.track.length - 1]; return z.t > a.t ? (z.x - a.x) / (z.t - a.t) : 0; };
    const show = (dx) => {
      const s = side(dx), w = card.offsetWidth, far = s.need ? Math.sign(dx) * 36 * (1 - Math.exp(-Math.abs(dx) / 90)) : dx;
      card.style.transform = `translateX(${far}px) rotate(${calm() ? 0 : Math.max(-5, Math.min(5, (far / w) * 8))}deg)`;
      stamp.textContent = s.need || s.label;
      stamp.dataset.side = s.need ? "locked" : dx > 0 ? "yes" : s.kind || "no";
      stamp.classList.toggle("armed", !s.need && !!Inbox.swiped(dx, w, 0, false));
      stamp.style.opacity = Math.min(1, Math.abs(dx) / 48);
      pull(s.need ? 0 : Math.min(1, Math.abs(dx) / (w * 0.42)), stamp.dataset.side);
    };
    // How far the card is from going, 0 to 1: the next card rises behind it and the edge takes the colour of the answer.
    const pull = (x, tone) => { const s = card.parentNode; if (!s) return; s.style.setProperty("--pull", x.toFixed(3)); if (tone) s.dataset.tone = tone; };
    const settle = (back) => {
      const was = card.style.transform;
      p = null; dk.drag = false;
      card.classList.remove("dragging"); stamp.style.opacity = 0;
      if (back) pull(0);
      if (!back) return;
      card.style.transform = "";
      if (!calm() && card.animate) card.animate([{ transform: was }, { transform: "none" }], { duration: 260, easing: "cubic-bezier(0.22, 1, 0.36, 1)" });
      if (dk.late) { dk.late = false; renderSheet(); }
    };
    const stop = () => { if (!p) return; if (p.on) settle(true); else p = null; };
    card.addEventListener("pointerdown", (e) => {
      if (p) { stop(); return; }                           // a second finger calls it off
      if (e.pointerType === "mouse" || !e.isPrimary || e.target.closest("input, textarea, select")) return;
      if (Inbox.fromEdge(e.clientX, innerWidth) || !Inbox.settled(dk.at, performance.now())) return;
      p = { id: e.pointerId, x: e.clientX, y: e.clientY, on: false, track: [] };
    });
    card.addEventListener("pointermove", (e) => {
      if (!p || e.pointerId !== p.id) return;
      if (!p.on) {
        const way = Inbox.axis(e.clientX - p.x, e.clientY - p.y);
        if (!way) return;
        if (way === "y") { p = null; return; }
        p.on = true; p.x = e.clientX; dk.drag = true; dk.late = false;
        try { card.setPointerCapture(p.id); } catch (err) { /* a pointer the browser no longer tracks */ }
        card.classList.add("dragging");
        if (document.activeElement && card.contains(document.activeElement)) document.activeElement.blur();
      }
      p.track = [...p.track.filter((s) => e.timeStamp - s.t <= 80), { x: e.clientX, t: e.timeStamp }];
      show(e.clientX - p.x);
    });
    card.addEventListener("pointerup", (e) => {
      if (!p || e.pointerId !== p.id) return;
      if (!p.on) { p = null; return; }
      const noClick = (ev) => { ev.preventDefault(); ev.stopPropagation(); };
      card.addEventListener("click", noClick, { capture: true });              // the tap the browser makes of a drag
      setTimeout(() => card.removeEventListener("click", noClick, { capture: true }), 350);
      p.track = [...p.track.filter((s) => e.timeStamp - s.t <= 80), { x: e.clientX, t: e.timeStamp }];
      const dx = e.clientX - p.x, s = side(dx), dir = s.need ? 0 : Inbox.swiped(dx, card.offsetWidth, speed(), s.kind === "later");
      const now1 = dir && deckItems(dk)[0];
      if (!dir || !now1 || deckId(now1) !== id) {          // let go too early, locked, or the item changed meanwhile
        settle(true);
        if (dir) toast("This one just changed, so nothing was sent", null);
        return;
      }
      settle(false); dk.late = false;
      act(dir);
      if (card.isConnected) card.style.transform = "";
    });
    card.addEventListener("pointercancel", stop);
    card.addEventListener("lostpointercapture", stop);
  }
  // Right after a card is drawn: a new one starts at its top with the focus on its title.
  function deckDrawn() {
    const dk = sheet.dk, card = $("sheet-body").querySelector(".dk-card");
    if (!card) return;
    card.scrollTop = dk.fresh ? 0 : dk.top || 0;
    if (dk.fresh) {
      dk.fresh = false;
      card.querySelector(".dk-title").focus({ preventScroll: true });
    }
    draftEnd();
  }
  // A draft's card opens at its top, so it has been read once its last line came on screen (and stayed a moment).
  function draftEnd() {
    const card = sheet.kind === "deck" && $("sheet-body").querySelector(".dk-card"), box = card && card.querySelector("[data-draft]");
    if (!box) return;
    const k = box.dataset.draft, dk = sheet.dk;
    if (box.getBoundingClientRect().bottom > card.getBoundingClientRect().bottom + 1) { dk.end = dk.endKey = null; return; }
    if (dk.endKey !== k) { dk.endKey = k; dk.end = performance.now(); }
  }
  // -> { who, kind, title, body, yes(), no }: the two sides a card can go. A side is { btn, label (the stamp), run, need }:
  // need says what is missing, and while it does that side is locked. Without no, left is "Later".
  function deckCard(item, on) {
    const who = item.w ? item.w.name : "Office", dk = sheet.dk;
    const pick = (label) => () => { dk.pick = label; sheet.sig = ""; renderSheet(); };
    // choices: [{ label, effect, rec }]; tapping one only selects it
    const choose = (list, name) => h("div", { class: "dk-opts", role: "group", "aria-label": name }, ...list.map((o) =>
      h("button", { class: "dk-opt", type: "button", "aria-pressed": dk.pick === o.label ? "true" : "false", on: { click: on(pick(o.label)) } },
        h("span", {}, o.label, o.rec ? h("em", {}, "Suggested") : null), o.effect ? h("small", {}, o.effect) : null)));
    const then = (t) => h("p", { class: "dk-then" }, t);
    if (item.type === "ask") {
      const w = item.w, c = w.ask_ctx || {};
      const opts = (c.options || []).length ? c.options : item.say ? [{ label: item.say }] : [];
      const ta = h("textarea", { rows: 3, "data-keep": `deck-${item.gk}`, "aria-label": `Reply to ${w.name}`, placeholder: "Write a reply",
        on: { focus: () => { if (dk.pick) { dk.pick = null; sheet.sig = ""; renderSheet(); } },
          input: (e) => { const b = $("sheet-body").querySelector(".dk-yes"); if (b) b.setAttribute("aria-disabled", e.target.value.trim() ? "false" : "true"); } } });
      const box = () => [...$("sheet-body").querySelectorAll(".dk-write textarea")].find((n) => n.dataset.keep === `deck-${item.gk}`);   // one question's text is not the next one's
      const im = imageBox(ta, null), write = dk.write === item.key || !opts.length;
      const show = () => { dk.write = item.key; dk.pick = null; sheet.sig = ""; renderSheet();
        const t = box(); if (t) { t.focus(); t.scrollIntoView({ block: "center" }); } };
      const typed = () => { const t = box(); return t ? t.value.trim() : ""; };
      const send = () => { const t = typed(); if (t) answer(item, t); else toast("Write a reply first", null); };
      return { who, kind: "Question", title: item.line, body: [
        c.why ? h("p", { class: "dk-text" }, c.why) : null,
        w.ask_cmds ? cmdBlocks(w.ask_cmds.commands, w.ask_cmds.check, w.ask_cmds.done, w.ask_cmds, w.name) : null,
        opts.length ? choose(opts.map((o, i) => ({ ...o, rec: i === 0 && opts.length > 1 })), "Answers") : null,
        write ? h("div", { class: "dk-write" }, ta, im.strip, im.file, h("div", { class: "dk-row" }, im.pick, btn("Send reply", "btn-primary", on(send))))
          : h("button", { class: "linkish", type: "button", on: { click: on(show) } }, "Write my own reply"), askFound(w, true)],
        yes: () => (dk.pick ? { btn: "Confirm", label: `Answer: ${clip(dk.pick, 70)}`, run: () => answer(item, dk.pick) }
          : typed() ? { btn: "Confirm", label: "Send my reply", run: send }
            : { btn: "Confirm", need: opts.length ? "Pick an answer first" : "Write a reply first" }) };
    }
    if (item.type === "permcard") {
      const g = item.g, c = permChoices(g), x = g.who[0], pat = (c.primary[2]) || g.pattern;
      const yes = [c.primary, ...c.small, c.wide].filter((ch) => ch && ch[1] !== "deny").sort((a, b) => (b[1] === "once") - (a[1] === "once"));
      const name = (ch) => (ch[1] === "once" ? "Allow once" : ch[0]);
      const list = yes.map((ch) => ({ label: name(ch), effect: ch[1] === "once" ? "For this task only." : ch === c.wide ? "Wider than what was asked for, from now on." : "From now on, without asking." }));
      const got = yes.find((ch) => name(ch) === dk.pick);
      return { who: g.who.map((y) => y.w.name).join(", "), kind: "Permission", title: g.ok ? "May I run this?" : "This one can only be denied", body: [
        h("code", { class: "pq-pat" }, pat),
        pat !== g.pattern ? h("p", { class: "muted small" }, `Asked for ${g.pattern}`) : null,
        x.cmd ? h("pre", { class: "dk-cmd" }, x.cmd) : null,
        h("p", { class: "dk-text" }, g.blocked ? g.why : !g.ok ? g.why : `For: ${(x.task || "").split("\n")[0]}`),
        list.length ? choose(list, "How to allow it") : null],
        yes: () => (got ? { btn: name(got), label: name(got), run: () => permDecide(g, got) }
          : { btn: list.length ? "Allow" : null, need: list.length ? "Pick how to allow it first" : "This one can only be denied" }),
        no: { btn: "Deny", label: "Deny", run: () => permDecide(g, ["Deny", "deny"]) } };
    }
    const no = { btn: "Reject", label: "Reject", run: () => decide([item], "reject") };
    const ok = () => ({ btn: "Approve", label: "Approve", run: () => decide([item], "approve") });
    if (item.type === "idea") {
      const p = item.p, own = Inbox.ownerOf(item), busyAsk = inboxItems().map((i) => i.type === "ask" && i.w).find((w) => w && w.id === own);
      return { who, kind: "Idea", title: item.line, body: [
        p.text && p.text !== p.title ? h("p", { class: "dk-text" }, plain(p.text, 3000)) : null,
        h("label", { class: "field" }, h("span", {}, "Who does it"), ownerSelect(item)),
        busyAsk ? h("p", { class: "dk-note" }, `${busyAsk.name} still has a question open. Approving this closes it, so answer that one first.`) : null,
        then(`Approve: ${own ? nameOf(own) : "the worker you pick"} gets this as a task. Reject: it is dropped.`),
        p.held_why ? h("p", { class: "muted small" }, `Why it came to you: ${p.held_why}`) : null, trialNote(p)],
        yes: () => (own ? { ...ok(), btn: approveWord(item), label: approveWord(item) } : { btn: "Approve", need: "Pick who does it first" }), no };
    }
    if (item.type === "done") {
      const d = item.d, pr = d.pr && d.pr.url;
      return { who, kind: d.ok === false ? "The run failed" : "Finished work", title: d.needs_ben || item.line, body: [
        d.needs_ben ? h("p", { class: "muted small" }, item.line) : null,
        d.pr || d.branch ? h("p", {}, prBadgeEl(d.pr || {}), " ", pr ? h("a", { href: pr, target: "_blank", rel: "noopener noreferrer" }, `Open PR ${d.pr.number || ""}`) : d.branch) : null,
        d.manager ? h("p", { class: "dk-note" }, clip(String(d.manager), 400)) : null,
        d.cmd_view ? cmdBlocks(d.commands, d.check, d.id, d.cmd_view, who) : null,
        h("p", { class: "dk-text" }, plain(d.text, 3000)),
        then(`Approve: you accept the result. Reject: ${pr ? "its open pull request is closed." : "it is marked rejected."}`)], yes: ok, no };
    }
    const q = item.q;
    if (!Inbox.isOutward(item)) return { who, kind: "Queue item", title: item.line, body: [
      h("p", { class: "muted small" }, [item.meta, q.expires ? `expires ${q.expires}` : ""].filter(Boolean).join(" · ")),
      q.body ? h("p", { class: "dk-text" }, q.body) : null], yes: ok, no };
    // An email or a post goes out to people: read to its end, then press its button. A swipe can reject it, never approve it.
    const v = Inbox.draftView(q);
    const box = h("div", { class: "draft-box" }, h("pre", { class: "draft-text", tabindex: "0", "aria-label": "Draft text" }, v.content));
    box.dataset.draft = seenKey(item);
    const go = () => {
      draftEnd();
      const g = Inbox.approveGate(item, { now: performance.now(), seenSince: dk.endKey === seenKey(item) ? dk.end : null, armed: true });
      if (!g.ok) { toast("Not approved yet: read the draft to its end first", null); return; }
      deckFly(1); dk.last = { key: item.key, dir: 1 };
      decide([item], "approve");
    };
    const copy = v.copyLabel ? btn(v.copyLabel, "", () => (navigator.clipboard ? navigator.clipboard.writeText(v.content) : Promise.reject(new Error("no clipboard")))
      .then(() => toast("Comment copied", null)).catch(() => toast("Could not copy; select the text above", null))) : null;
    return { who, kind: `${v.channel} draft`, title: q.target || q.id, body: [
      h("dl", { class: "draft-meta" }, v.account ? [h("dt", {}, "Account"), h("dd", {}, v.account)] : null,
        v.destination ? [h("dt", {}, v.email ? "To" : "Where"), h("dd", {}, v.destination)] : null), box,
      v.clipped ? h("p", { class: "muted small" }, "Too long to check here: open it in the queue") : btn(v.approveLabel, "btn-good btn-big", on(go)),
      copy || v.openLabel ? h("div", { class: "dk-row" }, copy, v.openLabel ? h("a", { class: "btn", href: v.url, target: "_blank", rel: "noopener noreferrer" }, v.openLabel) : null) : null],
      yes: () => ({ btn: null, need: "Use the button under the text" }), no };
  }
  dlg.addEventListener("keydown", (e) => {        // one press is one decision here too
    if (sheet.kind === "deck" && e.target.closest("button") && PermQ.held(e.key, e.repeat)) e.preventDefault();
  });

  // ---------- the permission queue (Ben 2026-12-13: "one tap, a list of all of them that automatically go to the
  // next one"). One card per pattern, the same pattern from several workers is one card; a tap decides at once and
  // slides to the next; the calls go out when the 5-second undo window closes. The server checks every grant again.
  function permQueue() {
    return state ? PermQ.queue(state.workers, gone, (sheet.pq && sheet.pq.skipped) || []) : [];
  }
  function permBadge() {           // one "Needs you" count in the top bar (Ben 2026-12-13); a tap lowers it at once
    const n = inboxItems().length, pb = $("btn-perms");
    pb.hidden = !n;
    pb.textContent = `${n > 99 ? "99+" : n} need you`;
    pb.setAttribute("aria-label", `${n} ${n === 1 ? "item needs" : "items need"} you. Open the inbox.`);
  }
  function openPerms() {
    sheet.pq = { done: 0, skipped: [], dir: 0, cleared: false };
    openSheet("perms", null, null);
    const b = $("sheet-body").querySelector(".pq-primary");
    if (b) b.focus({ preventScroll: true });
  }
  const permChoices = (g) => PermQ.choices(g);
  function permDecide(g, choice) {
    if (!g || !choice) return;
    const [label, action, pattern, confirm] = choice;
    flushUndo();
    const keys = g.who.map((x) => `pq:${x.w.id}|${g.pattern}`);
    keys.forEach((k) => gone.add(k));
    sheet.pq.done += 1; sheet.pq.dir = action === "deny" ? -1 : 1;
    sheet.pq.skipped = sheet.pq.skipped.filter((k) => k !== g.key);
    const run = async () => {
      const res = await Promise.allSettled(g.who.map((x) => api("POST", `/api/perm/${action}`,
        { role: x.w.id, pattern: action === "deny" ? undefined : pattern, source: g.pattern, confirm: !!confirm })));
      const bad = res.filter((r) => r.status === "rejected");
      if (bad.length) {
        keys.forEach((k, n) => { if (res[n].status === "rejected") gone.delete(k); });
        const why = bad[0].reason.message;
        say(`Not done: ${why}`); toast(`Not done: ${clip(why, 60)}`, null);
      }
      sheet.sig = ""; renderSheet();
    };
    const names = g.who.map((x) => x.w.name).join(", ");
    const text = `${label === "Deny" ? "Denied" : action === "once" ? "Allowed once" : "Always allowed"}: ${clip(pattern || g.pattern, 40)}`;
    undo = { keys, run, timer: setTimeout(flushUndo, 5000), pq: g.key };
    toast(text, () => { sheet.pq.done = Math.max(0, sheet.pq.done - 1); sheet.pq.dir = 0; undoNow(); });
    say(`${text} for ${names}`);
    sheet.sig = ""; renderSheet();
    const b = $("sheet-body").querySelector(".pq-primary");
    if (b) b.focus({ preventScroll: true });
  }
  function permBatch(groups) {      // "Allow all N": every card of one family, always, with one undo
    flushUndo();
    const calls = groups.flatMap((g) => { const ch = permChoices(g); return g.who.map((x) => ({ g, x, ch })); });
    const keys = calls.map(({ g, x }) => `pq:${x.w.id}|${g.pattern}`);
    keys.forEach((k) => gone.add(k));
    sheet.pq.done += groups.length; sheet.pq.dir = 1;
    const run = async () => {
      const res = await Promise.allSettled(calls.map(({ g, x, ch }) => api("POST", "/api/perm/always",
        { role: x.w.id, pattern: ch.primary[2], source: g.pattern, confirm: !!ch.primary[3] })));
      res.forEach((r, n) => { if (r.status === "rejected") gone.delete(keys[n]); });
      const bad = res.filter((r) => r.status === "rejected");
      if (bad.length) { say(`Not done: ${bad[0].reason.message}`); toast(`Not done: ${clip(bad[0].reason.message, 60)}`, null); }
      sheet.sig = ""; renderSheet();
    };
    undo = { keys, run, timer: setTimeout(flushUndo, 5000) };
    toast(`Always allowed ${groups.length}`, () => { sheet.pq.done = Math.max(0, sheet.pq.done - groups.length); sheet.pq.dir = 0; undoNow(); });
    say(`Always allowed ${groups.length} permissions`);
    sheet.sig = ""; renderSheet();
  }
  function permSkip(g) {             // to the back of the queue; it comes round again
    if (!g || permQueue().length < 2) return;
    sheet.pq.dir = -1;
    sheet.pq.skipped = [...sheet.pq.skipped.filter((k) => k !== g.key), g.key];
    sheet.sig = ""; renderSheet();
    say(`Skipped ${g.pattern}`);
  }
  function permsSheet() {
    const q = permQueue(), pq = sheet.pq || (sheet.pq = { done: 0, skipped: [], dir: 0 });
    head(portrait({ id: "ben" }, 56), "Permissions", q.length ? `${pq.done + 1} of ${pq.done + q.length}` : null);
    if (!q.length) {
      if (!pq.cleared) { pq.cleared = true; setTimeout(() => { if (sheet.kind === "perms" && !permQueue().length) closeSheet(); }, 1400); }
      return [h("div", { class: "clear" }, svgIcon("M5 12.5l4.5 4.5L19 7.5"), h("p", {}, "All clear"))];
    }
    pq.cleared = false;
    const g = q[0], c = permChoices(g), x = g.who[0], fam = PermQ.batch(q, g);
    const card = h("article", { class: `pq-card${pq.dir > 0 ? " in-right" : pq.dir < 0 ? " in-left" : ""}`, "aria-labelledby": "pq-who" },
      h("div", { class: "pq-who" }, h("div", { class: "pq-pics" }, ...g.who.slice(0, 3).map((y) => portrait(y.w, 64))),
        h("h3", { id: "pq-who" }, g.who.map((y) => y.w.name).join(", "))),
      h("code", { class: "pq-pat" }, c.primary[2] && c.primary[2] !== g.pattern ? c.primary[2] : g.pattern),
      c.primary[2] && c.primary[2] !== g.pattern ? h("p", { class: "muted small" }, `Asked for ${g.pattern}`) : null,
      x.cmd ? h("pre", { class: "pq-cmd" }, clip(x.cmd, 220)) : null,
      h("p", { class: "pq-why" }, g.blocked ? g.why : !g.ok ? `Never grantable: ${g.why}` : `For: ${clip((x.task || "").split("\n")[0], 110)}`),
      h("div", { class: "pq-acts" },
        btn(c.primary[0], `btn-big pq-primary ${c.primary[1] === "deny" ? "btn-danger" : "btn-good"}`, () => permDecide(g, c.primary)),
        c.small.length ? h("div", { class: "pq-small" }, ...c.small.map((s) => btn(s[0], s[1] === "deny" ? "btn-danger" : "", () => permDecide(g, s)))) : null,
        c.wide ? h("button", { class: "linkish", type: "button", on: { click: () => permDecide(g, c.wide) } }, c.wide[0]) : null,
        fam.length > 1 ? btn(`Allow all ${fam.length}`, "btn-good pq-all", () => permBatch(fam)) : null),
      fam.length > 1 ? h("p", { class: "muted small" }, `Same command for ${fam.length} cards: ${fam.map((x) => clip(PermQ.choices(x).primary[2] || x.pattern, 48)).join(", ")}`) : null);
    pq.dir = 0;
    permSwipe(card, g, c);
    return [card, h("p", { class: "keys muted small" }, "A always · O once · D deny · arrows skip · Esc close")];
  }
  function permSwipe(el0, g, c) {
    let x0 = null, y0 = 0, dx = 0, id = null;
    el0.addEventListener("pointerdown", (e) => {
      if (e.pointerType === "mouse" || e.target.closest("button")) return;
      x0 = e.clientX; y0 = e.clientY; dx = 0; id = e.pointerId;
    });
    el0.addEventListener("pointermove", (e) => {
      if (x0 === null || e.pointerId !== id) return;
      dx = e.clientX - x0;
      if (Math.abs(e.clientY - y0) > 24 && Math.abs(dx) < 24) { x0 = null; el0.style.removeProperty("--dx"); return; }
      if (Math.abs(dx) > 8) { try { el0.setPointerCapture(id); } catch (err) { /* gone */ } el0.classList.add("dragging"); el0.style.setProperty("--dx", `${dx}px`); }
    });
    const reset = () => { x0 = null; el0.classList.remove("dragging"); el0.style.removeProperty("--dx"); };
    el0.addEventListener("pointerup", () => {
      if (x0 === null) return;
      const d = dx; reset();
      if (d > 96 && c.primary[1] !== "deny") permDecide(g, c.primary);   // right: always (or the narrowed always)
      else if (d < -96) permSkip(g);             // left: skip to the next card
    });
    el0.addEventListener("pointercancel", reset);
  }
  dlg.addEventListener("keydown", (e) => {
    if (sheet.kind !== "perms" || e.metaKey || e.ctrlKey || e.altKey || e.target.closest("input, textarea, select")) return;
    if (PermQ.held(e.key, e.repeat)) { e.preventDefault(); return; }
    const g = permQueue()[0];
    if (!g) return;
    const c = permChoices(g), k = e.key.toLowerCase();
    const pick = (a) => [c.primary, ...c.small].find((x) => x[1] === a);
    if (k === "a" && pick("always")) { e.preventDefault(); permDecide(g, pick("always")); }
    else if (k === "o" && pick("once")) { e.preventDefault(); permDecide(g, pick("once")); }
    else if (k === "d" && pick("deny")) { e.preventDefault(); permDecide(g, pick("deny")); }
    else if (["arrowright", "arrowleft", "arrowdown", "arrowup"].includes(k) && !e.target.closest(".pq-small")) { e.preventDefault(); permSkip(g); }
  });

  // ---------- the Log (Ben 2026-12-13): an hourly digest, stored and never pushed. Newest first; today open, older
  // days folded; a marker where Ben last looked; an unread count on the clock in the top bar.
  let hoursList = [];
  const SEEN = "office.logSeen";
  function logBadge() {
    let seen = null;
    try { seen = localStorage.getItem(SEEN); } catch (e) { /* private mode: no memory, no badge */ }
    const n = Hours.unread(hoursList, seen), b = $("log-count");
    b.textContent = n > 99 ? "99+" : String(n);
    b.hidden = !n;
    $("btn-log").setAttribute("aria-label", n ? `Log, ${n} new ${n === 1 ? "hour" : "hours"}` : "Log: what happened each hour");
  }
  function loadHours() {
    return api("GET", "/api/digest/hours?limit=720").then((d) => {
      hoursList = d.hours || [];
      logBadge();
      if (sheet.kind === "log") { sheet.sig = ""; renderSheet(); }
    }).catch(() => {});
  }
  function openLog() {
    let seen = null;
    try { seen = localStorage.getItem(SEEN); } catch (e) { /* no memory */ }
    sheet.logSeen = seen;
    openSheet("log", null, null);
    loadHours().then(() => {
      try { if (hoursList[0]) localStorage.setItem(SEEN, hoursList[0].key); } catch (e) { /* no memory */ }
      logBadge();
    });
  }
  function logLine(ln) {
    const who = ln.role ? workerOf(ln.role) : null;
    return h("li", {},
      who ? h("button", { class: "linkish who", type: "button", on: { click: () => openDog(who.id) } }, who.name) : null,
      who ? " " : null, ln.text,
      typeof ln.url === "string" && /^https:\/\//.test(ln.url) ? h("a", { class: "pr-link", href: ln.url, target: "_blank", rel: "noopener noreferrer" }, ` PR ${ln.url.split("/").pop()}`) : null);
  }
  function hourCard(hr) {
    return h("article", { class: "hour" },
      h("h4", {}, `${String(hr.hour).padStart(2, "0")}:00`, h("span", { class: "muted small" }, ` · ${hr.runs} ${hr.runs === 1 ? "run" : "runs"}`)),
      ...hr.sections.map((s) => h("div", { class: "hour-sec" }, h("p", { class: "hour-title" }, s.title),
        h("ul", { class: "hour-lines" }, ...s.lines.slice(0, 12).map(logLine),
          s.lines.length > 12 ? h("li", { class: "muted" }, `and ${s.lines.length - 12} more`) : null))));
  }
  function logSheet() {
    head(h("span", { class: "head-ico" }, svgIcon("M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18z M12 7v5l3.5 2")), "Log",
      hoursList.length ? `${hoursList.length} hours stored, 30 days kept` : null);
    if (!hoursList.length) return [h("p", { class: "empty" }, "Nothing yet. Each hour with activity is written here a minute after it ends.")];
    const today = new Date().toLocaleDateString("en-CA"), seen = sheet.logSeen;
    let marked = !seen;
    return Hours.days(hoursList).map((d) => {
      const kids = [];
      for (const hr of d.hours) {
        if (!marked && hr.key <= seen) { marked = true; kids.push(h("p", { class: "seen-mark" }, "Since you last looked")); }
        kids.push(hourCard(hr));
      }
      const label = d.date === today ? "Today" : new Date(d.date + "T12:00").toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" });
      return h("details", { class: "log-day", "data-keep": `log-${d.date}`, ...(d.date === today ? { open: "" } : {}) },
        h("summary", {}, label, h("span", { class: "muted small" }, ` · ${d.hours.length} ${d.hours.length === 1 ? "hour" : "hours"}`)), ...kids);
    });
  }

  // Keys in the inbox: J/K move, A approves, R rejects, Enter takes the suggestion, E opens. Never while typing.
  dlg.addEventListener("keydown", (e) => {
    if (sheet.kind !== "inbox" || e.metaKey || e.ctrlKey || e.altKey) return;
    if (e.target.closest("input, textarea, select")) return;
    if (PermQ.held(e.key, e.repeat)) { e.preventDefault(); return; }
    const rows = [...$("sheet-body").querySelectorAll(".irow")];
    if (!rows.length) return;
    const cur = e.target.closest(".irow");
    const i = rows.indexOf(cur), item = cur && rowItems.get(cur.dataset.row);
    const k = e.key.toLowerCase();
    if (k === "j" || (k === "arrowdown" && cur === e.target)) { e.preventDefault(); rows[Math.min(i + 1, rows.length - 1)].focus(); }
    else if (k === "k" || (k === "arrowup" && cur === e.target)) { e.preventDefault(); rows[Math.max(i - 1, 0)].focus(); }
    else if (!item) return;
    else if (k === "a") {
      e.preventDefault();
      if (item.type === "perm") { takeRec(item); return; }
      if (Inbox.isOutward(item)) {
        const g = Inbox.approveGate(item, { now: performance.now(), seenSince: seen.since(seenKey(item)), repeat: e.repeat, armed: keys.armed() });
        if (!g.ok) { toast(`Not approved: ${g.why}`, null); return; }
        keys.spent();                                         // the next outward approve needs this key released first
      }
      decide([item], "approve");
    }
    else if (k === "r") { e.preventDefault(); if (item.type === "perm") permRow(item, "deny"); else if (item.type !== "ask") askReason(item); }
    else if (k === "e") { e.preventDefault(); expand(item); }
    else if (k === "enter" && e.target === cur) { e.preventDefault(); takeRec(item); }
  });

  function doneCard(d) {
    const w = workerOf(d.role);
    const st = { auto: "accepted", answered: "answered", approved: "approved", rejected: "rejected", "followed-up": "followed up" }[d.status] || d.status;
    const meta = `${nameOf(d.role)}${d.decided ? ` · decided for you: ${clip(d.decided.reply, 60)}` : ""}${d.ok ? "" : " · error"}${d.status !== "new" ? ` · ${st}` : ""}`;
    // Recent is read-only except for what can still change something: reject (closes an open PR) and follow up.
    const acts = d.status === "rejected" ? [] : [btn("Reject", "", () => api("POST", "/api/done/reject", { id: d.id })
      .then(() => toast("Rejected", null)).catch((e) => toast(e.message, null)))];
    return card(`d-${d.id}`, w, d.task, meta, d.t, detail({ type: "done", d }), acts, null);
  }

  // ---------- Add: a worker, a floor, or skills on a worker (page only, like Approve) ----------
  function addSheet() {
    head(h("span", { class: "head-ico", "aria-hidden": "true" }, svgIcon("M12 5v14M5 12h14")), "Add", null);
    const tabs = [["worker", "Worker"], ["floor", "Floor"], ["skills", "Skills"]];
    const bar = h("div", { class: "tabs", role: "tablist", "aria-label": "Add" }, ...tabs.map(([id, label]) =>
      h("button", { type: "button", role: "tab", class: "tab", "aria-selected": String(sheet.tab === id),
        on: { click: () => { sheet.tab = id; renderSheet(); } } }, label)));
    if (!grow) return [bar, h("p", { class: "empty" }, "Loading")];
    const panel = sheet.tab === "floor" ? addFloor() : sheet.tab === "skills" ? addSkills() : addWorker();
    return [bar, h("div", { role: "tabpanel", class: "tabpanel" }, ...panel)];
  }

  function field(label, input, hint) {
    return h("label", { class: "field" }, h("span", {}, label), input, hint ? h("small", {}, hint) : null);
  }
  function freeOf(id) { return ((grow.rooms || []).find((r) => r.id === id) || {}).free || 0; }

  function addWorker() {
    const o = out();
    const rooms = grow.rooms || [];
    const want = rooms.find((r) => r.id === sheet.arg && r.free > 0) || rooms.find((r) => r.free > 0);
    const floor = h("select", { "data-keep": "nw-room", required: "" }, ...rooms.map((r) =>
      h("option", { value: r.id, disabled: r.free > 0 ? null : "", selected: want && r.id === want.id ? "" : null },
        `${r.name}${r.free > 0 ? "" : " (full)"}`)));
    const name = h("input", { type: "text", "data-keep": "nw-name", maxlength: 24, autocomplete: "off", autocapitalize: "words", required: "" });
    const title = h("input", { type: "text", "data-keep": "nw-title", maxlength: 60, autocomplete: "off", required: "" });
    const brief = h("textarea", { rows: 4, "data-keep": "nw-brief", maxlength: 4000, required: "",
      placeholder: "What it does, what it must never do, where its work goes." });
    const access = h("div", { class: "seg", role: "radiogroup", "aria-label": "Access" }, ...[["reader", "Read"], ["editor", "Edit"], ["builder", "Build"]].map(([v, l]) =>
      h("label", { class: "seg-opt" }, h("input", { type: "radio", name: "nw-preset", value: v, "data-keep": `nw-p-${v}`, checked: v === "builder" ? "" : null,
        on: { change: () => syncGroups(groups) } }), h("span", {}, l))));
    const breed = h("select", { "data-keep": "nw-breed" }, ...grow.breeds.map((b) => h("option", { value: b }, BREED_LABEL[b] || b)));
    const outfit = h("select", { "data-keep": "nw-outfit" }, ...grow.outfits.map((x) => h("option", { value: x }, OUTFIT_LABEL[x] || x)));
    const persona = h("input", { type: "text", "data-keep": "nw-persona", maxlength: 160, autocomplete: "off", placeholder: "One line of character" });
    const groups = h("div", { class: "checks" }, ...grow.kit.map((g) => h("label", { class: "check" },
      h("input", { type: "checkbox", value: g.id, "data-keep": `nw-g-${g.id}` }), h("span", {}, g.label), h("small", {}, String(g.patterns.length)))));
    const skills = skillPicker("nw", []);
    const seeds = h("textarea", { rows: 3, "data-keep": "nw-seeds", placeholder: "One task per line" });
    syncGroups(groups, access);
    const create = btn("Create worker", "btn-primary btn-wide", () => {});
    create.addEventListener("click", act(create, o, async () => {
      const preset = (access.querySelector("input:checked") || {}).value || "builder";
      const on = [...groups.querySelectorAll("input:checked")].map((c) => c.value);
      const tools = grow.kit.filter((g) => on.includes(g.id)).flatMap((g) => g.patterns);
      const r = await api("POST", "/api/create/worker", { room: floor.value, name: name.value, title: title.value,
        brief: brief.value, preset, tools, breed: breed.value, outfit: outfit.value, persona: persona.value,
        skills: [...skills.querySelectorAll("input:checked")].map((c) => c.value),
        seeds: seeds.value.split("\n").map((s) => s.trim()).filter(Boolean) });
      pending = { worker: r.id, room: r.room };   // the new state may already be here: settle after closing
      for (const n of $("sheet-body").querySelectorAll("[data-keep^='nw-']")) if (n.type !== "radio" && n.type !== "checkbox") n.value = "";
      closeSheet();
      setTimeout(settlePending);
      return null;
    }));
    return [
      field("Floor", floor), field("Name", name), field("Job", title), field("What it does", brief),
      h("div", { class: "field" }, h("span", {}, "Access"), access,
        h("small", { class: "muted" }, "Read looks only. Edit also changes files. Build also runs tests and commits on its own branch.")),
      section("nw-more", "More", null, field("Breed", breed, "Golden until a painting exists"), field("Outfit", outfit),
        field("Persona", persona), h("div", { class: "field" }, h("span", {}, "Tools"), groups),
        h("div", { class: "field" }, h("span", {}, "Skills"), skills), field("First tasks", seeds)),
      create, o];
  }
  // The access preset sets the tool groups; the groups can then be changed one by one under More.
  function syncGroups(groups, access) {
    access = access || $("sheet-body").querySelector(".seg");
    const preset = ((access && access.querySelector("input:checked")) || {}).value || "builder";
    const on = grow.presets[preset] || [];
    for (const c of groups.querySelectorAll("input")) c.checked = on.includes(c.value);
  }

  function skillPicker(key, chosen) {
    const filter = h("input", { type: "search", "aria-label": "Filter skills", placeholder: "Filter", "data-keep": `${key}-filter`, autocomplete: "off", autocapitalize: "off" });
    const list = h("div", { class: "checks checks-scroll" }, ...grow.skills.map((s) => h("label", { class: "check", "data-name": s },
      h("input", { type: "checkbox", value: s, "data-keep": `${key}-s-${s}`, checked: chosen.includes(s) ? "" : null }), h("span", {}, s))));
    const apply = () => { const q = filter.value.trim().toLowerCase(); for (const l of list.children) l.hidden = q && !l.dataset.name.includes(q); };
    filter.addEventListener("input", apply);
    setTimeout(apply);
    return h("div", { class: "skill-pick" }, filter, list);
  }

  function addFloor() {
    const o = out();
    const name = h("input", { type: "text", "data-keep": "nf-name", maxlength: 32, autocomplete: "off", autocapitalize: "words" });
    const pics = h("div", { class: "pics", role: "radiogroup", "aria-label": "Painting" }, ...Object.entries(grow.templates).map(([id, label], i) =>
      h("label", { class: "pic" }, h("input", { type: "radio", name: "nf-art", value: id, "data-keep": `nf-a-${id}`, checked: i === 0 ? "" : null }),
        h("img", { src: `${ARTDIR}room-${id}.webp`, alt: "", width: 160, height: 90, loading: "lazy" }), h("span", {}, label))));
    const create = btn("Create floor", "btn-primary btn-wide", () => {});
    create.addEventListener("click", act(create, o, async () => {
      const art = (pics.querySelector("input:checked") || {}).value;
      const r = await api("POST", "/api/create/floor", { name: name.value, art });
      pending = { floor: r.id };
      name.value = "";
      closeSheet();
      setTimeout(settlePending);
      return null;
    }));
    return [field("Name", name), h("div", { class: "field" }, h("span", {}, "Painting"), pics,
      h("small", {}, "Borrowed until this floor has its own")), create, o];
  }

  function addSkills() {
    const o = out();
    const roles = grow.roles || [];
    const rid = roles.some((r) => r.id === sheet.arg) ? sheet.arg : (roles[0] || {}).id;
    const pick = h("select", { "aria-label": "Worker", on: { change: () => { sheet.arg = pick.value; sheet.sig = ""; renderSheet(); } } },
      ...roles.map((r) => h("option", { value: r.id, selected: r.id === rid ? "" : null }, `${r.name} · ${r.title}`)));
    const w = workerOf(rid) || {};
    const chosen = w.skills || (roles.find((r) => r.id === rid) || {}).skills || [];
    const picker = skillPicker(`sk-${rid}`, chosen);
    const save = btn("Save skills", "btn-primary btn-wide", () => {});
    save.addEventListener("click", act(save, o, async () => {
      const names = [...picker.querySelectorAll("input:checked")].map((c) => c.value);
      await api("POST", "/api/create/skills", { role: rid, skills: names });
      return { status: names.length ? `Saved ${names.length}` : "Cleared" };
    }));
    return [field("Worker", pick), h("div", { class: "field" }, h("span", {}, "Skills"), picker,
      h("small", {}, "Its prompt names them and it gets the Skill tool")), save, o];
  }

  // After a create: go to the new floor or open the new worker once the state shows it.
  function settlePending() {
    if (!pending || !state) return;
    if (pending.floor && state.rooms.some((r) => r.id === pending.floor)) { const f = pending.floor; pending = null; goFloor(f); }
    else if (pending.worker && workerOf(pending.worker)) { const p = pending; pending = null; goFloor(p.room); openDog(p.worker); }
  }

  // ---------- live ----------
  async function loadEvents(rid) {
    try { const d = await api("GET", `/api/events/${rid}?n=80`); events[rid] = d.events || []; } catch (e) { /* the state shows errors */ }
  }
  function onEvent(rid, ev) {
    (events[rid] = events[rid] || []).push(ev);
    if (events[rid].length > 300) events[rid].splice(0, events[rid].length - 300);
    const txt = ev.kind === "tool" ? `${ev.tool}: ${ev.text}` : ["said", "thinking", "ben", "assigned"].includes(ev.kind) ? ev.text : null;
    if (txt) { sayings[rid] = { text: txt, until: Date.now() + 4500 }; setSaying(rid); }
    if (sheet.kind === "dog" && sheet.arg === rid) renderSheet();
  }

  // Deep links from phone pushes: #dog=<role> opens that worker's floor and card, #inbox opens the inbox.
  // Applied once the state has arrived, then replaced by the plain floor address so a reload does not reopen it.
  let route = null;
  const homeAddr = () => (view === "overview" ? "#overview" : `#${room}`);
  function takeRoute() {
    const hsh = decodeURIComponent((location.hash || "").slice(1));
    if (/^(dog|swarm)=[\w-]+$/.test(hsh) || /^card=[\w-]+$/.test(hsh) || hsh === "inbox" || hsh === "perms") route = hsh;
  }
  function followRoute() {
    if (!route || !state) return;
    const r = route; route = null;
    if (r === "inbox" || r === "perms") {
      history.replaceState(null, "", homeAddr());
      if (r === "inbox") openNeeds(); else openPerms();
      return;
    }
    if (r.startsWith("swarm=")) {
      history.replaceState(null, "", homeAddr());
      openSwarm(r.slice(6));
      return;
    }
    if (r.startsWith("card=")) {               // an alert about one worker's question or permission
      history.replaceState(null, "", homeAddr());
      const a = workerOf(r.slice(5));
      if (a && (a.perm_request || a.needs_ben)) { if (PHONE.matches) openDeck(needKey(a)); else openDog(a.id); }
      else if (PHONE.matches) { openDeck(); sheet.dk.late1 = true; sheet.sig = ""; renderSheet(); }
      return;
    }
    const w = state.workers.find((x) => x.id === r.slice(4));
    if (!w) { history.replaceState(null, "", homeAddr()); return; }
    if (view === "floor" && roomOf(w) !== room) goFloor(roomOf(w));
    history.replaceState(null, "", homeAddr());
    if (PHONE.matches && w.needs_ben && !w.perm_request) openDeck(needKey(w)); else openDog(w.id);   // a push about a question
  }
  window.addEventListener("hashchange", () => {
    takeRoute();
    if (route) { if (live1) live1.fresh(); return; }      // followed once the state of now is here, not an old one
    const id = (location.hash || "").slice(1);
    if (id === "overview" || !id) goOverview();
    else if (state && state.rooms && state.rooms.some((x) => x.id === id)) goFloor(id);
  });

  let live1 = null, cold = false, hidAt = 0;
  // Back in the app: an iPhone may have frozen it for hours, so ask for the state again before anything is decided.
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) { hidAt = Date.now(); return; }
    OfficeApp.seen();
    if (live1 && hidAt && Date.now() - hidAt > 3000) live1.fresh();
  });
  window.addEventListener("pageshow", (e) => { if (e.persisted && live1) live1.fresh(); });
  function connect() {
    const message = (m) => {
      const d = JSON.parse(m.data);
      if (d.type === "state") {
        state = d.state;
        for (const w of state.workers) if (w.events && !events[w.id]) events[w.id] = w.events;
        render();
        settlePending();
        if (route) cold = false;
        followRoute();
        if (cold && sheet.kind === null && !chatsNow.open && deckItems(null).length) openDeck();     // opened from its icon: straight to the first card
        cold = false;
      } else if (d.type === "event") onEvent(d.role, d.event);
    };
    live1 = OfficeLive.stream("/api/stream", { message, up: () => { $("chip-conn").hidden = true; }, down: () => { $("chip-conn").hidden = false; } });
  }

  $("btn-inbox").addEventListener("click", () => openNeeds());
  $("btn-perms").addEventListener("click", () => openNeeds());
  $("btn-log").addEventListener("click", () => openLog());
  $("btn-swarm").addEventListener("click", (e) => openSwarm(e.currentTarget.dataset.id));
  $("btn-add").addEventListener("click", () => openAdd("worker", room));

  fetch(ARTDIR + "manifest.json").then((r) => r.json()).catch(() => ({})).then((m) => {
    ART = m;
    takeRoute();
    const hsh0 = (location.hash || "").slice(1);
    view = route || !hsh0 || hsh0 === "overview" ? "overview" : "floor";
    room = view === "overview" ? "hq" : hsh0;
    if (view === "overview") ovSince = ovSeen();
    cold = !hsh0 && OfficeApp.standalone && PHONE.matches;
    drawRoom();
    setInterval(tickClock, 20000);
    connect();
    if (view === "overview") homeEnter();
    OfficeApp.start({ api, changed: () => { ovSig = ""; if (state) renderOverview(); } });
    loadHours();
    setInterval(loadHours, 5 * 60 * 1000);
    requestAnimationFrame(step);
  });
})();
