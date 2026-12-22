// The permission queue's rules, kept apart from the page so they can be tested with node (test_office.py).
// queue(): one card per pattern, the same pattern (and narrowed form) from several workers is one card; oldest
// first, skipped cards at the back in the order they were skipped. choices(): what each button sends.
(function (root) {
  "use strict";
  function queue(workers, gone, skipped) {
    const groups = new Map();
    for (const w of workers || []) {
      const req = w.perm_request;
      if (!req) continue;
      const cards = req.cards || (req.patterns || []).map((p) => ({ pattern: p, cmd: "", ok: true, wide: false }));
      for (const c of cards) {
        if (gone && gone.has(`pq:${w.id}|${c.pattern}`)) continue;
        const key = `${c.pattern}\u0000${c.narrow || ""}`;
        const g = groups.get(key) || { key, pattern: c.pattern, narrow: c.narrow || null, ok: c.ok !== false,
          wide: !!c.wide, confirm: !!c.confirm, why: c.why || "", blocked: c.blocked || null, t: req.t, who: [] };
        g.who.push({ w, cmd: c.cmd || "", task: req.task || "", t: req.t });
        g.who.sort((a, b) => a.t - b.t);
        g.t = Math.min(g.t, req.t);
        groups.set(key, g);
      }
    }
    const sk = skipped || [];
    return [...groups.values()].sort((a, b) => (sk.indexOf(a.key) - sk.indexOf(b.key)) || (a.t - b.t));
  }
  function firstWord(p) { const m = /^Bash\(([^\s:)]+)/.exec(p); return m ? m[1] : p; }
  // Each choice: [label, action, pattern, confirm]. Always is offered only for a pattern that is grantable and not
  // wide; a wide one offers its narrowed form, with the wide form behind a small link; a never one, Deny only.
  function choices(g) {
    if (!g.ok) return { primary: ["Deny", "deny"], small: [], wide: null };
    const cf = !!g.confirm;            // a one-tool pattern: the tap is the second confirmation the server asks for
    if (!g.wide) return { primary: ["Always allow", "always", g.pattern, cf], small: [["Once", "once", g.pattern, cf], ["Deny", "deny"]], wide: null };
    const wide = [`Allow every ${firstWord(g.pattern)} command`, "always", g.pattern, true];
    if (g.narrow) return { primary: ["Always allow", "always", g.narrow], small: [["Once", "once", g.narrow], ["Deny", "deny"]], wide };
    return { primary: ["Once", "once", g.pattern, true], small: [["Deny", "deny"]], wide };
  }
  // Batch approval (Ben 2026-12-13): cards whose allowed form is the same command with different paths or quoted
  // arguments (three "git -C <repo> worktree add" for three repos) are one family; the first card offers "Allow all".
  function family(g) {
    const c = choices(g);
    if (c.primary[1] !== "always") return null;
    return String(c.primary[2] || g.pattern).replace(/"[^"]*"|'[^']*'/g, "<arg>").replace(/(^|[\s(=])\/[^\s:)]*/g, "$1<path>");
  }
  function batch(q, g) {
    const f = family(g);
    return f ? (q || []).filter((x) => family(x) === f) : [g];
  }
  // A held key repeats, and each decision puts the next card under it: without this, holding A (or Enter, on the
  // focused button) answers every card in the queue. One press is one decision; the arrows and J/K may repeat.
  const DECIDES = ["a", "o", "d", "r", "enter", " "];
  function held(key, repeat) { return !!repeat && DECIDES.includes(String(key).toLowerCase()); }
  root.PermQ = { queue, choices, family, batch, held };
})(typeof window !== "undefined" ? window : globalThis);
