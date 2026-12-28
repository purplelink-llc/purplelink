// Exercise figures for /start/ and the home page. Each move is a few body
// points at the start and the finish of one repetition. Knees and elbows are
// solved from limb lengths, so no limb stretches part-way through a movement.
// _build/figures.mjs uses this same file to write the static drawings into the
// pages; in the browser it only animates them, and only when asked.
(function (root) {
  var L = { thigh: 58, shin: 58, upper: 36, fore: 35 };
  var INK = "#16181D", PROP = "#A9AFBA";

  // p: [start, middle, finish] or [start, finish] for each point.
  var MOVES = {
    chair: {
      name: "Stand up from a chair",
      desc: ["Sitting near the front of a chair, feet flat, leaning forward a little.", "Standing upright in front of the chair."],
      prop: chair(58, 176, 1),
      hip: [[98, 163], [124, 146], [149, 111]], sho: [[114, 101], [160, 95], [150, 47]],
      ank: [[150, 226]], toe: [[172, 230]], hand: [[166, 122], [208, 112], [170, 112]], knee: 1, elbow: 1
    },
    wall: {
      name: "Wall push-up",
      desc: ["Standing at arm's length from a wall, hands flat on it at chest height, body straight.", "Elbows bent, chest close to the wall, body still straight."],
      prop: '<path d="M250 14h18v222h-18z" fill="' + PROP + '"/>',
      hip: [[154, 121], [181, 136]], sho: [[178, 62], [218, 85]],
      ank: [[112, 226]], toe: [[133, 230]], hand: [[244, 84]], knee: 1, elbow: 1, straight: 1
    },
    row: {
      name: "Backpack row",
      desc: ["Leaning forward with one hand on a chair seat and a backpack hanging from the other hand.", "The backpack pulled up to the ribs, elbow behind the body."],
      prop: chair(176, 160, -1),
      hip: [[92, 128]], sho: [[150, 101]], ank: [[108, 226]], toe: [[130, 230]],
      hand: [[152, 169], [122, 133]], far: [[192, 153]], knee: 1, elbow: 1, pack: 1
    },
    bridge: {
      name: "Hip bridge",
      desc: ["Lying on the back, knees bent, feet flat on the floor.", "Hips lifted so the body slopes in a line from shoulders to knees."],
      prop: "",
      hip: [[133, 218], [126, 188]], sho: [[70, 220]], ank: [[192, 226]], toe: [[214, 230]], hand: [[136, 229]], knee: 1, elbow: 1, lie: 1
    },
    heel: {
      name: "Heel raise",
      desc: ["Standing behind a chair with both hands on its back, heels on the floor.", "Heels lifted, weight on the balls of the feet."],
      prop: chair(196, 176, -1),
      hip: [[134, 112], [139, 96]], sho: [[134, 48], [140, 32]], ank: [[134, 226], [140, 210]], toe: [[156, 230]], hand: [[195, 100], [196, 98]], knee: 1, elbow: 1, straight: 1
    }
  };

  // Seat top at y; back on the left (dir 1) or on the right-hand person's side.
  function chair(x, y, dir) {
    var bx = dir === 1 ? x - 10 : x - 4, legs = 236 - y;
    return '<g fill="' + PROP + '"><path d="M' + bx + " " + (y - 76) + "h9v" + (76 + legs) + 'h-9z"/><path d="M' + bx + " " + y + 'h64v9h-64z"/><path d="M' + (bx + 55) + " " + y + "h9v" + legs + 'h-9z"/></g>';
  }
  function at(p, t) {
    if (p.length === 1) return p[0];
    if (p.length === 2) return [p[0][0] + (p[1][0] - p[0][0]) * t, p[0][1] + (p[1][1] - p[0][1]) * t];
    var a = (1 - t) * (1 - 2 * t), b = 4 * t * (1 - t), c = t * (2 * t - 1);
    return [0, 1].map(function (i) { return a * p[0][i] + b * p[1][i] + c * p[2][i]; });
  }
  // Joint between a and b for two bones of length la, lb, bending to one side.
  function joint(a, b, la, lb, side) {
    var dx = b[0] - a[0], dy = b[1] - a[1], d = Math.min(Math.hypot(dx, dy), la + lb - 0.01) || 0.01;
    var m = (la * la - lb * lb + d * d) / (2 * d), h = Math.sqrt(Math.max(0, la * la - m * m)) * side;
    return [a[0] + (dx * m - dy * h) / d, a[1] + (dy * m + dx * h) / d];
  }
  function along(a, b, d) {
    var l = Math.hypot(b[0] - a[0], b[1] - a[1]);
    return [a[0] + (b[0] - a[0]) * d / l, a[1] + (b[1] - a[1]) * d / l];
  }
  function line(pts, w, col) {
    return '<path d="M' + pts.map(function (p) { return p[0].toFixed(1) + " " + p[1].toFixed(1); }).join("L") + '" stroke="' + (col || INK) + '" stroke-width="' + w + '"/>';
  }
  function body(id, t) {
    var m = MOVES[id], hip = at(m.hip, t), sho = at(m.sho, t), ank = at(m.ank, t), toe = at(m.toe, t), hand = at(m.hand, t);
    if (m.straight) hip = along(ank, sho, 115.6);
    var kn = joint(hip, ank, L.thigh, L.shin, -m.knee), el = joint(sho, hand, L.upper, L.fore, m.elbow);
    var tl = Math.hypot(sho[0] - hip[0], sho[1] - hip[1]), ux = (sho[0] - hip[0]) / tl, uy = (sho[1] - hip[1]) / tl;
    var head = m.lie ? [sho[0] - 30, sho[1] - 1] : [sho[0] + ux * 29 + 2, sho[1] + uy * 29];
    var s = m.prop + '<path d="M0 236h320v8H0z" fill="' + INK + '"/>';
    s += '<g fill="none" stroke-linecap="round" stroke-linejoin="round">';
    if (m.far) s += line([sho, joint(sho, at(m.far, t), L.upper, L.fore, 1), at(m.far, t)], 11, "#6B717C");
    s += line([hip, kn, ank, toe], 14) + line([hip, sho], 19) + "</g>";
    if (m.pack) s += '<rect x="' + (hand[0] - 17).toFixed(1) + '" y="' + hand[1].toFixed(1) + '" width="34" height="42" rx="8" fill="' + PROP + '"/>';
    s += '<g fill="none" stroke-linecap="round" stroke-linejoin="round">' + line([sho, el, hand], 17, "var(--fig-ground, #fff)") + line([sho, el, hand], 11) + "</g>";
    return s + '<circle cx="' + head[0].toFixed(1) + '" cy="' + head[1].toFixed(1) + '" r="14" fill="' + INK + '"/>';
  }
  function svg(id, t, label) {
    return '<svg viewBox="20 ' + (MOVES[id].lie ? "130 270 114" : "-14 270 258") + '" role="img" aria-label="' + label.replace(/'/g, "&#39;") + '">' + body(id, t) + "</svg>";
  }
  root.LWYL_FIG = { MOVES: MOVES, body: body, svg: svg };

  if (!root.document) return;
  var reduce = root.matchMedia("(prefers-reduced-motion: reduce)");
  // Three slow repetitions, then stop at the finish-to-start position.
  function play(el, id, reps, done) {
    if (el._raf) cancelAnimationFrame(el._raf);
    var t0 = null, REP = 3200;
    (function step(now) {
      if (t0 === null) t0 = now;
      var p = (now - t0) / REP;
      if (p >= reps) { el.innerHTML = body(id, 0); el._raf = 0; if (done) done(); return; }
      el.innerHTML = body(id, (1 - Math.cos((p % 1) * 2 * Math.PI)) / 2);
      el._raf = requestAnimationFrame(step);
    })(performance.now());
  }
  function stop(el, id) { cancelAnimationFrame(el._raf); el._raf = 0; el.innerHTML = body(id, 0); }
  // <div data-fig="chair"> holds a start and a finish drawing. With motion
  // allowed, a button plays the movement in the first drawing.
  function wire(box) {
    var id = box.dataset.fig, first = box.querySelector("svg");
    if (!first || !MOVES[id] || reduce.matches) return;
    var b = document.createElement("button"), on = false;
    b.type = "button"; b.className = "fig-play"; b.textContent = "Show the movement";
    function off() { on = false; b.textContent = "Show the movement"; }
    b.addEventListener("click", function () {
      if (on) { stop(first, id); off(); return; }
      on = true; b.textContent = "Stop"; play(first, id, 3, off);
    });
    box.appendChild(b);
    if (box.hasAttribute("data-fig-once")) play(first, id, 1);
  }
  Array.prototype.forEach.call(document.querySelectorAll("[data-fig]"), wire);
})(typeof window === "undefined" ? globalThis : window);
