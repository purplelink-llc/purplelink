// The offline page: try again on a tap, on every return to the app, and every few seconds while it is on screen.
// The address is still the one Ben wanted, so a reload lands there.
(function () {
  "use strict";
  let busy = false;
  async function look(told) {
    if (busy || document.hidden) return;
    busy = true;
    const note = document.getElementById("note");
    if (told) note.textContent = "Looking";
    try {
      const r = await fetch("/api/health", { cache: "no-store", signal: AbortSignal.timeout(6000) });
      if (r.ok) { location.reload(); return; }
    } catch (e) { /* still out of reach */ }
    busy = false;
    if (told) note.textContent = "Still out of reach";
  }
  document.getElementById("again").addEventListener("click", () => look(true));
  document.addEventListener("visibilitychange", () => look(false));
  window.addEventListener("online", () => look(false));
  setInterval(() => look(false), 5000);
})();
