// The Log sheet's rules, kept apart from the page so test_office.py can run them with node.
// unread(): hours newer than the last one Ben opened. days(): hours grouped by date, newest first.
(function (root) {
  "use strict";
  function unread(hours, lastSeen) {
    if (!lastSeen) return (hours || []).length ? 1 : 0;    // first visit: one dot, not a wall of numbers
    return (hours || []).filter((h) => h.key > lastSeen).length;
  }
  function days(hours) {
    const out = [];
    for (const h of [...(hours || [])].sort((a, b) => (a.key < b.key ? 1 : -1))) {
      const last = out[out.length - 1];
      if (last && last.date === h.date) last.hours.push(h);
      else out.push({ date: h.date, hours: [h] });
    }
    return out;
  }
  root.Hours = { unread, days };
})(typeof window !== "undefined" ? window : globalThis);
