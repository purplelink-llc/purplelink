"use strict";
// Office page: a painted office floor where each worker is a chibi dog. Where it sits and what it does comes from the
// worker's real state and events; nothing moves for show. Ben (Shiba Inu, CEO) sits in the glass corner office.
// The art is painted (scripts/office/build_art.py cuts it); live parts (screens, clock, notes, text) are drawn on top.
(() => {
  const TOKEN = document.querySelector('meta[name="office-token"]').content;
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
    bedClip: [136, 48],
    twoLinePlate: true,
  };
  const LAYOUTS = {
    hq: { front: [[888, 230, 290, 100], [920, 206, 70, 26], [1078, 182, 72, 50]] },   // Ben's desk, tray, plant
    marketing: STUDIO, video: STUDIO, game: STUDIO, lab: STUDIO, back: STUDIO,
    rnd: {},   // R&D lab: an edit of the HQ painting (print farm where Ben's office is), so HQ's measurements hold
  };
  const layoutFor = (room) => ({ ...BASE, ...(LAYOUTS[room] || {}) });
  const CEO = { cx: 1033, top: 233 };
  let room = "hq";
  let lay = layoutFor("hq");
  const POSE_ICON = { reading: "Reading", typing: "Typing", running: "Running", browsing: "On the web",
    delegating: "Briefing", shift: "On shift" };

  let state = null;
  let ART = {};
  let openRole = null;
  let openCeo = false;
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
  function clip(s, n) { s = String(s || "").replace(/\s+/g, " ").trim(); return s.length > n ? s.slice(0, n - 1) + "…" : s; }
  async function api(method, path, body) {
    const r = await fetch(path, { method, headers: { "X-Office-Token": TOKEN, "Content-Type": "application/json" },
      body: body ? JSON.stringify(body) : undefined });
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
    const img = ART.rooms && ART.rooms.includes(room) ? `room-${room}.webp` : "room-hq.webp";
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
    el("text", { x: 925, y: 640, "text-anchor": "middle", class: "area-title" }, B).textContent = "Break room";

    // desks: a live screen, a nameplate and a line saying what the worker does
    scene.desks = lay.desks.map((d) => {
      const s = d.scr;
      const screen = el("svg", { x: s.x, y: s.y, width: s.w, height: s.h, viewBox: `0 0 ${s.w} ${s.h}` }, B);
      const bg = el("rect", { width: s.w, height: s.h, rx: 3, fill: "transparent" }, screen);
      const lines = el("g", {}, screen);
      const mid = (d.x0 + d.x1) / 2;
      // On the department floors the next row's monitors start just below a desk front, so the status line goes
      // inside a two-line nameplate instead of under it.
      const two = !!lay.twoLinePlate, py = d.top + (two ? 22 : 36);
      el("rect", { x: mid - 96, y: py, width: 192, height: two ? 36 : 20, rx: 6, class: "plate" }, F);
      const name = el("text", { x: mid, y: py + 14.5, "text-anchor": "middle", class: "nameplate" }, F);
      const doing = el("text", { x: mid, y: two ? py + 30 : d.top + 82, "text-anchor": "middle", class: two ? "doing-in" : "doing" }, F);
      return { bg, lines, name, doing, w: s.w, h: s.h };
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
    const g = el("g", { class: "person", tabindex: 0, role: "button", "aria-label": `${w.name}, ${w.title}` }, L.people);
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
    const p = { g, flip, img, hit, badge, say, pos: null, target: null, poseKey: "", walkT: 0, walking: false, shown: null };
    const open = () => (w.id === "ben" ? openCeoPanel() : openPanel(w.id));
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
  function render() {
    if (!state) return;
    if (state.rooms && !state.rooms.some((r) => r.id === room)) { room = "hq"; drawRoom(); }
    else if (!scene.named) drawRoom();   // the floor's sign needs its name from the first state
    $("pill-desks").textContent = `${state.running} of ${state.cap} at work`;
    $("pill-queue").textContent = `${state.queue_total} waiting for approval`;
    $("pill-paused").hidden = !state.paused;
    renderUsage();
    const asks = state.workers.filter((w) => w.needs_ben).length;
    const fresh = (state.done || []).filter((d) => d.status === "new").length;
    const ceo = asks + state.unassigned_queue.length + (state.proposals || []).length + fresh;
    $("ceo-count").textContent = ceo;

    renderFloors();
    if (room === "hq") {
      const ben = people.ben || makePerson(BEN);
      ben.target = { x: CEO.cx, y: CEO.top + FEET + 8 };
      setPose(ben, ceo ? "reading" : "content", ceo ? `${ceo} for you` : "");
    }
    drawStack(room === "hq" ? ceo : 0);

    let bed = 0;
    const here = state.workers.filter((w) => roomOf(w) === room);
    const lit = here.some((w) => w.status === "working" || w.status === "needs_ben" || w.pose === "shift");
    scene.dim.setAttribute("class", lit ? "dim" : "dim on");
    scene.desks.forEach((desk, i) => { if (!here[i]) { desk.name.textContent = "Free desk"; desk.doing.textContent = ""; } });
    here.forEach((w, i) => {
      const p = people[w.id] || makePerson(w);
      const d = lay.desks[i % lay.desks.length];
      const atDesk = ["working", "needs_ben"].includes(w.status) || w.pose === "shift";
      const b = lay.beds[bed % lay.beds.length];
      if (!atDesk) bed++;
      p.target = atDesk ? { x: d.cx, y: d.top + FEET } : { x: b.x, y: b.y };
      if (!p.walking) setPose(p, atDesk ? (w.needs_ben ? "hand" : w.pose) : "idle");
      const desk = scene.desks[i % scene.desks.length];
      desk.name.textContent = `${w.name} · ${w.title}`;
      desk.doing.textContent = clip(w.status === "working" ? w.label
        : w.needs_ben ? "has a question for you"
        : w.pose === "shift" ? "on a scheduled shift"
        : w.status === "waiting_slot" ? `napping until a desk frees up (${w.inbox.length})`
        : w.status === "held" ? `on hold (${w.inbox.length} waiting)`
        : w.last_result ? `napping · last done ${ago(w.last_result.t)}` : "napping", 40);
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
    if (openRole) renderPanel();
    else if (openCeo) renderCeo();
  }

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
    const b = scene.ceoBadge;
    b.replaceChildren();
    if (n) {
      el("circle", { cx: 990, cy: 192, r: 13, fill: "oklch(62% 0.2 25)", stroke: "oklch(22% 0.04 30)", "stroke-width": 2 }, b);
      el("text", { x: 990, y: 196.5, "text-anchor": "middle", class: "count" }, b).textContent = n;
    }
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
    if (!counts.length) el("text", { x: lay.board.x + 61, y: lay.board.y + 48, "text-anchor": "middle", class: "board-title" }, g).textContent = "All clear";
  }

  function renderUsage() {
    const u = state.usage || {}, g = state.gate || {}, pill = $("pill-usage");
    if (!state.usage) { pill.textContent = ""; return; }
    const pct = u.pct === null || u.pct === undefined ? "?" : `${Math.round(u.pct)}%`;
    pill.textContent = `Plan this week ${pct} of ${u.limit}%` + (g.open ? "" : " · self-start stopped");
    pill.className = "pill " + (g.open ? "pill-ok" : u.pct === null || u.pct === undefined ? "pill-off" : "pill-warn");
    pill.title = g.open ? "Backlog, event and self-started work runs until weekly usage reaches the limit. Your own tasks always run."
      : `Stopped: ${g.why}. Your own tasks still run.`;
  }

  // Inputs keep their text (and focus) across the re-render that every state update causes.
  function keepInputs(body, build) {
    const vals = {};
    let focus = null;
    for (const n of body.querySelectorAll("[data-keep]")) {
      vals[n.dataset.keep] = n.value;
      if (document.activeElement === n) focus = n.dataset.keep;
    }
    build();
    for (const n of body.querySelectorAll("[data-keep]")) {
      if (vals[n.dataset.keep] !== undefined) n.value = vals[n.dataset.keep];
      if (focus === n.dataset.keep) { n.focus(); if (n.setSelectionRange) n.setSelectionRange(n.value.length, n.value.length); }
    }
  }

  const ORIGIN = { ben: "your task", backlog: "backlog", trigger: "event", self: "self-started", proposal: "approved proposal",
    partner: "from a partner", project: "project backlog" };
  const nameOf = (rid) => ((state.workers || []).find((w) => w.id === rid) || {}).name || rid;
  const link = (url, text) => h("a", { href: url, target: "_blank", rel: "noopener noreferrer" }, text);

  function backlogSection(w) {
    const out = h("p", { class: "out" });
    const call = (path, body) => api("POST", path, body).then(() => (out.textContent = "")).catch((e) => (out.textContent = e.message));
    const items = w.backlog || [];
    const list = h("ol", { class: "bl" }, ...items.map((it, i) => h("li", {},
      h("span", { class: "bl-text" }, clip(it.text, 220), it.src && it.src !== "backlog" ? h("small", {}, ` · ${it.src}`) : null),
      h("span", { class: "bl-act" },
        h("button", { class: "btn btn-sm", type: "button", "aria-label": `Move up: ${clip(it.text, 40)}`, disabled: i === 0 ? "" : null,
          on: { click: () => call("/api/backlog/move", { role: w.id, id: it.id, to: "up" }) } }, "Up"),
        h("button", { class: "btn btn-sm", type: "button", "aria-label": `Move down: ${clip(it.text, 40)}`, disabled: i === items.length - 1 ? "" : null,
          on: { click: () => call("/api/backlog/move", { role: w.id, id: it.id, to: "down" }) } }, "Down"),
        h("button", { class: "btn btn-danger btn-sm", type: "button", "aria-label": `Remove: ${clip(it.text, 40)}`,
          on: { click: () => call("/api/backlog/remove", { role: w.id, id: it.id }) } }, "Remove")))));
    const input = h("input", { type: "text", "data-keep": `bl-${w.id}`, "aria-label": `Add to ${w.name}'s backlog`,
      placeholder: "Add a task: goal, area, what done looks like", autocomplete: "off" });
    const add = h("button", { class: "btn btn-sm", type: "button" }, "Add to backlog");
    add.addEventListener("click", async () => {
      if (!input.value.trim()) return;
      add.disabled = true;
      try { await api("POST", "/api/backlog/add", { role: w.id, task: input.value }); input.value = ""; out.textContent = ""; }
      catch (e) { out.textContent = e.message; }
      add.disabled = false;
    });
    return [h("h3", {}, `Backlog (${items.length})`),
      h("p", { class: "muted" }, "Runs top first when a desk is free and plan usage is under the limit."),
      items.length ? list : h("p", { class: "muted" }, "Empty. When it stays empty the worker may pick its own task inside its role."),
      h("div", { class: "row" }, input, add), out];
  }

  // Grants: the server says when a pattern is wide; then Ben confirms a second time here.
  async function permCall(action, w, pattern, out) {
    const send = (confirm) => api("POST", `/api/perm/${action}`, { role: w.id, pattern, confirm });
    try { await send(false); out.textContent = ""; }
    catch (e) {
      if (/second time/.test(e.message) && window.confirm(`${pattern}: ${e.message}. Grant it to ${w.name}?`)) {
        try { await send(true); out.textContent = ""; } catch (e2) { out.textContent = e2.message; }
      } else out.textContent = e.message;
    }
  }

  function permRequestCard(w) {
    const req = w.perm_request;
    if (!req) return null;
    const out = h("p", { class: "out" });
    const rows = req.patterns.map((pat) => h("div", { class: "perm-row" },
      h("code", {}, pat), req.wide && req.wide[pat] ? h("small", {}, " wide: asks twice") : null,
      h("div", { class: "row" },
        h("button", { class: "btn btn-sm", type: "button", on: { click: () => permCall("once", w, pat, out) } }, "Allow once"),
        h("button", { class: "btn btn-good btn-sm", type: "button", on: { click: () => permCall("always", w, pat, out) } }, "Always allow"))));
    return h("div", { class: "task ask" }, h("strong", {}, "Needs permission"),
      h("small", {}, `Blocked on: ${clip(req.task, 160)}`), ...rows,
      req.refused && req.refused.length ? h("small", {}, `Also refused, never grantable: ${req.refused.join(", ")}`) : null,
      h("div", { class: "row" }, h("button", { class: "btn btn-danger btn-sm", type: "button",
        on: { click: () => permCall("deny", w, null, out) } }, "Deny")), out);
  }

  function permSection(w) {
    const out = h("p", { class: "out" });
    const input = h("input", { type: "text", "data-keep": `perm-${w.id}`, "aria-label": `Add a permission for ${w.name}`,
      placeholder: "Tool pattern, for example Bash(npm test:*)", autocomplete: "off", spellcheck: "false" });
    const add = h("button", { class: "btn btn-sm", type: "button" }, "Add permission");
    add.addEventListener("click", async () => {
      const pat = input.value.trim();
      if (!pat) return;
      add.disabled = true;
      await permCall("add", w, pat, out);
      if (!out.textContent) input.value = "";
      add.disabled = false;
    });
    return [h("h3", {}, `Permissions (${(w.tools || []).length})`),
      h("p", { class: "muted" }, "What this worker may run without asking. Pushing, posting, mail, uploads, approvals, launchd and PAUSE can never be granted."),
      h("ul", { class: "perms" }, ...(w.tools || []).map((t) => h("li", {}, h("code", {}, t),
        h("button", { class: "btn btn-danger btn-sm", type: "button", "aria-label": `Remove ${t}`,
          on: { click: () => permCall("remove", w, t, out) } }, "Remove")))),
      h("div", { class: "row" }, input, add), out];
  }

  function doneCard(d) {
    const out = h("p", { class: "out" });
    const act = async (kind, btn, extra) => {
      btn.disabled = true;
      try { const r = await api("POST", `/api/done/${kind}`, { id: d.id, ...(extra || {}) }); out.textContent = r.status || "Done"; }
      catch (e) { out.textContent = e.message; btn.disabled = false; }
    };
    const kids = [
      h("p", {}, h("strong", {}, nameOf(d.role)), ` · ${ORIGIN[d.origin] || d.origin} · ${ago(d.t)}`, d.ok ? "" : " · ended with an error"),
      h("small", {}, clip(d.task, 200)),
      h("div", { class: "task" }, clip(d.text, 700)),
    ];
    if (d.links) kids.push(h("small", {}, d.links.join(" · ")));
    if (d.branch) kids.push(h("small", {}, `Branch ${d.branch}`));
    if (d.pr) kids.push(h("p", {}, link(d.pr.url, `PR #${d.pr.number || ""}`), ` · ${d.pr.state}`));
    if (d.manager) kids.push(h("small", { class: "mgr" }, `Manager: ${d.manager}`));
    if (d.status === "new") {
      const ok = h("button", { class: "btn btn-good btn-sm", type: "button" }, "Approve");
      const no = h("button", { class: "btn btn-danger btn-sm", type: "button" }, "Reject");
      const ta = h("textarea", { "data-keep": `fu-${d.id}`, "aria-label": "Follow-up question", placeholder: "Ask a follow-up: goes to the worker as your task" });
      const fu = h("button", { class: "btn btn-sm", type: "button" }, "Ask follow-up");
      ok.addEventListener("click", () => act("approve", ok));
      no.addEventListener("click", () => act("reject", no));
      fu.addEventListener("click", () => { if (ta.value.trim()) act("followup", fu, { text: ta.value }); });
      kids.push(h("div", { class: "row" }, ok, no), ta, h("div", { class: "row" }, fu));
    } else kids.push(h("small", {}, `You: ${d.status}`));
    kids.push(out);
    return h("div", { class: `q done done-${d.status}` }, ...kids);
  }

  function proposalCard(p) {
    const out = h("p", { class: "out" });
    const sel = h("select", { "aria-label": "Worker for this proposal" },
      ...state.workers.map((w) => h("option", { value: w.id, selected: w.id === p.role ? "" : null }, `${w.name} (${w.title})`)));
    const act = async (kind, btn) => {
      btn.disabled = true;
      try { const r = await api("POST", `/api/proposals/${kind}`, { id: p.id, role: sel.value }); out.textContent = r.status; }
      catch (e) { out.textContent = e.message; btn.disabled = false; }
    };
    const ok = h("button", { class: "btn btn-good btn-sm", type: "button" }, "Approve");
    const no = h("button", { class: "btn btn-danger btn-sm", type: "button" }, "Reject");
    ok.addEventListener("click", () => act("approve", ok));
    no.addEventListener("click", () => act("reject", no));
    return h("div", { class: "q" }, h("p", {}, h("strong", {}, p.title || "Proposal")),
      h("small", {}, `From ${nameOf(p.from_role)} · ${ago(p.t)}`), h("div", { class: "task" }, clip(p.text, 900)),
      h("div", { class: "row" }, h("span", { class: "muted" }, "Run by"), sel, ok, no), out);
  }

  function partnerSection(w) {
    if (!(w.partners || []).length) return [];
    const mine = ((state && state.links) || []).filter((x) => x.from === w.id || x.to === w.id);
    const projs = (state.projects || []).filter((p) => p.members.includes(w.id));
    return [h("h3", {}, "Partners"),
      h("p", { class: "muted" }, w.partners.map(nameOf).join(", ") + (projs.length ? ` · projects: ${projs.map((p) => p.name).join(", ")}` : "")),
      ...mine.map((x) => h("div", { class: "q" },
        h("p", {}, h("strong", {}, `${x.kind.toUpperCase()} ${nameOf(x.from)} → ${nameOf(x.to)}`), ` · ${LINK_STATE[x.state] || x.state} · ${ago(x.t)}`),
        h("small", {}, clip(x.text, 300)), x.why ? h("small", {}, x.why) : null,
        x.reply ? h("div", { class: "task" }, clip(x.reply, 500)) : null))];
  }

  function statusWord(w) {
    return { working: "at work", idle: "napping", needs_ben: "question", waiting_slot: "waiting", held: "on hold" }[w.status] || w.status;
  }

  function portrait(w, size) {
    return h("img", { src: `${ARTDIR}portrait-${breedOf(w)}.webp`, width: size, height: size, alt: "", class: "portrait" });
  }

  function renderRoster() {
    const ul = $("roster");
    const here = state.workers.filter((w) => roomOf(w) === room);
    const sig = room + here.map((w) => w.id + w.status).join();
    if (ul.dataset.sig !== sig) {
      ul.dataset.sig = sig;
      ul.replaceChildren(...here.map((w) => h("li", {},
        h("button", { type: "button", on: { click: () => openPanel(w.id) } },
          portrait(w, 48),
          h("span", { class: "who" }, h("strong", {}, w.name), h("span", {}, w.title)),
          h("span", { class: `st st-${w.status}` }, statusWord(w))))));
    }
    const sel = $("assign-role");
    if (!sel.options.length) for (const r of state.rooms || [{ id: "hq", name: "HQ" }]) {
      const ws = state.workers.filter((w) => roomOf(w) === r.id);
      if (ws.length) sel.appendChild(h("optgroup", { label: r.name }, ...ws.map((w) => h("option", { value: w.id }, `${w.name} (${w.title})`))));
    }
    const first = state.workers.find((w) => roomOf(w) === room);
    if (first && sel.dataset.room !== room) { sel.dataset.room = room; sel.value = first.id; }
  }

  // ---------- floors ----------
  // The elevator: one button per floor with who is at work and who has a question. A question makes its floor glow.
  function renderFloors() {
    const nav = $("floors");
    const items = (state.rooms || []).map((r) => {
      const ws = state.workers.filter((w) => roomOf(w) === r.id);
      const busy = ws.filter((w) => w.status === "working" || w.pose === "shift").length;
      const asks = ws.filter((w) => w.needs_ben).length + ws.reduce((n, w) => n + w.queue.length, 0)
        + (r.id === "hq" ? state.unassigned_queue.length : 0);
      const linked = liveLinks().some((x) => {
        const f = state.workers.find((w) => w.id === x.from), t = state.workers.find((w) => w.id === x.to);
        return f && t && roomOf(f) !== roomOf(t) && [roomOf(f), roomOf(t)].includes(r.id);
      });
      return { r, n: ws.length, busy, asks, linked };
    }).filter((x) => x.n || x.r.id === "hq");
    const sig = room + items.map((x) => `${x.r.id}${x.busy}${x.asks}${x.linked}`).join();
    if (nav.dataset.sig === sig) return;
    nav.dataset.sig = sig;
    nav.replaceChildren(...items.map(({ r, n, busy, asks, linked }) => h("button", {
      type: "button", class: `floor${r.id === room ? " here" : ""}${asks ? " ask" : ""}${busy ? " lit" : ""}${linked ? " linked" : ""}`,
      "aria-current": r.id === room ? "page" : null, on: { click: () => goFloor(r.id) } },
      h("strong", {}, r.name),
      h("span", {}, busy ? `${busy} at work` : n ? "lights down" : "Ben"),
      asks ? h("span", { class: "floor-ask" }, String(asks)) : null)));
    // on a phone the strip scrolls: keep the current floor in view
    const here = nav.querySelector(".here");
    if (here && nav.scrollWidth > nav.clientWidth) here.scrollIntoView({ block: "nearest", inline: "nearest" });
  }

  function goFloor(id) {
    if (id === room) return;
    room = id;
    history.replaceState(null, "", id === "hq" ? location.pathname : `#${id}`);
    drawRoom();
    $("roster").dataset.sig = "";
    render();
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

    keepInputs(body, () => body.replaceChildren(
      h("p", { class: "persona" }, `${BREED_LABEL[w.breed] || "Dog"} in a ${OUTFIT_LABEL[w.outfit] || "sweater"}. ${w.persona || ""}`),
      w.perm_request ? permRequestCard(w) : w.needs_ben ? h("div", { class: "task ask" }, `Question for you: ${w.needs_ben}`) : null,
      h("h3", {}, "Now"),
      h("div", { class: "task" }, w.task ? (w.origin && w.origin !== "ben" ? `[${ORIGIN[w.origin] || w.origin}] ` : "") + w.task : (w.pose === "shift" ? `On shift: ${shift.active.title}` : "No task. Napping in the break room.")),
      w.inbox.length ? h("p", { class: "muted" }, `${w.inbox.length} waiting in the inbox${w.held ? " (held)" : ""}`) : null,
      h("div", { class: "row" }, hold, stop),
      h("h3", {}, "Talk to " + w.name), msg, h("div", { class: "row" }, send), fb,
      ...partnerSection(w),
      ...backlogSection(w),
      ...permSection(w),
      h("h3", {}, "Live"), evs.length ? log : h("p", { class: "muted" }, "Nothing yet this session."),
      w.last_result ? h("div", {}, h("h3", {}, `Last result, ${ago(w.last_result.t)}`), h("div", { class: "task" }, clip(w.last_result.text, 1500))) : null,
      h("h3", {}, "Scheduled shifts"),
      h("p", { class: "muted" }, shift.last ? `Last: ${shift.last.title}, ${ago(shift.last.t)}` : "None seen in the last 36 h."),
      h("h3", {}, `Waiting for your approval (${w.queue.length})`),
      ...(w.queue.length ? w.queue.map(queueCard) : [h("p", { class: "muted" }, "Nothing pending.")]),
    ));
    const newLog = body.querySelector(".log");
    if (newLog && atBottom) newLog.scrollTop = newLog.scrollHeight;
    else if (newLog && keepLog) newLog.scrollTop = keepLog.scrollTop;
    if (hadFocus) { msg.focus(); msg.setSelectionRange(msg.value.length, msg.value.length); }
  }

  function renderCeo() {
    setHead(BEN, "CEO · your inbox");
    const asks = state.workers.filter((w) => w.needs_ben);
    const body = $("panel-body");
    const done = state.done || [], props = state.proposals || [], jobs = state.jobs || [];
    const fresh = done.filter((d) => d.status === "new"), older = done.filter((d) => d.status !== "new").slice(0, 8);
    const g = state.gate || {};
    keepInputs(body, () => body.replaceChildren(
      h("p", { class: "persona" }, `Shiba Inu in a ${OUTFIT_LABEL.blazer}. ${BEN.persona}`),
      h("h3", {}, `Questions (${asks.length})`),
      ...(asks.length ? asks.map((w) => h("div", { class: "task ask" }, h("strong", {}, w.name + ": "), w.needs_ben,
        h("div", { class: "row" }, h("button", { class: "btn btn-sm", type: "button", on: { click: () => openPanel(w.id) } }, "Answer"))))
        : [h("p", { class: "muted" }, "None.")]),
      h("h3", {}, `Proposed (${props.length})`),
      h("p", { class: "muted" }, "Ideas outside a worker's role. Nothing here runs until you approve it."),
      ...(props.length ? props.map(proposalCard) : [h("p", { class: "muted" }, "None.")]),
      h("h3", {}, `Done tray (${fresh.length} new)`),
      ...(fresh.length ? fresh.map(doneCard) : [h("p", { class: "muted" }, "Nothing new.")]),
      older.length ? h("details", {}, h("summary", {}, `Earlier (${older.length})`), ...older.map(doneCard)) : null,
      h("h3", {}, `Office PRs in flight (${jobs.length})`),
      ...(jobs.length ? jobs.map((j) => h("div", { class: "q" }, h("p", {}, h("strong", {}, nameOf(j.role)), ` · ${j.branch}`),
        h("small", {}, j.state.replace("_", " ") + (j.why ? `: ${j.why}` : "")), j.pr_url ? h("p", {}, link(j.pr_url, "Open PR")) : null))
        : [h("p", { class: "muted" }, "None. The manager opens a PR for each finished branch and squash-merges it when every check is green.")]),
      h("h3", {}, `Approvals no worker owns (${state.unassigned_queue.length})`),
      ...state.unassigned_queue.map(queueCard),
      h("h3", {}, "Self-started work"),
      h("p", { class: "muted" }, g.open ? `Running. Backlogs, events and self-start stop at ${(state.usage || {}).limit}% of the weekly plan.`
        : `Stopped: ${g.why}. Your own tasks still run.`),
      h("h3", {}, "Morning digest"),
      state.digest ? h("div", { class: "task digest" }, state.digest.text) : h("p", { class: "muted" }, "The first digest is written at 08:00."),
    ));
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

  fetch(ARTDIR + "manifest.json").then((r) => r.json()).catch(() => ({})).then((m) => {
    ART = m;
    room = (location.hash || "").slice(1) || "hq";
    drawRoom();
    setInterval(tickClock, 20000);
    connect();
    requestAnimationFrame(step);
  });
})();
