// Behaviour section of the owner dashboard (/stats/): per page, a click heatmap, a scroll-depth curve, the buy-button
// hesitation rate and the click, rage, dead, dwell and time-to-click tables. Reads ?section=behaviour of the stats
// function with the token typed on the page (never stored). Counts only; see netlify/lib/behaviour.mjs.
(function () {
  var SVG = "http://www.w3.org/2000/svg";
  function esc(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function el(name, attrs, parent) {
    var e = document.createElementNS(SVG, name);
    for (var k in attrs) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }
  function table(title, rows, headers) {
    if (!rows.length) return "<h3>" + esc(title) + "</h3><p class='stats-note'>None yet.</p>";
    return "<h3>" + esc(title) + "</h3><div class='stats-scroll'><table class='stats-t'><thead><tr>" +
      headers.map(function (h, i) { return "<th" + (i ? " class='num'" : "") + ">" + esc(h) + "</th>"; }).join("") +
      "</tr></thead><tbody>" + rows.map(function (r) {
        return "<tr>" + r.map(function (c, i) { return "<td" + (i ? " class='num'" : "") + ">" + esc(c) + "</td>"; }).join("") + "</tr>";
      }).join("") + "</tbody></table></div>";
  }
  function pct(v) { return v == null ? "n/a" : v + "%"; }
  function secs(ms) { return (Math.round(ms / 100) / 10) + " s"; }

  // A page drawn as cols x rows cells; each cell's opacity is its count over the busiest cell's.
  function heatmap(grid, cols, rows, label) {
    var w = 200, h = 400, cw = w / cols, ch = h / rows, max = 0;
    for (var k in grid) if (grid[k] > max) max = grid[k];
    var svg = el("svg", { viewBox: "0 0 " + w + " " + h, role: "img", "aria-label": label });
    for (var c in grid) {
      var i = +c, n = grid[c];
      el("rect", { x: (i % cols) * cw, y: Math.floor(i / cols) * ch, width: cw, height: ch, "class": "bx-cell", "fill-opacity": (0.08 + 0.92 * n / max).toFixed(3) }, svg);
    }
    if (!max) { var t = el("text", { x: 10, y: 24, "class": "bx-label" }, svg); t.textContent = "No data yet"; }
    return svg;
  }
  function scrollCurve(scrollPct) {
    var w = 300, h = 160, pad = 28, xs = [0, 25, 50, 75, 100], ys = [100].concat(scrollPct.map(function (v) { return v || 0; }));
    var svg = el("svg", { viewBox: "0 0 " + w + " " + h, role: "img", "aria-label": "Share of views reaching each scroll depth: " + scrollPct.map(pct).join(", ") });
    el("line", { x1: pad, y1: h - pad, x2: w - 8, y2: h - pad, "class": "bx-axis" }, svg);
    el("line", { x1: pad, y1: 8, x2: pad, y2: h - pad, "class": "bx-axis" }, svg);
    var pts = xs.map(function (x, i) { return [pad + (x / 100) * (w - pad - 20), (h - pad) - (ys[i] / 100) * (h - pad - 8)]; });
    el("polyline", { points: pts.map(function (p) { return p.join(","); }).join(" "), "class": "bx-curve" }, svg);
    pts.forEach(function (p, i) {
      el("circle", { cx: p[0], cy: p[1], r: 3.5, "class": "bx-dot" }, svg);
      var t = el("text", { x: p[0], y: h - 10, "text-anchor": "middle", "class": "bx-label" }, svg); t.textContent = xs[i] + "%";
    });
    return svg;
  }
  function figure(caption, svg) {
    var f = document.createElement("figure"); f.className = "bx-fig";
    var c = document.createElement("figcaption"); c.textContent = caption;
    f.appendChild(c); f.appendChild(svg);
    return f;
  }

  function render(box, d, page) {
    var p = null;
    for (var i = 0; i < d.pages.length; i++) if (d.pages[i].page === page) p = d.pages[i];
    var view = box.querySelector(".bx-view");
    view.innerHTML = "";
    if (!p) { view.innerHTML = "<p class='stats-note'>No behaviour data for this page yet.</p>"; return; }
    var hb = p.hesitation.buy, ht = p.hesitation.trial;
    var cards = "<div class='stats-cards'>" +
      "<div class='stats-card'><span class='n'>" + p.views + "</span><span class='l'>views with behaviour data</span></div>" +
      "<div class='stats-card'><span class='n'>" + pct(hb.rate) + "</span><span class='l'>buy-button hesitation (" + hb.noClick + " of " + hb.hovered + " hovers, no click)</span></div>" +
      "<div class='stats-card'><span class='n'>" + pct(ht.rate) + "</span><span class='l'>trial-link hesitation (" + ht.noClick + " of " + ht.hovered + ")</span></div>" +
      "<div class='stats-card'><span class='n'>" + pct(p.scrollPct[1]) + "</span><span class='l'>reach halfway down</span></div></div>";
    view.insertAdjacentHTML("beforeend", cards);
    var figs = document.createElement("div"); figs.className = "bx-grid";
    figs.appendChild(figure("Clicks on the page (left to right = screen width, top to bottom = page length)", heatmap(p.clickGrid, d.grid.cols, d.grid.rows, "Click heatmap for " + p.page)));
    figs.appendChild(figure("Mouse position, " + p.cursor.sampledViews + " sampled views", heatmap(p.cursor.grid, d.grid.cols, d.grid.rows, "Cursor heatmap for " + p.page)));
    figs.appendChild(figure("Scroll depth: share of views reaching each point", scrollCurve(p.scrollPct)));
    view.appendChild(figs);
    var cellNames = ["top left", "top", "top right", "left", "middle", "right", "bottom left", "bottom", "bottom right"];
    var h = table("Clicks by element", p.clicks.map(function (c) {
      var best = 0; for (var j = 1; j < 9; j++) if (c.cells[j] > c.cells[best]) best = j;
      return [c.target, c.clicks, c.cells[best] ? cellNames[best] : ""];
    }), ["Element", "Clicks", "Most clicked part"]);
    h += table("Rage clicks (3 or more within 600 ms)", p.rage.map(function (r) { return [r.target, r.n]; }), ["Element", "Bursts"]);
    h += table("Dead clicks (clicked, nothing happens)", p.dead.map(function (r) { return [r.target, r.n]; }), ["Element", "Clicks"]);
    h += table("Time on screen per view", ["pricing", "buy", "trial"].map(function (k) { return [k, secs(p.dwellMsPerView[k])]; }), ["Section", "Average"]);
    h += table("Time from page load to first click", d.ttfcBuckets.map(function (b) {
      return [b, p.timeToFirstClick.buy[b], p.timeToFirstClick.trial[b]];
    }), ["Time", "Buy", "Trial"]);
    view.insertAdjacentHTML("beforeend", h);
  }

  window.plStatsBehaviour = function (tok, days) {
    var box = document.getElementById("bx-out");
    if (!box) return;
    var d7 = Math.min(90, parseInt(days, 10) || 7);
    fetch("/.netlify/functions/stats?section=behaviour&days=" + d7 + "&token=" + encodeURIComponent(tok))
      .then(function (r) { if (!r.ok) throw new Error(String(r.status)); return r.json(); })
      .then(function (d) {
        box.innerHTML = "<h2 class='stats-h2'>Behaviour</h2><p class='stats-note'>Counts only, no recordings. Cursor data from about 15 in 100 page views outside Europe.</p>" +
          "<div class='bx-controls'><label for='bx-page'>Page</label><select id='bx-page'></select></div><div class='bx-view'></div>";
        var sel = box.querySelector("#bx-page");
        (d.pages || []).forEach(function (p) {
          var o = document.createElement("option"); o.value = p.page; o.textContent = p.page + " (" + p.views + ")"; sel.appendChild(o);
        });
        if (!d.pages || !d.pages.length) { box.querySelector(".bx-view").innerHTML = "<p class='stats-note'>No behaviour data yet.</p>"; return; }
        sel.addEventListener("change", function () { render(box, d, sel.value); });
        render(box, d, sel.value);
      })
      .catch(function () { box.innerHTML = "<p class='stats-note'>Behaviour data could not be loaded.</p>"; });
  };
})();
