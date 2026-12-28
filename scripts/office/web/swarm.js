// Swarm mode on the page (2026-12-13): the same limits and estimate as swarm.py, so the line Ben reads before he
// starts a swarm is the office's own number. test_office.py checks that both give the same estimate.
(function (root) {
  "use strict";
  const LABEL = { solo: "Solo", fanout: "Fan-out", best: "Best of N", squad: "Squad" };
  const SIZES = { fanout: [10, 20, 40], best: [2, 3], squad: [1, 2, 3] };
  const SIZE_LABEL = { fanout: (n) => `${n} items`, best: (n) => `${n} tries`, squad: (n) => `+${n}` };
  const HINT = {
    fanout: "Many independent read-only items, 10 or more: audits or research across pages or files.",
    best: "One high-stakes coding change, tried 2 or 3 ways; a judge picks one and only that one goes to review.",
    squad: "A lead plans, you approve, then teammates work on separate files in their own worktrees.",
  };
  const PER = 5, AGENTS_MAX = 8, JUDGE = 0.5, LEAD = 0.5;
  const agentsFor = (items) => Math.max(1, Math.min(AGENTS_MAX, Math.ceil(items / PER)));
  const desks = (shape, size) => ({ solo: 1, fanout: 1, best: size, squad: size + 1 })[shape];
  const fmt = (x) => { const s = x.toFixed(1); return s.endsWith(".0") ? s.slice(0, -2) : s; };

  // calib = {shape: factor} from the office (the median of measured swarms over the formula), or none yet
  function estimate(shape, size, calib) {
    let x, how;
    if (shape === "solo") { x = 1; how = "one worker"; }
    else if (shape === "fanout") { const a = agentsFor(size); x = a + LEAD; how = `${size} items over up to ${a} Sonnet subagents`; }
    else if (shape === "best") { x = size + JUDGE; how = `${size} tries plus a judge`; }
    else { x = size + 1; how = `a lead and ${size} teammate${size > 1 ? "s" : ""}`; }
    const base = x, f = shape !== "solo" && calib ? calib[shape] : null;
    if (f) { x = Math.round(base * f * 10) / 10; how += "; adjusted to measured swarms"; }
    const n = desks(shape, size);
    return { x, base, desks: n, text: `About ${fmt(x)}× a normal task's plan usage (${how}); uses ${n} desk${n > 1 ? "s" : ""}.` };
  }

  const STATE = { waiting: "Waiting for desks", planning: "Lead is planning", plan_ready: "Plan ready for you",
    running: "Running", judging: "Judging", done: "Done", stopped: "Stopped" };
  const SHORT = { waiting: "waiting", planning: "planning", plan_ready: "plan ready", running: "running", judging: "judging" };
  const active = (s) => ["waiting", "planning", "plan_ready", "running", "judging"].includes(s.state);

  root.Swarm = { LABEL, SIZES, SIZE_LABEL, HINT, STATE, SHORT, estimate, agentsFor, desks, active };
})(typeof window !== "undefined" ? window : globalThis);
