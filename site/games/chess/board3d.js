/* The 3D view of the chess board. board.js loads this file only when a player picks the 3D view, and this file loads
   three.js (MIT, self-hosted) only then. The 2D grid stays in the page under the canvas, at zero opacity, so keyboard
   play and screen readers work the same in both views; this view draws whatever paint() gave the 2D grid and turns
   a click on the canvas into the same click(square) hook. It draws only when something changes, so an idle board
   costs nothing, and pieces glide only when motion is allowed. */
(function () {
  "use strict";
  var THREE_URL = "/assets/vendor/three/three-board-0.187.0.min.js";
  var FILES = "abcdefgh";
  var three = null;

  function loadThree() {
    if (!three) three = import(THREE_URL);
    return three;
  }

  // Any CSS colour (oklch included) to a hex number, by letting a 1x1 canvas parse it.
  var probe = null;
  function cssColor(str, fallback) {
    try {
      if (!probe) { probe = document.createElement("canvas"); probe.width = probe.height = 1; }
      var c = probe.getContext("2d", { willReadFrequently: true });
      c.clearRect(0, 0, 1, 1); c.fillStyle = "#000"; c.fillStyle = str; c.fillRect(0, 0, 1, 1);
      var d = c.getImageData(0, 0, 1, 1).data;
      return (d[0] << 16) | (d[1] << 8) | d[2];
    } catch (e) { return fallback; }
  }

  function still(p) {
    return !!p.still || (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  }

  // Lathe profiles, [radius, height] from the base up. One board square is one unit.
  var BASE = [[0, 0], [0.36, 0], [0.36, 0.06], [0.31, 0.1], [0.3, 0.14], [0.22, 0.2]];
  var PROFILES = {
    p: BASE.concat([[0.13, 0.36], [0.11, 0.46], [0.18, 0.5], [0.18, 0.53], [0.1, 0.56], [0, 0.56]]),
    r: BASE.concat([[0.21, 0.24], [0.2, 0.6], [0.27, 0.66], [0.27, 0.84], [0.2, 0.84], [0.2, 0.78], [0, 0.78]]),
    n: BASE.concat([[0.24, 0.26], [0.24, 0.32], [0, 0.32]]),
    b: BASE.concat([[0.15, 0.36], [0.12, 0.6], [0.19, 0.64], [0.19, 0.67], [0.11, 0.69], [0.16, 0.77], [0.17, 0.85], [0.13, 0.95], [0.06, 1.01], [0, 1.02]]),
    q: BASE.concat([[0.16, 0.36], [0.12, 0.8], [0.21, 0.84], [0.21, 0.87], [0.12, 0.9], [0.23, 1.05], [0.2, 1.09], [0.12, 1.07], [0, 1.07]]),
    k: BASE.concat([[0.16, 0.36], [0.13, 0.88], [0.22, 0.92], [0.22, 0.95], [0.12, 0.98], [0.2, 1.1], [0.17, 1.16], [0, 1.16]])
  };

  function makeKit(T) {
    var geo = {}, seg = 28;
    Object.keys(PROFILES).forEach(function (k) {
      geo[k] = new T.LatheGeometry(PROFILES[k].map(function (pt) { return new T.Vector2(pt[0], pt[1]); }), seg);
    });
    // the knight's head: a horse profile, extruded and bevelled
    var h = new T.Shape();
    [[-0.2, 0.3], [0.18, 0.3], [0.15, 0.48], [0.31, 0.6], [0.33, 0.7], [0.24, 0.77], [0.1, 0.84], [0.05, 0.97], [-0.03, 0.9],
      [-0.15, 0.83], [-0.22, 0.62]].forEach(function (pt, i) { if (i) h.lineTo(pt[0], pt[1]); else h.moveTo(pt[0], pt[1]); });
    h.closePath();
    geo.head = new T.ExtrudeGeometry(h, { depth: 0.2, bevelEnabled: true, bevelThickness: 0.04, bevelSize: 0.03, bevelSegments: 2, curveSegments: 4 });
    geo.head.translate(0, 0, -0.1);
    geo.ball = new T.SphereGeometry(1, 20, 14);
    geo.box = new T.BoxGeometry(1, 1, 1);
    geo.tile = new T.BoxGeometry(1, 0.06, 1);
    geo.dot = new T.CircleGeometry(0.15, 24);
    geo.ring = new T.RingGeometry(0.4, 0.47, 32);
    geo.frameOut = new T.RingGeometry(0.5, 0.707, 4, 1, Math.PI / 4);   // a square frame: a four-sided ring, turned 45 degrees
    geo.frameIn = new T.RingGeometry(0.42, 0.56, 4, 1, Math.PI / 4);
    var mat = {
      w: new T.MeshStandardMaterial({ color: 0xefe6d8, roughness: 0.45, metalness: 0.04 }),
      b: new T.MeshStandardMaterial({ color: 0x2b2431, roughness: 0.38, metalness: 0.08 })
    };
    return { geo: geo, mat: mat };
  }

  function piece(T, kit, color, type) {
    var g = new T.Group(), m = kit.mat[color], add = function (geom, x, y, z, sx, sy, sz) {
      var mesh = new T.Mesh(geom, m);
      mesh.position.set(x || 0, y || 0, z || 0);
      if (sx) mesh.scale.set(sx, sy, sz);
      mesh.castShadow = true;
      g.add(mesh);
      return mesh;
    };
    add(kit.geo[type]);
    if (type === "p") add(kit.geo.ball, 0, 0.66, 0, 0.14, 0.14, 0.14);
    if (type === "b") add(kit.geo.ball, 0, 1.06, 0, 0.045, 0.045, 0.045);
    if (type === "q") add(kit.geo.ball, 0, 1.13, 0, 0.08, 0.08, 0.08);
    if (type === "k") { add(kit.geo.box, 0, 1.28, 0, 0.06, 0.24, 0.06); add(kit.geo.box, 0, 1.3, 0, 0.18, 0.06, 0.06); }
    if (type === "r") for (var i = 0; i < 4; i++) {
      var a = i * Math.PI / 2;
      add(kit.geo.box, Math.cos(a) * 0.235, 0.88, Math.sin(a) * 0.235, 0.09, 0.08, 0.09);
    }
    if (type === "n") {
      var head = add(kit.geo.head);
      // white knights face the queen's side, black the king's side, both turned a little toward the other army
      head.rotation.y = color === "w" ? Math.PI + 0.45 : 0.45;
    }
    g.userData.code = color + type;
    return g;
  }

  function at(name) { return { x: name.charCodeAt(0) - 97 - 3.5, z: 3.5 - (Number(name[1]) - 1) }; }

  function labels(T, orient, fg) {
    var c = document.createElement("canvas"), n = 1152, u = n / 9;   // 9 units: 8 squares plus a half-unit rim
    c.width = c.height = n;
    var g = c.getContext("2d");
    g.fillStyle = fg; g.font = "600 " + Math.round(u * 0.32) + "px system-ui, sans-serif";
    g.textAlign = "center"; g.textBaseline = "middle";
    for (var i = 0; i < 8; i++) {
      var pos = u * (1 + i), f = FILES[i], r = String(8 - i);
      // the texture lies flat with +x to the right and +z toward the near edge; a black view turns it half a turn
      var draw = function (txt, x, y) {
        g.save(); g.translate(x, y); if (orient === "b") g.rotate(Math.PI); g.fillText(txt, 0, 0); g.restore();
      };
      draw(f, pos, n - u / 4); draw(f, pos, u / 4);
      draw(r, u / 4, pos); draw(r, n - u / 4, pos);
    }
    var tex = new T.CanvasTexture(c);
    tex.colorSpace = T.SRGBColorSpace;
    tex.anisotropy = 4;
    return tex;
  }

  function mount(el, wrap, hooks, p) {
    return loadThree().then(function (T) {
      var canvas = document.createElement("canvas");
      canvas.className = "cb-3d";
      canvas.setAttribute("aria-hidden", "true");
      var renderer;
      try {
        renderer = new T.WebGLRenderer({ canvas: canvas, antialias: true, alpha: true, powerPreference: "low-power" });
      } catch (e) { throw new Error("webgl"); }
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      renderer.shadowMap.enabled = true;
      renderer.shadowMap.type = T.PCFSoftShadowMap;
      wrap.appendChild(canvas);
      wrap.setAttribute("data-3d", "");

      var scene = new T.Scene(), kit = makeKit(T);
      var camera = new T.PerspectiveCamera(32, 1, 0.1, 100);
      scene.add(new T.HemisphereLight(0xfff8f0, 0x3a3046, 1.35));
      var sun = new T.DirectionalLight(0xffffff, 1.9);
      sun.position.set(-4, 11, 5);
      sun.castShadow = true;
      sun.shadow.mapSize.set(1024, 1024);
      var sc = sun.shadow.camera; sc.left = -6; sc.right = 6; sc.top = 6; sc.bottom = -6; sc.near = 1; sc.far = 30;
      sun.shadow.bias = -0.0008;
      scene.add(sun);

      // the board: a rim, 64 tiles, the coordinate letters, and the marks that sit on the tiles
      var rimMat = new T.MeshStandardMaterial({ color: 0x241b2b, roughness: 0.6 });
      var rim = new T.Mesh(kit.geo.box, rimMat);
      rim.scale.set(9, 0.3, 9); rim.position.y = -0.155; rim.receiveShadow = true;
      scene.add(rim);
      var labelMat = new T.MeshBasicMaterial({ transparent: true, depthWrite: false });
      var label = new T.Mesh(new T.PlaneGeometry(9, 9), labelMat);
      label.rotation.x = -Math.PI / 2; label.position.y = -0.004;
      scene.add(label);

      var tiles = {}, marks = {}, pieces = new T.Group(), pool = {};
      scene.add(pieces);
      var flat = function (geom, color, y, opacity) {
        var m = new T.Mesh(geom, new T.MeshBasicMaterial({ color: color, transparent: opacity < 1, opacity: opacity, depthWrite: false }));
        m.rotation.x = -Math.PI / 2; m.position.y = y; m.visible = false;
        return m;
      };
      for (var f = 0; f < 8; f++) for (var r = 0; r < 8; r++) {
        var name = FILES[f] + (r + 1), xz = at(name);
        var tile = new T.Mesh(kit.geo.tile, new T.MeshStandardMaterial({ roughness: 0.7 }));
        tile.position.set(xz.x, -0.03, xz.z); tile.receiveShadow = true;
        tile.userData.shade = (f + r) % 2 ? "light" : "dark";
        scene.add(tile); tiles[name] = tile;
        var mk = { dot: flat(kit.geo.dot, 0x1a1420, 0.003, 0.4), ring: flat(kit.geo.ring, 0x1a1420, 0.003, 0.4),
          out: flat(kit.geo.frameOut, 0x141414, 0.004, 1), inn: flat(kit.geo.frameIn, 0xfafafa, 0.005, 1) };
        Object.keys(mk).forEach(function (k) { mk[k].position.x = xz.x; mk[k].position.z = xz.z; scene.add(mk[k]); });
        marks[name] = mk;
      }

      var colors = { light: 0xece3f3, dark: 0x8a6aa6 }, orient = null, state = null, prefs = p, raf = 0, anims = [], focused = false;
      var drag = null, dropped = false;
      var tint = new T.Color(), mix = new T.Color();

      function readTheme() {
        var plain = ":not([data-sel]):not([data-last]):not([data-check]):not([data-hint]):not([data-wrong]):not([data-target])";
        var l = el.querySelector('[data-shade="light"]' + plain), d = el.querySelector('[data-shade="dark"]' + plain);
        if (l) colors.light = cssColor(getComputedStyle(l).backgroundColor, colors.light);
        if (d) colors.dark = cssColor(getComputedStyle(d).backgroundColor, colors.dark);
        label.visible = prefs.coords !== false;
      }

      // Back the camera off along a fixed slant until the whole rim, and a king on the far rank, fit in the canvas.
      var corners = [[-4.5, 0, 4.5], [4.5, 0, 4.5], [-4.5, 0, -4.5], [4.5, 0, -4.5], [-4, 1.35, -4], [4, 1.35, -4]];
      function fit() {
        var s = orient === "b" ? -1 : 1, v = new T.Vector3();
        for (var d = 9; d < 40; d += 0.25) {
          camera.position.set(0, d * 0.8, d * 0.6 * s);
          camera.lookAt(0, 0, 0.35 * s);
          camera.updateMatrixWorld(); camera.updateProjectionMatrix();
          var ok = corners.every(function (c) {
            v.set(c[0], c[1], c[2] * s).project(camera);
            return Math.abs(v.x) <= 0.97 && Math.abs(v.y) <= 0.97;
          });
          if (ok) return;
        }
      }
      function aim(o) {
        orient = o;
        fit();
        if (labelMat.map) labelMat.map.dispose();
        labelMat.map = labels(T, o, "#e8dff0");
        labelMat.needsUpdate = true;
      }

      function size() {
        var w = wrap.clientWidth, h = wrap.clientHeight;
        if (!w || !h) return;
        renderer.setSize(w, h, false);
        camera.aspect = w / h; camera.updateProjectionMatrix();
        if (orient) fit();
        draw();
      }

      function frame(now) {
        raf = 0;
        var going = false;
        anims = anims.filter(function (a) {
          var t = Math.min(1, (now - a.t0) / a.ms), e = t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
          a.g.position.x = a.x0 + (a.x1 - a.x0) * e;
          a.g.position.z = a.z0 + (a.z1 - a.z0) * e;
          a.g.position.y = a.lift * Math.sin(Math.PI * e);
          if (t < 1) { going = true; return true; }
          a.g.position.y = 0; return false;
        });
        renderer.render(scene, camera);
        if (going) draw();
      }
      function draw() { if (!raf) raf = window.requestAnimationFrame(frame); }

      // Place the pieces for a snapshot. A piece that moved keeps its mesh and glides; the rest snap.
      function placePieces(s) {
        var want = {}, have = {}, moved = [];
        for (var r = 0; r < 8; r++) for (var f = 0; f < 8; f++) {
          var pc = s.board[7 - r][f];
          if (pc) want[FILES[f] + (r + 1)] = pc.color + pc.type;
        }
        Object.keys(pool).forEach(function (sq) { have[sq] = pool[sq]; });
        var next = {};
        Object.keys(want).forEach(function (sq) {   // unchanged squares keep their mesh
          if (have[sq] && have[sq].userData.code === want[sq]) { next[sq] = have[sq]; delete have[sq]; }
        });
        var from = s.last && s.last.from;
        Object.keys(want).forEach(function (sq) {
          if (next[sq]) return;
          var src = null;
          if (from && have[from] && have[from].userData.code === want[sq]) src = from;
          else Object.keys(have).some(function (k) { if (have[k].userData.code === want[sq] && k !== sq) { src = k; return true; } return false; });
          if (src) { next[sq] = have[src]; moved.push([src, sq]); delete have[src]; }
        });
        Object.keys(have).forEach(function (sq) { pieces.remove(have[sq]); });
        var glide = !still(prefs) && !dropped && moved.length > 0 && moved.length <= 2;
        dropped = false;
        Object.keys(want).forEach(function (sq) {
          var g = next[sq], xz = at(sq);
          if (!g) { g = next[sq] = piece(T, kit, want[sq][0], want[sq][1]); pieces.add(g); g.position.set(xz.x, 0, xz.z); }
          g.userData.sq = sq;
          var mv = moved.filter(function (m) { return m[1] === sq; })[0];
          var run = anims.filter(function (a) { return a.g === g; })[0];
          if (mv && glide) {
            anims = anims.filter(function (a) { return a.g !== g; });
            var a0 = at(mv[0]), dist = Math.hypot(xz.x - a0.x, xz.z - a0.z);
            anims.push({ g: g, x0: a0.x, z0: a0.z, x1: xz.x, z1: xz.z, t0: performance.now(), ms: 160 + 45 * Math.min(dist, 6),
              lift: want[sq][1] === "n" ? 0.55 : 0.12 });
          } else if (drag && drag.g === g) {
            // the piece under the pointer stays there until the drag ends
          } else if (!(run && run.x1 === xz.x && run.z1 === xz.z)) {
            // a repaint mid-glide (a selection, a quick reply) lets the glide finish; anything else snaps
            anims = anims.filter(function (a) { return a.g !== g; });
            g.position.set(xz.x, 0, xz.z);
          }
        });
        pool = next;
      }

      function paintTiles(s) {
        var strong = prefs.marks === "strong", hit = function (o, n) { return !!o && (o.from === n || o.to === n); };
        Object.keys(tiles).forEach(function (n) {
          var base = colors[tiles[n].userData.shade], t = null, amt = 0;
          if (s.check === n) { t = 0xe0443a; amt = 0.7; }
          else if (s.sel === n) { t = 0x9b6bd6; amt = 0.6; }
          else if (hit(s.wrong, n)) { t = 0xd9534f; amt = 0.55; }
          else if (hit(s.hint, n)) { t = 0x3fae6a; amt = 0.55; }
          else if (hit(s.last, n)) { t = 0xd6c04e; amt = 0.45; }
          tint.setHex(base);
          if (t !== null) tint.lerp(mix.setHex(t), amt);
          tiles[n].material.color.copy(tint);
          var mk = marks[n], target = !!(s.targets && s.targets[n]), occupied = !!pool[n];
          var showTarget = target && prefs.dests !== false;
          mk.dot.visible = showTarget && !occupied;
          mk.ring.visible = showTarget && occupied;
          mk.dot.material.opacity = mk.ring.material.opacity = strong ? 0.8 : 0.4;
          // strong marks and the keyboard focus draw a black-and-white frame, readable without colour
          var framed = (focused && s.focus === n) || (strong && (s.sel === n || hit(s.last, n) || hit(s.hint, n) || hit(s.wrong, n) || s.check === n));
          mk.out.visible = mk.inn.visible = framed;
        });
      }

      function update(s) {
        if (!s || !s.board) return;
        state = s;
        var o = el.getAttribute("data-orient") || "w";
        if (o !== orient) aim(o);
        placePieces(s);
        paintTiles(s);
        draw();
      }

      // Clicks: a piece under the pointer wins over the square behind it, so a tall piece selects itself.
      var down = null, ray = new T.Raycaster(), ndc = new T.Vector2();
      function aimRay(e) {
        var box = canvas.getBoundingClientRect();
        ndc.set(((e.clientX - box.left) / box.width) * 2 - 1, -((e.clientY - box.top) / box.height) * 2 + 1);
        ray.setFromCamera(ndc, camera);
      }
      // where the pointer meets the board's surface, and the square there
      function onBoard(e) {
        aimRay(e);
        var oy = ray.ray.origin.y, dy = ray.ray.direction.y;
        if (dy >= 0) return null;
        var t = -oy / dy;
        return { x: ray.ray.origin.x + ray.ray.direction.x * t, z: ray.ray.origin.z + ray.ray.direction.z * t };
      }
      function squareOf(pt) {
        if (!pt) return null;
        var f = Math.floor(pt.x + 4), r = Math.floor(4 - pt.z);
        return f >= 0 && f < 8 && r >= 0 && r < 8 ? FILES[f] + (r + 1) : null;
      }
      function squareAt(e) {
        aimRay(e);
        // in blindfold practice the pieces are hidden, so a click goes to the square under the pointer
        var hits = prefs.blind ? [] : ray.intersectObjects(pieces.children, true);
        for (var i = 0; i < hits.length; i++) {
          var o = hits[i].object;
          while (o && !o.userData.sq) o = o.parent;
          if (o) return o.userData.sq;
        }
        return squareOf(onBoard(e));
      }
      // the focus frame follows the keyboard only: a click on the canvas hides it until the next key press
      var byKey = false;
      // A press on a piece that may move can become a drag once the pointer travels a few pixels; otherwise it is a click.
      function onDown(e) {
        byKey = false; onFocus();
        if (e.button !== 0) return;
        down = { x: e.clientX, y: e.clientY, id: e.pointerId, from: null };
        var n = squareAt(e), h = hooks();
        if (n && pool[n] && h && h.canDrag && h.canDrag(n)) down.from = n;
      }
      function onKey() { byKey = true; window.setTimeout(onFocus, 0); }
      function endDrag(e, cancel) {
        var d = drag, h = hooks(); drag = null; down = null;
        var to = cancel ? null : squareOf(onBoard(e));
        if (h && to && to !== d.from && h.dests(d.from).indexOf(to) >= 0) {
          var xz = at(to); d.g.position.set(xz.x, 0, xz.z);
          dropped = true;   // the piece is already there: no glide from the start square
          h.drop(d.from, to);
        } else {
          var back = at(d.from); d.g.position.set(back.x, 0, back.z);
          if (h && h.dragCancel) h.dragCancel(d.from);
        }
        draw();
      }
      function onUp(e) {
        if (drag) { endDrag(e, false); return; }
        if (!down) return;
        var far = Math.abs(e.clientX - down.x) + Math.abs(e.clientY - down.y) > 8;
        down = null;
        if (far) return;
        var n = squareAt(e);
        if (n && hooks()) hooks().click(n);
      }
      function onCancel(e) { if (drag) endDrag(e, true); down = null; }
      function onMove(e) {
        if (!state) return;
        if (down && down.from && !drag && e.pointerId === down.id && Math.abs(e.clientX - down.x) + Math.abs(e.clientY - down.y) >= 6) {
          drag = { from: down.from, g: pool[down.from] };
          anims = anims.filter(function (a) { return a.g !== drag.g; });
          try { canvas.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ }
          var h = hooks(); if (h && h.dragStart) h.dragStart(drag.from);
        }
        if (drag) {
          var pt = onBoard(e);
          if (pt) { drag.g.position.set(Math.max(-4, Math.min(4, pt.x)), 0.35, Math.max(-4, Math.min(4, pt.z))); draw(); }
          return;
        }
        var n = squareAt(e), pc = n && pool[n];
        var live = el.hasAttribute("data-live") || !!state.mover;
        canvas.toggleAttribute("data-point", !!n && live && ((pc && pc.userData.code[0] === state.mover) || !!(state.targets && state.targets[n])));
      }
      function onFocus() {
        var f = byKey && el.contains(document.activeElement);
        if (f !== focused) { focused = f; if (state) { paintTiles(state); draw(); } }
      }
      canvas.addEventListener("pointerdown", onDown);
      canvas.addEventListener("pointerup", onUp);
      canvas.addEventListener("pointermove", onMove);
      canvas.addEventListener("pointercancel", onCancel);
      el.addEventListener("focusin", onFocus);
      el.addEventListener("focusout", onFocus);
      document.addEventListener("keydown", onKey, true);
      var ro = window.ResizeObserver ? new ResizeObserver(size) : null;
      if (ro) ro.observe(wrap); else window.addEventListener("resize", size);
      var lost = function (e) { e.preventDefault(); if (view.onLost) view.onLost(); };
      canvas.addEventListener("webglcontextlost", lost);

      function look(np) { prefs = np; pieces.visible = !np.blind; readTheme(); if (state) { placePieces(state); paintTiles(state); } draw(); }
      function destroy() {
        if (raf) window.cancelAnimationFrame(raf);
        if (ro) ro.disconnect(); else window.removeEventListener("resize", size);
        el.removeEventListener("focusin", onFocus);
        el.removeEventListener("focusout", onFocus);
        document.removeEventListener("keydown", onKey, true);
        canvas.removeEventListener("webglcontextlost", lost);
        scene.traverse(function (o) {
          if (o.isMesh && o.material && !(o.material === kit.mat.w || o.material === kit.mat.b)) o.material.dispose();
        });
        Object.keys(kit.geo).forEach(function (k) { kit.geo[k].dispose(); });
        kit.mat.w.dispose(); kit.mat.b.dispose();
        if (labelMat.map) labelMat.map.dispose();
        renderer.dispose();
        canvas.remove();
        wrap.removeAttribute("data-3d");
      }

      pieces.visible = !prefs.blind;
      readTheme();
      size();
      // pieceCount lets a test check that the 3D pieces match the 2D grid after a run of moves
      var view = { update: update, look: look, destroy: destroy, onLost: null, pieceCount: function () { return pieces.children.length; } };
      return view;
    });
  }

  window.PLBoard3D = { mount: mount };
})();
