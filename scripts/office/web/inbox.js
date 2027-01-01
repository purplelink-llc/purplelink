// The inbox's rules (Ben 2026-12-13, from the agent-office research), kept apart from the page so test_office.py can
// run them with node. sections(): Ready for review (a PR waiting on Ben) first, then Needs you. waitFor(): the
// one-line "waiting for" summary of a row. prBadge(): the PR's state as a short label and a colour class.
// helpDesk(): who sits at the help desk (a failed or errored run Ben has not opened yet).
// Decision workflow (office-delphi round 1): layout() orders the inbox as Decisions, Missing inputs, Outward drafts by
// channel (History is the page's collapsed block). draftView() reads a draft's account, destination, content and the
// button labels from the queue item. approveGate()/keyGuard()/seenTracker() are the keyboard rules: A approves only the
// focused outward draft, only after its whole text was in view for DWELL_MS, and never on a held or repeated key.
(function (root) {
  "use strict";
  function isReview(it) {
    const d = it.d || {};
    return it.type === "done" && !!(d.pr || d.branch) && d.ok !== false && !d.needs_ben
      && !(d.pr && ["merged", "closed"].includes(d.pr.state));
  }
  function sections(items) {
    const review = [], needs = [];
    for (const it of items || []) (isReview(it) ? review : needs).push(it);
    return { review, needs };
  }
  function prBadge(pr) {
    if (!pr) return null;
    if (pr.state === "merged") return { label: "Merged", cls: "merged" };
    if (pr.state === "ci_failed" || pr.checks === "failed") return { label: "CI failed", cls: "failed" };
    if (pr.checks === "passed") return { label: "CI passed", cls: "passed" };
    if (pr.checks === "none") return { label: "No CI", cls: "draft" };
    if (pr.url) return { label: "CI waiting", cls: "waiting" };
    return { label: "Draft", cls: "draft" };
  }
  function waitFor(it) {
    switch (it.type) {
      case "ask": return "Waiting for your answer";
      case "perm": return "Waiting for your permission";
      case "queue": return "Waiting for your OK to send";
      case "idea": return "Waiting for your OK to start";
      case "done": {
        const d = it.d || {};
        if (d.ok === false) return "Waiting for you: the run failed";
        if (d.needs_ben) return "Waiting for your answer";
        if (d.pr && d.pr.url) return `Waiting for your review of PR #${d.pr.number || ""}`.trim();
        if (d.branch) return "Waiting for your review of the branch";
        return "Waiting for a look";
      }
      default: return "Waiting for you";
    }
  }
  function failed(w) {
    return !!(w && w.status !== "working" && ((w.last_result && w.last_result.ok === false) || w.error));
  }
  // seen: {role: t of the failed result Ben already opened}
  function helpDesk(workers, seen) {
    return (workers || []).filter((w) => failed(w) && (seen || {})[w.id] !== ((w.last_result || {}).t || w.error))
      .map((w) => w.id);
  }

  const DWELL_MS = 600;
  const OUTWARD_CHANNELS = ["email", "instagram", "reddit", "linkedin", "bluesky", "threads", "mastodon", "facebook", "x",
    "tiktok", "youtube", "post"];
  const OUTWARD_KINDS = ["email", "post", "submission"];
  const CHANNEL_ORDER = ["Email", "Instagram", "Reddit", "Other"];
  // What only Ben has: a sign-in, a key, a file, a choice of account. A worker ask that names one is a missing input.
  const MISSING = /\b(log ?in|sign ?in|password|passcode|2fa|one-time|token|api key|credentials?|license key|your (account|login|card|phone|file|key)|only you|upload|provide (the|your|a)|send me|which (account|file|number))\b/i;

  function outwardQ(q) {
    q = q || {};
    return OUTWARD_CHANNELS.includes(String(q.channel || "").toLowerCase()) || OUTWARD_KINDS.includes(String(q.kind || "").toLowerCase());
  }
  function isOutward(it) { return !!it && it.type === "queue" && outwardQ(it.q); }
  function channelOf(q) {
    const ch = String((q || {}).channel || "").toLowerCase(), kind = String((q || {}).kind || "").toLowerCase();
    const t = `${(q || {}).target || ""}`;
    if (ch === "email" || kind === "email") return "Email";
    if (ch === "instagram" || /\b(IG|instagram)\b/i.test(t)) return "Instagram";
    if (ch === "reddit" || /reddit/i.test(t)) return "Reddit";
    return "Other";
  }
  function pasteByHand(q) { return /by hand/i.test(`${(q || {}).ask || ""}\n${(q || {}).body || ""}\n${(q || {}).target || ""}`); }
  function isMissing(it) {
    if (it.type === "ask") return MISSING.test(`${it.line || ""} ${it.say || ""}`);
    if (it.type === "done") return !!(it.d || {}).needs_ben && MISSING.test(`${it.line || ""} ${(it.d || {}).needs_ben || ""}`);
    return false;
  }
  const DECISION_ORDER = { ask: 0, perm: 1, done: 2, idea: 3, queue: 4 };
  function layout(items) {
    const decisions = [], missing = [], by = {};
    for (const it of items || []) {
      if (isOutward(it)) (by[channelOf(it.q)] = by[channelOf(it.q)] || []).push(it);
      else (isMissing(it) ? missing : decisions).push(it);
    }
    const rank = (it) => (DECISION_ORDER[it.type] ?? 9) * 2 + (it.type === "done" && isReview(it) ? 0 : 1);
    const stable = (list) => list.map((it, i) => [it, i]).sort((a, b) => rank(a[0]) - rank(b[0]) || a[1] - b[1]).map((x) => x[0]);
    const drafts = CHANNEL_ORDER.filter((c) => (by[c] || []).length).map((c) => ({ channel: c, items: by[c] }));
    return { decisions: stable(decisions), missing, drafts };
  }
  function flat(lay) { return [...lay.decisions, ...lay.missing, ...lay.drafts.flatMap((g) => g.items)]; }   // the order J/K walk

  // ---------- one at a time (the phone's way through the inbox, Ben 2026-12-31) ----------
  // deck(): the order of the cards. `cur` stays in front while it still waits, so a card never changes under a thumb;
  // skipped cards go to the back in the order they were skipped. perms: one card per pattern (permq.js), after the asks.
  function deck(items, perms, cur, skipped) {
    const rest = flat(layout((items || []).filter((i) => i.type !== "perm")));
    const all = [...rest.filter((i) => i.type === "ask"), ...(perms || []), ...rest.filter((i) => i.type !== "ask")];
    const sk = skipped || [], at = (i) => (i.key === cur ? -2 : sk.indexOf(i.key));
    return all.map((i, n) => [i, n]).sort((a, b) => at(a[0]) - at(b[0]) || a[1] - b[1]).map((x) => x[0]);
  }
  // The worker an idea goes to: Ben's pick, the owner the office found, or the suggestion shown on the button.
  function ownerOf(it) { const p = it.p || {}; return it.runBy || p.owner || p.owner_suggest || null; }
  // A question or a permission can come back with the same key, so a hidden one is forgotten once it stopped waiting.
  function prune(gone, live) {
    for (const k of [...gone]) if (/^(ask-|pq:)/.test(k) && !live.has(k)) gone.delete(k);
  }
  const SETTLE_MS = 350;      // a second tap meant for the last card never decides the next one
  function settled(shownAt, now) { return now - (shownAt || 0) >= SETTLE_MS; }

  // The swipe on a card. Reading comes first: a drag counts as a swipe only when it is clearly sideways, approving needs
  // the full distance however fast the finger was, and only "Later" can be flicked. Pulling back before letting go cancels.
  const SWIPE = { slop: 12, edge: 28, yes: 0.42, no: 0.35, flick: 0.2, speed: 0.8 };
  function axis(dx, dy) {
    if (Math.hypot(dx, dy) < SWIPE.slop) return null;
    return Math.abs(dx) >= 1.73 * Math.abs(dy) ? "x" : "y";
  }
  function fromEdge(x, width) { return x < SWIPE.edge || x > width - SWIPE.edge; }
  function swiped(dx, width, v, later) {         // v: px per ms over the last moment; -> 1 right, -1 left, 0 back
    const part = Math.abs(dx) / (width || 1), dir = dx > 0 ? 1 : -1;
    if (v * dir < -0.3) return 0;
    if (dir > 0) return part >= SWIPE.yes ? 1 : 0;
    return part >= SWIPE.no || (later && part >= SWIPE.flick && -v >= SWIPE.speed) ? -1 : 0;
  }

  function section(text, name) {
    const m = new RegExp(`^##\\s*${name}\\s*\\n([\\s\\S]*?)(?=^##\\s|$(?![\\s\\S]))`, "im").exec(text || "");
    return m ? m[1].trim() : "";
  }
  function unfence(t) {
    const m = /^```[^\n]*\n([\s\S]*?)\n?```\s*$/.exec((t || "").trim());
    return m ? m[1].trim() : (t || "").trim();
  }
  function httpsUrl(t) {
    const m = /https:\/\/[^\s)>\]"'`*]+/.exec(t || "");
    return m ? m[0].replace(/[.,;:!?]+$/, "") : null;
  }
  // Everything the draft row shows, read from the queue item; nothing is invented when a field is missing.
  function draftView(q) {
    const body = q.body || "", ask = section(body, "Ask"), approved = section(body, "If approved");
    const paste = pasteByHand(q), email = channelOf(q) === "Email";
    const content = unfence(section(body, "Draft")) || body;
    let account = null, m;
    if ((m = /from \*\*(.+?)\*\*/.exec(ask))) account = m[1];
    else if ((m = /\bas "([^"]+)"/.exec(approved))) account = m[1];
    else if ((m = /\bfrom ([^.\n]+?)\.(?:\s|$)/.exec(approved))) account = m[1];
    const url = paste ? httpsUrl(ask) : null;
    const destination = email ? (q.recipient || (/^To:\s*(.+)$/im.exec(content) || [])[1] || q.target || null) : (url || q.target || null);
    const label = email ? "Approve send" : paste ? "Approve, I'll paste it" : "Approve";
    return { channel: channelOf(q), paste, email, account, destination, content, url, approveLabel: label,
      copyLabel: paste ? "Copy comment" : null, openLabel: url ? "Open post" : null, clipped: !!q.body_clipped };
  }

  // seen: when each draft's whole text came into view (ms), dropped when it leaves or changes.
  function seenTracker() {
    const at = new Map();
    return { show(key, now) { if (!at.has(key)) at.set(key, now); }, hide(key) { at.delete(key); },
      since(key) { return at.has(key) ? at.get(key) : null; }, clear() { at.clear(); } };
  }
  // armed: true until an outward approve, back to true only when the A key is released.
  function keyGuard() {
    let armed = true;
    return { armed: () => armed, spent() { armed = false; }, up(k) { if (String(k).toLowerCase() === "a") armed = true; } };
  }
  // st: { now, seenSince, repeat, armed }. Non-outward rows keep the old behaviour.
  function approveGate(it, st) {
    if (!it) return { ok: false, why: "nothing focused" };
    if (!isOutward(it)) return { ok: true, why: "" };
    st = st || {};
    if (it.q.body_clipped) return { ok: false, why: "too long to check here" };
    if (st.repeat) return { ok: false, why: "key held" };
    if (!st.armed) return { ok: false, why: "release the key first" };
    if (st.seenSince === null || st.seenSince === undefined || st.now - st.seenSince < DWELL_MS)
      return { ok: false, why: "keep the whole draft in view for a moment" };
    return { ok: true, why: "" };
  }
  // Enter takes the suggestion only on a worker's own decision, never on a queue item and never on an outward draft.
  function enterAccepts(it) { return !!it && !isOutward(it) && it.type !== "queue"; }
  function bulkAllowed(list) { return (list || []).length <= 1 || !(list || []).some(isOutward); }

  root.Inbox = { sections, prBadge, waitFor, helpDesk, failed, layout, flat, draftView, channelOf, isOutward, isMissing,
    pasteByHand, approveGate, enterAccepts, bulkAllowed, seenTracker, keyGuard, DWELL_MS,
    deck, ownerOf, prune, settled, SETTLE_MS, axis, fromEdge, swiped };
})(typeof window !== "undefined" ? window : globalThis);
