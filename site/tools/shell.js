// Tool rail behaviour (markup from scripts/tools_rail.py, layout in shell.css). Without this file the rail is a
// plain list of links on wide screens and the "All tools" back link on smaller ones.
//
// - Groups fold. The group holding this tool starts open; the others remember how the visitor left them.
// - A filter box finds a tool by name across every group.
// - The rail collapses to a strip of group icons (remembered); a group icon opens it on that group.
// - Under 760px the rail is a drawer, opened from the "All tools" back link.
// - Hovering or focusing a tool link fetches that page ahead of the click, so switching tools is quick.
(() => {
  const rail = document.querySelector("[data-tool-rail]");
  if (!rail) return;
  const root = document.documentElement;
  const KEY = "pl_tool_rail";
  const GROUPS_KEY = "pl_tool_rail_groups";
  const read = (k) => { try { return localStorage.getItem(k); } catch (e) { return null; } };
  const write = (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* ignore */ } };
  const wide = () => window.innerWidth >= 1100;
  const phone = () => window.innerWidth < 760;
  const svg = (d, cls) => `<svg class="${cls}" aria-hidden="true" focusable="false" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">${d}</svg>`;

  // The rail starts below the sticky topbar, whose height changes with the wordmark and font load.
  const topbar = document.querySelector(".topbar");
  const setTop = () => { if (topbar) root.style.setProperty("--tool-rail-top", topbar.getBoundingClientRect().height + "px"); };
  setTop();
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(setTop);

  // Open or strip, from the saved choice and the window width (theme.js made the same call before paint).
  const state = () => (read(KEY) === "collapsed" || !wide() ? "strip" : "open");
  const sync = () => {
    root.setAttribute("data-rail", state());
    toggle.setAttribute("aria-expanded", String(root.getAttribute("data-rail") === "open"));
    toggle.setAttribute("aria-label", root.getAttribute("data-rail") === "open" ? "Collapse the tool list" : "Expand the tool list");
  };

  // Head: collapse button.
  const head = rail.querySelector(".tool-rail-head");
  const toggle = document.createElement("button");
  toggle.type = "button";
  toggle.className = "tool-rail-btn";
  toggle.setAttribute("aria-controls", "tool-rail");
  toggle.innerHTML = svg('<rect x="3.5" y="4" width="13" height="12" rx="2"/><path d="M8 4v12"/>', "");
  head.appendChild(toggle);

  // Filter box.
  const find = document.createElement("div");
  find.className = "tool-rail-find";
  find.innerHTML = '<label class="visually-hidden" for="tool-rail-filter">Find a tool</label>' +
    '<input type="search" id="tool-rail-filter" placeholder="Find a tool" autocomplete="off" spellcheck="false">';
  head.insertAdjacentElement("afterend", find);
  const input = find.querySelector("input");
  const empty = document.createElement("p");
  empty.className = "tool-rail-empty";
  empty.setAttribute("role", "status");
  find.insertAdjacentElement("afterend", empty);

  // Groups become buttons that fold their list.
  let saved = {};
  try { saved = JSON.parse(read(GROUPS_KEY) || "{}") || {}; } catch (e) { saved = {}; }
  const groups = [...rail.querySelectorAll(".tool-rail-group")].map((g) => {
    const p = g.querySelector(".tool-rail-group-head");
    const list = g.querySelector("ul");
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = p.className;
    btn.id = p.id;
    btn.setAttribute("aria-controls", list.id);
    btn.innerHTML = p.innerHTML + svg('<path d="M7.5 5l5 5-5 5"/>', "tool-rail-chev");
    p.replaceWith(btn);
    const key = g.dataset.group;
    const open = g.hasAttribute("data-current") || saved[key] === true;
    const set = (on) => { btn.setAttribute("aria-expanded", String(on)); list.hidden = !on; };
    set(open);
    return { g, btn, list, key, set, links: [...list.querySelectorAll("a")] };
  });
  const saveGroups = () => {
    const out = {};
    groups.forEach((x) => { if (!x.g.hasAttribute("data-current")) out[x.key] = x.btn.getAttribute("aria-expanded") === "true"; });
    write(GROUPS_KEY, JSON.stringify(out));
  };

  // Recently used tools (site.js keeps the list), shown as the first group when there are any besides this page.
  try {
    const recent = (JSON.parse(read("pl_recent_tools") || "[]") || [])
      .filter((t) => t && typeof t.href === "string" && /^\/tools\/[a-z0-9-]+\/$/.test(t.href) && t.href !== location.pathname)
      .slice(0, 4);
    if (recent.length) {
      const byHref = new Map();
      groups.forEach((x) => x.links.forEach((a) => byHref.set(a.getAttribute("href"), a.textContent)));
      const items = recent.filter((t) => byHref.has(t.href));
      if (items.length) {
        const g = document.createElement("div");
        g.className = "tool-rail-group";
        g.dataset.group = "recent";
        g.innerHTML = '<p class="tool-rail-group-head" id="rail-h-recent">' +
          svg('<circle cx="10" cy="10" r="6.5"/><path d="M10 6.5V10l2.5 1.5"/>', "tool-rail-icon") +
          '<span class="tool-rail-group-name">Recently used</span></p><ul aria-labelledby="rail-h-recent"></ul>';
        const ul = g.querySelector("ul");
        items.forEach((t) => {
          const li = document.createElement("li");
          const a = document.createElement("a");
          a.href = t.href;
          a.textContent = byHref.get(t.href);
          li.appendChild(a);
          ul.appendChild(li);
        });
        rail.querySelector(".tool-rail-groups").prepend(g);
      }
    }
  } catch (e) { /* ignore */ }

  // Overlay (strip on a narrower screen) and drawer (phone).
  const scrim = document.createElement("div");
  scrim.className = "tool-rail-scrim";
  scrim.hidden = true;
  document.body.appendChild(scrim);
  let opener = null;
  const closeBtn = document.createElement("button");
  closeBtn.type = "button";
  closeBtn.className = "tool-rail-btn";
  closeBtn.setAttribute("aria-label", "Close the tool list");
  closeBtn.innerHTML = svg('<path d="M5.5 5.5l9 9M14.5 5.5l-9 9"/>', "");
  closeBtn.hidden = true;
  head.appendChild(closeBtn);

  const floating = () => rail.classList.contains("is-overlay") || rail.classList.contains("is-drawer");
  const openFloating = (cls, from) => {
    opener = from || null;
    rail.classList.add(cls);
    closeBtn.hidden = false;
    toggle.hidden = cls === "is-drawer";
    if (cls === "is-drawer") {
      scrim.hidden = false;
      root.classList.add("tool-rail-locked");
      rail.setAttribute("role", "dialog");
      rail.setAttribute("aria-modal", "true");
    }
    const cur = rail.querySelector('a[aria-current="page"]');
    (cur || input).focus({ preventScroll: true });
    if (cur) cur.scrollIntoView({ block: "center" });
  };
  const closeFloating = () => {
    if (!floating()) return;
    rail.classList.remove("is-overlay", "is-drawer");
    rail.removeAttribute("role");
    rail.removeAttribute("aria-modal");
    scrim.hidden = true;
    root.classList.remove("tool-rail-locked");
    closeBtn.hidden = true;
    toggle.hidden = false;
    if (opener) opener.focus();
    opener = null;
  };
  closeBtn.addEventListener("click", closeFloating);
  scrim.addEventListener("click", closeFloating);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && floating()) { e.preventDefault(); closeFloating(); return; }
    // Keep focus inside the phone drawer while it is open.
    if (e.key === "Tab" && rail.classList.contains("is-drawer")) {
      const f = [...rail.querySelectorAll("a[href], button:not([hidden]), input")].filter((el) => el.offsetParent !== null);
      if (!f.length) return;
      if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
      else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
    }
  });
  document.addEventListener("click", (e) => {
    if (rail.classList.contains("is-overlay") && !rail.contains(e.target)) closeFloating();
  });

  toggle.addEventListener("click", () => {
    if (root.getAttribute("data-rail") === "open") { write(KEY, "collapsed"); sync(); return; }
    if (wide()) { write(KEY, "open"); sync(); return; }
    openFloating("is-overlay", toggle);
  });

  groups.forEach((x) => {
    x.btn.addEventListener("click", () => {
      if (root.getAttribute("data-rail") === "strip" && !floating()) {
        // In the strip, a group icon opens the rail on that group.
        groups.forEach((y) => { if (!y.g.hasAttribute("data-current")) y.set(y === x); });
        x.set(true);
        if (wide()) { write(KEY, "open"); sync(); x.btn.focus(); } else openFloating("is-overlay", x.btn);
        return;
      }
      x.set(x.btn.getAttribute("aria-expanded") !== "true");
      saveGroups();
    });
  });

  // The back link opens the drawer on a phone. Elsewhere it stays a link to /tools/.
  const back = document.querySelector('main .back-link[href="/tools/"]');
  if (back) {
    back.setAttribute("aria-controls", "tool-rail");
    back.addEventListener("click", (e) => {
      if (!phone()) return;
      e.preventDefault();
      openFloating("is-drawer", back);
    });
  }

  // Filter: show matching tools in every group; clearing it puts the folds back.
  const norm = (t) => t.toLowerCase().replace(/\s+/g, " ").trim();
  const filter = () => {
    const terms = norm(input.value).split(" ").filter(Boolean);
    const recentGroup = rail.querySelector('.tool-rail-group[data-group="recent"]');
    if (recentGroup) recentGroup.hidden = terms.length > 0;
    if (!terms.length) {
      groups.forEach((x) => {
        x.g.hidden = false;
        x.links.forEach((a) => { a.parentElement.hidden = false; });
        x.set(x.g.hasAttribute("data-current") || saved[x.key] === true);
      });
      empty.textContent = "";
      return;
    }
    let shown = 0;
    groups.forEach((x) => {
      let n = 0;
      x.links.forEach((a) => {
        const hit = terms.every((t) => norm(a.textContent + " " + a.getAttribute("href")).includes(t));
        a.parentElement.hidden = !hit;
        if (hit) n++;
      });
      x.g.hidden = n === 0;
      if (n) { x.list.hidden = false; x.btn.setAttribute("aria-expanded", "true"); }
      shown += n;
    });
    empty.textContent = shown ? `${shown} ${shown === 1 ? "tool" : "tools"}` : "No tool matches. The full list is on the All tools page.";
  };
  input.addEventListener("input", filter);
  input.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && input.value) { e.stopPropagation(); input.value = ""; filter(); }
    if (e.key === "Enter") {
      const first = [...rail.querySelectorAll(".tool-rail-groups li:not([hidden]) a")].find((a) => a.offsetParent !== null);
      if (first) first.click();
    }
  });
  window.addEventListener("storage", (e) => { if (e.key === GROUPS_KEY) { try { saved = JSON.parse(e.newValue || "{}") || {}; } catch (er) { /* ignore */ } } });
  // Folding writes the choice; keep the in-memory copy in step for the filter reset.
  rail.addEventListener("click", (e) => {
    if (e.target.closest("button.tool-rail-group-head")) {
      try { saved = JSON.parse(read(GROUPS_KEY) || "{}") || {}; } catch (er) { /* ignore */ }
    }
  });

  // Fetch a tool page ahead of the click. Prefetch only (no prerender): a prerendered page would run its scripts
  // and count as a visit (site.js records recent tools on load). Skipped on Save-Data and 2g connections.
  const conn = navigator.connection;
  const lean = conn && (conn.saveData || /(^|-)2g$/.test(conn.effectiveType || ""));
  const rules = window.HTMLScriptElement && HTMLScriptElement.supports && HTMLScriptElement.supports("speculationrules");
  const fetched = new Set([location.pathname]);
  const warm = (a) => {
    const href = a && a.getAttribute("href");
    if (lean || !href || fetched.has(href) || !href.startsWith("/tools/")) return;
    fetched.add(href);
    if (rules) {
      const tag = document.createElement("script");
      tag.type = "speculationrules";
      tag.textContent = JSON.stringify({ prefetch: [{ source: "list", urls: [href] }] });
      document.head.appendChild(tag);
    } else {
      const link = document.createElement("link");
      link.rel = "prefetch";
      link.href = href;
      document.head.appendChild(link);
    }
  };
  const near = (e) => warm(e.target.closest && e.target.closest(".tool-rail-group a"));
  rail.addEventListener("pointerover", near);
  rail.addEventListener("focusin", near);
  rail.addEventListener("touchstart", near, { passive: true });

  // Keep the state right when the window is resized (a phone rotated, a window dragged narrower).
  let last = window.innerWidth;
  window.addEventListener("resize", () => {
    setTop();
    const w = window.innerWidth;
    if ((w >= 1100) !== (last >= 1100) || (w >= 760) !== (last >= 760)) closeFloating();
    last = w;
    sync();
  }, { passive: true });

  sync();
  const cur = rail.querySelector('a[aria-current="page"]');
  if (cur && root.getAttribute("data-rail") === "open") {
    const box = rail.querySelector(".tool-rail-groups");
    const top = cur.offsetTop - box.offsetTop;
    if (top > box.clientHeight - 60) box.scrollTop = top - box.clientHeight / 3;
  }
})();
