// Lenscrib launch switch. This is the ONE file to edit on release day.
//
// Until `live` is true AND the three facts below are filled in, every Lenscrib page
// ships with the free-trial link and the Buy button switched off, says "Not released
// yet", and shows no version, size or date. Nothing here is a claim about the app:
// the facts are copied from the published release (Blobs store lenscrib-files) by hand.
//
//   live      flip to true only after the DMG is in the lenscrib-files Blobs store,
//             LENSCRIB_UPDATE_TOKEN and LENSCRIB_LICENSE_PRIVATE_KEY are set on Netlify,
//             and a test purchase has been delivered (see docs/products/lenscrib.md,
//             "Launch checklist").
//   version   the number in the DMG's name, for example "1.0.0".
//   sizeMb    the DMG's size in whole megabytes, for example "140".
//   released  the release date, ISO form, for example "2026-10-20".
//
// If `live` is true but a fact is missing or malformed, the page stays switched off
// and logs why to the console, so a half-filled launch cannot sell anything.
window.LENSCRIB_LAUNCH = {
  live: true,
  version: "1.0.1",
  sizeMb: "17",
  released: "2026-12-08"
};

(function () {
  var cfg = window.LENSCRIB_LAUNCH || {};
  var problems = [];
  if (cfg.live !== true) problems.push("live is not true");
  if (!/^\d+\.\d+\.\d+$/.test(String(cfg.version || ""))) problems.push("version is not x.y.z");
  if (!/^\d{1,4}$/.test(String(cfg.sizeMb || ""))) problems.push("sizeMb is not a whole number");
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(cfg.released || ""))) problems.push("released is not YYYY-MM-DD");
  var live = problems.length === 0;

  function all(sel) { return Array.prototype.slice.call(document.querySelectorAll(sel)); }

  var TRIAL_HREF = "/.netlify/functions/lenscrib-download?download=1";

  function apply() {
    if (!live) {
      if (cfg.live === true && window.console) console.warn("Lenscrib stays switched off: " + problems.join(", ") + ".");
      // The sticky bar would point at a Buy button that does nothing yet.
      all("[data-lcb-sticky]").forEach(function (el) { if (el.parentNode) el.parentNode.removeChild(el); });
      return;
    }
    all("[data-lcb-pre-only]").forEach(function (el) { el.hidden = true; });
    all("[data-lcb-live-only]").forEach(function (el) { el.hidden = false; });
    all("[data-lcb-gated]").forEach(function (el) {
      var text = el.getAttribute("data-lcb-live-text");
      if (text) el.textContent = text;
      // The only gated link is the trial door. The page names it, but the link written is this constant, never page text.
      if (el.getAttribute("data-lcb-href") === TRIAL_HREF) el.setAttribute("href", TRIAL_HREF);
      el.removeAttribute("aria-disabled");
      el.removeAttribute("disabled");
      el.disabled = false;
    });
    var date = cfg.released;
    try {
      date = new Date(cfg.released + "T00:00:00Z").toLocaleDateString("en-US", { year: "numeric", month: "long", day: "numeric", timeZone: "UTC" });
    } catch (e) { /* keep the ISO date */ }
    all("[data-lcb-facts]").forEach(function (el) {
      el.textContent = "Version " + cfg.version + ", released " + date + ". " + cfg.sizeMb + " MB disk image.";
    });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", apply);
  else apply();
})();
