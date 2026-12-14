// The inbox's rules (Ben 2026-12-13, from the agent-office research), kept apart from the page so test_office.py can
// run them with node. sections(): Ready for review (a PR waiting on Ben) first, then Needs you. waitFor(): the
// one-line "waiting for" summary of a row. prBadge(): the PR's state as a short label and a colour class.
// helpDesk(): who sits at the help desk (a failed or errored run Ben has not opened yet).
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
  root.Inbox = { sections, prBadge, waitFor, helpDesk, failed };
})(typeof window !== "undefined" ? window : globalThis);
