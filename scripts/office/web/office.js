"use strict";
// Office page: draws the floor, moves each worker to where its real state says it is, and lets Ben steer.
(() => {
  const TOKEN = document.querySelector('meta[name="office-token"]').content;
  const NS = "http://www.w3.org/2000/svg";
  const REDUCED = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const svg = document.getElementById("floor");
  const $ = (id) => document.getElementById(id);

  const DESKS = [{ x: 250, y: 290 }, { x: 560, y: 290 }, { x: 250, y: 585 }, { x: 560, y: 585 }];
  const LOUNGE = [{ x: 905, y: 560 }, { x: 965, y: 560 }, { x: 1025, y: 560 }, { x: 1085, y: 560 }];
  const BOARD = { x: 930, y: 250 };
  const POSE_ICON = { thinking: "dots", reading: "Reading", typing: "Typing", running: ">_", browsing: "Web",
    delegating: "Helper", walking: "", hand: "!", shift: "Shift", idle: "" };

  let state = null;
  let openRole = null;
  let openCeo = false;
  const people = {};     // role id -> {g, pos, target, ...}
  const events = {};     // role id -> recent events
  const sayings = {};    // role id -> {text, until}

  // ---------- helpers ----------
  function el(name, attrs, parent) {
    const n = document.createElementNS(NS, name);
    for (const k in attrs || {}) n.setAttribute(k, attrs[k]);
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
  function hue(w, l, c, a) { return `oklch(${l}% ${c} ${w.hue}${a ? " / " + a : ""})`; }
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

  // ---------- static scene ----------
  function drawRoom() {
    const defs = el("defs", {}, svg);
    const pat = el("pattern", { id: "tiles", width: 60, height: 60, patternUnits: "userSpaceOnUse" }, defs);
    el("path", { d: "M60 0H0V60", class: "tile", fill: "none" }, pat);
    el("rect", { x: 0, y: 0, width: 1200, height: 150, class: "wall" }, svg);
    el("rect", { x: 0, y: 150, width: 1200, height: 550, class: "floorboards" }, svg);
    el("rect", { x: 0, y: 150, width: 1200, height: 550, fill: "url(#tiles)" }, svg);
    for (const x of [70, 300, 530]) {
      el("rect", { x, y: 28, width: 190, height: 92, rx: 6, class: "window" }, svg);
      el("rect", { x: x + 6, y: 34, width: 178, height: 80, rx: 3, class: "window-glow" }, svg);
      el("line", { x1: x + 95, y1: 28, x2: x + 95, y2: 120, class: "window" }, svg);
    }
    // clock
    const c = el("g", { transform: "translate(780 74)" }, svg);
    el("circle", { r: 30, class: "clock-face" }, c);
    drawRoom.hourHand = el("line", { x1: 0, y1: 0, x2: 0, y2: -15, class: "clock-hand" }, c);
    drawRoom.minHand = el("line", { x1: 0, y1: 0, x2: 0, y2: -24, class: "clock-hand" }, c);
    // CEO door + inbox
    const door = el("g", { tabindex: 0, role: "button", "aria-label": "Your inbox" }, svg);
    el("rect", { x: 1030, y: 20, width: 120, height: 130, rx: 6, class: "ceo-door" }, door);
    el("text", { x: 1090, y: 52, "text-anchor": "middle", class: "board-title" }, door).textContent = "Ben, CEO";
    el("rect", { x: 1060, y: 82, width: 60, height: 36, rx: 8, class: "ceo-tray" }, door);
    drawRoom.ceoCount = el("text", { x: 1090, y: 106, "text-anchor": "middle", class: "ceo-count" }, door);
    door.addEventListener("click", () => openCeoPanel());
    door.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); openCeoPanel(); } });
    // queue board
    el("rect", { x: 850, y: 180, width: 300, height: 170, rx: 8, class: "board" }, svg);
    el("text", { x: 866, y: 202, class: "board-title" }, svg).textContent = "Approval queue";
    drawRoom.notes = el("g", {}, svg);
    // lounge
    el("text", { x: 870, y: 440, class: "area-title" }, svg).textContent = "Lounge";
    el("ellipse", { cx: 995, cy: 585, rx: 170, ry: 60, class: "rug" }, svg);
    el("rect", { x: 870, y: 500, width: 250, height: 40, rx: 14, class: "couch-back" }, svg);
    el("rect", { x: 860, y: 530, width: 270, height: 44, rx: 14, class: "couch" }, svg);
    el("rect", { x: 1150, y: 470, width: 34, height: 60, rx: 4, class: "coffee" }, svg);
    el("rect", { x: 1158, y: 500, width: 18, height: 12, rx: 2, class: "screen-off" }, svg);
    el("rect", { x: 30, y: 620, width: 34, height: 40, rx: 4, class: "plant-pot" }, svg);
    for (const [dx, dy, r] of [[47, 600, 22], [32, 590, 15], [62, 588, 15]]) el("circle", { cx: dx, cy: dy, r, class: "plant" }, svg);
    // desks
    drawRoom.desks = DESKS.map((d) => {
      const g = el("g", {}, svg);
      el("rect", { x: d.x - 42, y: d.y - 92, width: 84, height: 36, rx: 12, class: "chair" }, g);
      el("rect", { x: d.x - 115, y: d.y - 30, width: 230, height: 62, rx: 8, class: "desk-top" }, g);
      el("rect", { x: d.x - 115, y: d.y + 26, width: 230, height: 12, rx: 4, class: "desk-edge" }, g);
      const mon = el("g", { transform: `translate(${d.x + 38} ${d.y - 58})` }, g);
      el("rect", { x: 0, y: 0, width: 64, height: 44, rx: 4, class: "monitor" }, mon);
      el("rect", { x: 26, y: 44, width: 12, height: 10, class: "desk-edge" }, mon);
      const screen = el("svg", { x: 4, y: 4, width: 56, height: 36, viewBox: "0 0 56 36" }, mon);
      const bg = el("rect", { width: 56, height: 36, class: "screen-off" }, screen);
      const lines = el("g", {}, screen);
      const name = el("text", { x: d.x, y: d.y + 64, "text-anchor": "middle", class: "nameplate" }, g);
      const doing = el("text", { x: d.x, y: d.y + 84, "text-anchor": "middle", class: "doing" }, g);
      return { g, bg, lines, name, doing };
    });
    tickClock();
    setInterval(tickClock, 20000);
  }
  function tickClock() {
    const d = new Date();
    const m = d.getMinutes(), hr = (d.getHours() % 12) + m / 60;
    drawRoom.minHand.setAttribute("transform", `rotate(${m * 6})`);
    drawRoom.hourHand.setAttribute("transform", `rotate(${hr * 30})`);
  }

  // ---------- people ----------
  function makePerson(w, i) {
    const g = el("g", { class: "person", tabindex: 0, role: "button", "aria-label": `${w.name}, ${w.title}` }, svg);
    el("rect", { x: -34, y: -96, width: 68, height: 112, class: "hit" }, g);
    el("ellipse", { cx: 0, cy: 10, rx: 22, ry: 6, class: "shadow" }, g);
    const body = el("g", {}, g);
    const legL = el("rect", { x: -11, y: -14, width: 9, height: 22, rx: 4, fill: hue(w, 30, 0.05) }, body);
    const legR = el("rect", { x: 2, y: -14, width: 9, height: 22, rx: 4, fill: hue(w, 30, 0.05) }, body);
    el("rect", { x: -18, y: -50, width: 36, height: 42, rx: 13, fill: hue(w, 62, 0.14) }, body);
    const armL = el("rect", { x: -25, y: -46, width: 9, height: 28, rx: 4.5, fill: hue(w, 56, 0.13) }, body);
    const armR = el("rect", { x: 16, y: -46, width: 9, height: 28, rx: 4.5, fill: hue(w, 56, 0.13) }, body);
    el("circle", { cx: 0, cy: -66, r: 17, class: "skin" }, body);
    el("path", { d: "M-17 -68 a17 17 0 0 1 34 0 q-6 -8 -17 -7 q-11 -1 -17 7z", fill: hue(w, 32, 0.08) }, body);
    el("circle", { cx: -6, cy: -65, r: 2.2, class: "eye" }, body);
    el("circle", { cx: 6, cy: -65, r: 2.2, class: "eye" }, body);
    const badge = el("g", {}, g);
    const say = el("g", {}, g);
    const p = { g, body, legL, legR, armL, armR, badge, say, pos: null, target: null, pose: "", walkT: 0 };
    const open = () => openPanel(w.id);
    g.addEventListener("click", open);
    g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } });
    people[w.id] = p;
    return p;
  }

  function placeFor(w, i, loungeIdx) {
    const d = DESKS[i % DESKS.length];
    if (w.pose === "walking" && w.status === "working") return { x: d.x, y: d.y - 60 };
    if (["working", "needs_ben"].includes(w.status) || w.pose === "shift") return { x: d.x, y: d.y - 60 };
    return LOUNGE[loungeIdx % LOUNGE.length];
  }

  function setPose(p, w) {
    const pose = w.pose;
    if (p.pose === pose && p.needs === w.needs_ben) return;
    p.pose = pose; p.needs = w.needs_ben;
    p.body.setAttribute("class", ["thinking", "reading", "running", "browsing", "delegating", "shift"].includes(pose) ? "bob" : "");
    p.armL.setAttribute("class", pose === "typing" ? "tap" : "");
    p.armR.setAttribute("class", pose === "typing" ? "tap" : pose === "hand" ? "wave" : "");
    p.armR.setAttribute("y", pose === "hand" ? -76 : -46);
    p.badge.replaceChildren();
    const icon = POSE_ICON[pose];
    if (pose === "hand") {
      el("circle", { cx: 26, cy: -98, r: 13, class: "alert" }, p.badge);
      el("text", { x: 26, y: -92, "text-anchor": "middle", class: "alert-text" }, p.badge).textContent = "!";
    } else if (icon === "dots") {
      el("rect", { x: 14, y: -112, width: 44, height: 24, rx: 12, class: "bubble" }, p.badge);
      el("circle", { cx: 10, cy: -86, r: 3, class: "bubble" }, p.badge);
      [26, 36, 46].forEach((x, k) => el("circle", { cx: x, cy: -100, r: 3.4, class: `bubble-dot dot${k + 1}` }, p.badge));
    } else if (icon) {
      const wdt = icon.length * 7.4 + 18;
      el("rect", { x: 14, y: -112, width: wdt, height: 24, rx: 12, class: "bubble" }, p.badge);
      el("text", { x: 14 + wdt / 2, y: -95, "text-anchor": "middle", class: "bubble-text" }, p.badge).textContent = icon;
    }
  }

  function setSaying(rid) {
    const p = people[rid];
    if (!p) return;
    p.say.replaceChildren();
    const s = sayings[rid];
    if (!s || s.until < Date.now()) return;
    const text = clip(s.text, 44);
    const wdt = Math.min(320, text.length * 6.3 + 20);
    el("rect", { x: -wdt / 2, y: -150, width: wdt, height: 26, rx: 8, class: "say" }, p.say);
    el("text", { x: 0, y: -132, "text-anchor": "middle", class: "say-text" }, p.say).textContent = text;
  }

  function step(ts) {
    for (const rid in people) {
      const p = people[rid];
      if (!p.target) continue;
      if (!p.pos || REDUCED) p.pos = { ...p.target };
      const dx = p.target.x - p.pos.x, dy = p.target.y - p.pos.y;
      const dist = Math.hypot(dx, dy);
      const moving = dist > 1.5;
      if (moving) {
        const v = Math.min(dist, 4.2);
        p.pos.x += (dx / dist) * v; p.pos.y += (dy / dist) * v;
        p.walkT += 0.25;
      }
      const sw = moving ? Math.sin(p.walkT) * 4 : 0;
      p.legL.setAttribute("transform", `translate(0 ${sw})`);
      p.legR.setAttribute("transform", `translate(0 ${-sw})`);
      p.g.setAttribute("transform", `translate(${p.pos.x.toFixed(1)} ${p.pos.y.toFixed(1)})`);
      if (sayings[rid] && sayings[rid].until < Date.now() && p.say.firstChild) p.say.replaceChildren();
    }
    requestAnimationFrame(step);
  }

  // ---------- render ----------
  function render() {
    if (!state) return;
    $("pill-desks").textContent = `${state.running} of ${state.cap} working`;
    $("pill-queue").textContent = `${state.queue_total} waiting for approval`;
    $("pill-paused").hidden = !state.paused;
    const asks = state.workers.filter((w) => w.needs_ben).length;
    const ceo = asks + state.unassigned_queue.length;
    $("ceo-count").textContent = ceo;
    drawRoom.ceoCount.textContent = ceo;

    let lounge = 0;
    state.workers.forEach((w, i) => {
      const p = people[w.id] || makePerson(w, i);
      const atDesk = ["working", "needs_ben"].includes(w.status) || w.pose === "shift";
      p.target = placeFor(w, i, atDesk ? 0 : lounge++);
      setPose(p, w);
      const d = drawRoom.desks[i % drawRoom.desks.length];
      d.name.textContent = `${w.name} · ${w.title}`;
      d.doing.textContent = clip(w.status === "working" ? w.label
        : w.needs_ben ? "has a question for you"
        : w.pose === "shift" ? "on a scheduled shift"
        : w.status === "waiting_slot" ? `waiting for a free desk (${w.inbox.length})`
        : w.status === "held" ? `on hold (${w.inbox.length} waiting)`
        : w.last_result ? `last done ${ago(w.last_result.t)}` : "free", 38);
      const busy = w.status === "working" || w.pose === "shift";
      d.bg.setAttribute("fill", busy ? hue(w, 26, 0.06) : "");
      d.bg.setAttribute("class", busy ? "" : "screen-off");
      if (busy !== d.busy) {
        d.busy = busy;
        d.lines.replaceChildren();
        if (busy) {
          d.lines.setAttribute("class", "scroll");
          for (let k = 0; k < 6; k++)
            el("rect", { x: 5 + (k % 3) * 4, y: 5 + k * 6, width: 18 + ((k * 13) % 26), height: 2.6, rx: 1.3,
              fill: hue(w, 78, 0.12), class: "code-line" }, d.lines);
        }
      }
    });
    drawNotes();
    renderRoster();
    if (openRole) renderPanel();
    else if (openCeo) renderCeo();
  }

  function drawNotes() {
    const g = drawRoom.notes;
    g.replaceChildren();
    const counts = {};
    for (const w of state.workers) counts[w.name] = w.queue.length;
    counts["Unassigned"] = state.unassigned_queue.length;
    let i = 0;
    for (const [name, n] of Object.entries(counts)) {
      if (!n) continue;
      const x = 866 + (i % 3) * 92, y = 216 + Math.floor(i / 3) * 64;
      el("rect", { x, y, width: 82, height: 52, rx: 3, class: "card-note", transform: `rotate(${(i % 2 ? 2 : -2)} ${x + 41} ${y + 26})` }, g);
      el("text", { x: x + 41, y: y + 23, "text-anchor": "middle", class: "card-note-text" }, g).textContent = name;
      el("text", { x: x + 41, y: y + 41, "text-anchor": "middle", class: "card-note-text" }, g).textContent = `${n} item${n > 1 ? "s" : ""}`;
      i++;
    }
  }

  function statusWord(w) {
    return { working: "working", idle: "free", needs_ben: "question", waiting_slot: "waiting", held: "on hold" }[w.status] || w.status;
  }

  function renderRoster() {
    const ul = $("roster");
    ul.replaceChildren(...state.workers.map((w) => h("li", {},
      h("button", { type: "button", on: { click: () => openPanel(w.id) } },
        h("span", { class: `st st-${w.status}` }, statusWord(w)),
        h("strong", {}, w.name), h("span", {}, w.title)))));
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
    try { const d = await api("GET", `/api/events/${rid}?n=80`); events[rid] = d.events || []; } catch (e) { /* shown by state */ }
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
    $("panel-name").textContent = w.name;
    $("panel-title").textContent = `${w.title} · ${statusWord(w)} · ${w.model}`;
    const body = $("panel-body");
    const keepLog = body.querySelector(".log");
    const atBottom = !keepLog || keepLog.scrollTop + keepLog.clientHeight >= keepLog.scrollHeight - 30;
    const draft = body.querySelector("textarea");
    const draftText = draft ? draft.value : "";
    const hadFocus = draft && document.activeElement === draft;

    const msg = h("textarea", { "aria-label": `Message ${w.name}`, placeholder: w.status === "working"
      ? "Steer mid-task: delivered now" : "Goes as the next task, resuming its session" });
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
      w.needs_ben ? h("div", { class: "task ask" }, `Question for you: ${w.needs_ben}`) : null,
      h("h3", {}, "Now"),
      h("div", { class: "task" }, w.task ? w.task : (w.pose === "shift" ? `On shift: ${shift.active.title}` : "No task. In the lounge.")),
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
    $("panel-name").textContent = "Your inbox";
    $("panel-title").textContent = "Questions from workers and approval items no worker owns";
    const asks = state.workers.filter((w) => w.needs_ben);
    $("panel-body").replaceChildren(
      h("h3", {}, `Questions (${asks.length})`),
      ...(asks.length ? asks.map((w) => h("div", { class: "task ask" }, h("strong", {}, w.name + ": "), w.needs_ben,
        h("div", { class: "row" }, h("button", { class: "btn btn-sm", type: "button", on: { click: () => openPanel(w.id) } }, "Answer"))))
        : [h("p", { class: "muted" }, "None.")]),
      h("h3", {}, `Unassigned approvals (${state.unassigned_queue.length})`),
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
