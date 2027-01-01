// The Overview tab: what needs Ben, what is running and why desks sit idle, ready / blocked / held, health, plan, and
// what was delivered. The data is state.overview, built on the server (overview.py) with no model calls; this file only
// draws it. The pure helpers sit apart from the DOM code so test_overview.py can run them with node.
// Everything is set with textContent: nothing from a worker or an item is ever parsed as HTML.
(function (root) {
  "use strict";

  const WORDS = { email: ["email", "emails"], "instagram-comment": ["comment", "comments"], comment: ["comment", "comments"],
    post: ["post", "posts"], reply: ["reply", "replies"], dm: ["message", "messages"], social: ["post", "posts"] };
  function plural(n, one, many) { return `${n} ${n === 1 ? one : many || one + "s"}`; }
  function word(kind, n) {
    const w = WORDS[kind] || [String(kind || "other").replace(/[-_]+/g, " ")];
    return plural(n, w[0], w[1]);
  }
  // "5 emails · 3 comments"
  function draftsLine(drafts) {
    return Object.entries(drafts || {}).filter(([, g]) => g.count).map(([k, g]) => word(k, g.count)).join(" · ");
  }
  function ageText(t, now) {
    if (!t) return "";
    const s = Math.max(0, (now || Date.now() / 1000) - t);
    if (s < 60) return "just now";
    if (s < 3600) return `${Math.round(s / 60)} min ago`;
    if (s < 86400) return `${Math.round(s / 3600)} h ago`;
    return `${Math.round(s / 86400)} d ago`;
  }
  // Delivered list split at the moment Ben last looked: fresh items on top, older ones under "Earlier".
  function delivered(list, since) {
    const fresh = [], older = [];
    for (const d of list || []) ((since && d.t && d.t > since) || (!since && d.t) ? fresh : older).push(d);
    return { fresh, older };
  }
  function headline(ov) {
    const r = (ov && ov.running) || { busy: 0, cap: 0 };
    const idle = Math.max(0, r.cap - r.busy);
    if (!r.cap) return "No desks";
    if (!idle) return "All desks busy";
    return `${plural(idle, "desk")} idle`;
  }
  // The count on the Overview tab: everything waiting for Ben.
  function needCount(ov) { return (ov && ov.needs_ben && ov.needs_ben.total) || 0; }
  // Sections of the Needs you column, in the order the plan fixes: decisions, missing inputs, outward drafts, permissions.
  function sections(nb) {
    nb = nb || {};
    const out = [];
    if (nb.decisions_n) out.push({ id: "decisions", title: "Requires your decision", n: nb.decisions_n, rows: nb.decisions || [] });
    if (nb.inputs_n) out.push({ id: "inputs", title: "Waiting for your input", n: nb.inputs_n, rows: nb.inputs || [] });
    if (nb.drafts_n) out.push({ id: "drafts", title: "Outward drafts", n: nb.drafts_n, line: draftsLine(nb.drafts_by_channel),
      groups: Object.entries(nb.drafts_by_channel || {}).filter(([, g]) => g.count).map(([k, g]) => ({ kind: k, n: g.count, title: word(k, g.count), rows: g.items || [] })) });
    if (nb.perms_n) out.push({ id: "perms", title: "Permissions", n: nb.perms_n, rows: nb.perms || [] });
    return out;
  }
  function planPct(plan) {
    if (!plan || plan.pct === null || plan.pct === undefined) return null;
    return Math.max(0, Math.min(100, plan.pct));
  }

  // ---------- DOM ----------
  function el(tag, cls, ...kids) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    for (const k of kids.flat()) if (k !== null && k !== undefined && k !== false)
      n.appendChild(typeof k === "string" ? document.createTextNode(k) : k);
    return n;
  }
  function card(title, count, cls) {
    const c = el("section", `ov-card ${cls || ""}`.trim());
    const hd = el("h2", "ov-h", title);
    if (count !== null && count !== undefined) hd.append(el("span", "ov-n", String(count)));
    c.append(hd);
    return c;
  }
  // render(host, ov, o): o = { open(row.open), inbox(), since, now }
  function render(host, ov, o) {
    o = o || {};
    const now = o.now || Date.now() / 1000;
    const key = (r) => (r && (r.key || r.id)) || "";
    const row = (r, meta) => {
      const b = el("button", "ov-row");
      b.type = "button";
      b.dataset.k = key(r);
      b.append(el("span", "ov-who", r.name || ""), el("span", "ov-line", r.line || ""));
      const m = [r.note, meta, r.rec ? `suggested: ${r.rec}` : "", r.risk ? `${r.risk} risk` : "", ageText(r.t, now)].filter(Boolean);
      if (m.length) b.append(el("span", "ov-meta", m.join(" · ")));
      if (r.open && o.open) b.addEventListener("click", () => o.open(r.open));
      else b.disabled = true;
      return b;
    };
    const list = (rows) => el("ul", "ov-list", ...rows.map((r) => el("li", "", row(r))));
    const more = (n, shown) => (n > shown ? el("button", "ov-more", `+${n - shown} more in the inbox`) : null);

    if (!ov || ov.error) {
      host.replaceChildren(el("p", "ov-note", "The overview is not available right now. The floors work as usual."));
      return;
    }
    const nb = ov.needs_ben || {};

    // Needs you
    const needs = card("Needs you", nb.total || 0, "ov-needs");
    const secs = sections(nb);
    if (secs.length && o.inbox) {       // the way in on a phone: every item, one card at a time
      const b = el("button", "btn btn-primary btn-big ov-decide", nb.total > 1 ? "Decide one at a time" : "Decide it now");
      b.type = "button";
      b.addEventListener("click", () => o.inbox());
      needs.append(b);
    }
    if (!secs.length) needs.append(el("p", "ov-empty", "Nothing is waiting for you."));
    for (const s of secs) {
      const box = el("div", "ov-sec");
      box.append(el("h3", "ov-h3", s.title, el("span", "ov-n", String(s.n))));
      if (s.line) box.append(el("p", "ov-sub", s.line));
      if (s.groups) {
        for (const g of s.groups) {
          const d = el("details", "ov-group");
          d.open = s.groups.length === 1 || g.n <= 5;
          d.append(el("summary", "", g.title), list(g.rows));
          box.append(d);
        }
      } else {
        box.append(list(s.rows));
        const m = more(s.n, s.rows.length);
        if (m && o.inbox) { m.addEventListener("click", () => o.inbox()); box.append(m); }
      }
      needs.append(box);
    }

    // Delivered
    const dv = delivered(ov.delivered_since, o.since);
    const dcard = card("Delivered since you last looked", dv.fresh.length, "ov-delivered");
    const drow = (d) => {
      const r = row({ id: d.id, name: d.name, line: d.line, t: d.t, open: d.open, note: d.ok ? "" : "failed" });
      if (!d.ok) r.classList.add("bad");
      return el("li", "", r);
    };
    if (!(ov.delivered_since || []).length) dcard.append(el("p", "ov-empty", "Nothing has finished yet."));
    else {
      if (!dv.fresh.length) dcard.append(el("p", "ov-empty", "Nothing new since you last looked."));
      else dcard.append(el("ul", "ov-list", ...dv.fresh.map(drow)));
      if (dv.older.length) {
        const d = el("details", "ov-group");
        d.append(el("summary", "", `Earlier (${dv.older.length})`), el("ul", "ov-list", ...dv.older.map(drow)));
        dcard.append(d);
      }
    }

    // Desks
    const run = ov.running || { busy: 0, cap: 0, workers: [] };
    const desks = card("Desks", `${run.busy}/${run.cap}`, "ov-desks");
    desks.append(el("p", "ov-head", headline(ov)));
    if (run.workers.length) desks.append(list(run.workers.map((w) => ({ id: w.id || "mgr", name: w.name, line: w.task, t: w.t, open: w.open }))));
    if ((ov.idle_reasons || []).length)
      desks.append(el("ul", "ov-why", ...ov.idle_reasons.map((r) => el("li", `ov-why-item ov-why-${r.code}`, r.text))));

    // Ready / Blocked / Held
    const pipe = card("Ready, blocked, held", null, "ov-pipe");
    const tiles = el("div", "ov-tiles");
    for (const [id, label] of [["ready", "Ready"], ["blocked", "Blocked"], ["held", "Held"]]) {
      const g = ov[id] || { n: 0, roles: [], items: [] };
      const d = el("details", `ov-tile ov-tile-${id}`);
      d.append(el("summary", "", el("span", "ov-big", String(g.n)), el("span", "ov-lbl", label)));
      if (g.roles.length) d.append(el("p", "ov-roles", g.roles.map((r) => (r.n > 1 ? `${r.name} ×${r.n}` : r.name)).join(", ")));
      if (g.items.length) d.append(el("ul", "ov-items", ...g.items.map((it) => el("li", "", el("b", "", it.name || ""), ` ${it.line}`,
        it.why ? el("span", "ov-meta", ` (${it.why})`) : null))));
      tiles.append(d);
    }
    pipe.append(tiles);

    // Health
    const hl = ov.health || {};
    const health = card("Office health", null, "ov-health");
    if (hl.ok) health.append(el("p", "ov-ok", "No incidents. Every worker is healthy."));
    for (const i of hl.incidents || [])
      health.append(el("p", "ov-incident", el("b", "", "Shared incident. "), i.text,
        (i.workers || []).length ? el("span", "ov-meta", ` Affects ${plural(i.workers.length, "worker")}.`) : null));
    if ((hl.unhealthy || []).length) health.append(list(hl.unhealthy.map((u) => ({ id: u.role, name: u.name, line: u.line, note: u.kind, t: u.t, open: u.open }))));

    // Plan
    const pl = ov.plan || {};
    const plan = card("Plan", null, "ov-plan");
    plan.append(el("p", "ov-head", pl.line || ""));
    const pct = planPct(pl);
    if (pct !== null) {
      const p = el("progress", "ov-bar");
      p.max = 100; p.value = pct;
      p.setAttribute("aria-label", `Weekly plan usage ${Math.round(pct)}%`);
      plan.append(p);
    }
    plan.append(el("p", pl.gate_open ? "ov-ok" : "ov-bad", pl.gate_open ? "Self-started work may run." : pl.gate_why || "Self-started work is paused."));

    const left = el("div", "ov-col ov-left", needs, dcard);
    const right = el("div", "ov-col ov-right", desks, pipe, health, plan);
    // keep the focused row across a rebuild
    const keep = host.contains(document.activeElement) && document.activeElement.dataset ? document.activeElement.dataset.k : null;
    host.replaceChildren(el("div", "ov-grid", left, right));
    if (keep) { const b = [...host.querySelectorAll(".ov-row")].find((x) => x.dataset.k === keep); if (b) b.focus({ preventScroll: true }); }
  }

  root.Overview = { render, plural, word, draftsLine, ageText, delivered, headline, needCount, sections, planPct };
})(typeof window !== "undefined" ? window : globalThis);
