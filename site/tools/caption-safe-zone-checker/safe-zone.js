/* Caption Safe-Zone Checker page. External file so the strict CSP permits it. The picture or video is read in the
   browser (createImageBitmap, or a video element on a blob: URL) and is never sent anywhere. Face and text detection
   use the browser's own FaceDetector and TextDetector when it has them. Nothing is faked when it does not. */
(function () {
  "use strict";
  var Z = window.SafeZone;
  var $ = function (id) { return document.getElementById(id); };
  var drop = $("sz-drop");
  if (!Z || !drop) return;

  var fileIn = $("sz-file"), status = $("sz-status"), stage = $("sz-stage"), canvas = $("sz-canvas");
  var scrubWrap = $("sz-scrub-wrap"), scrub = $("sz-scrub"), scrubTime = $("sz-scrub-time");
  var results = $("sz-results"), markOn = $("sz-mark-on");
  var markIn = { top: $("sz-m-top"), bottom: $("sz-m-bottom"), left: $("sz-m-left"), right: $("sz-m-right") };
  var platChecks = Z.ORDER.map(function (id) { return $("sz-p-" + id); });
  var ctx = canvas.getContext("2d");

  var MAX_IMAGE_BYTES = 100 * 1024 * 1024;
  var STYLE = {
    tiktok: { fill: "rgba(0, 200, 190, 0.22)", line: "rgb(0, 224, 210)", dash: [] },
    reels: { fill: "rgba(255, 90, 150, 0.2)", line: "rgb(255, 120, 170)", dash: [12, 7] },
    shorts: { fill: "rgba(255, 190, 40, 0.2)", line: "rgb(255, 205, 70)", dash: [2, 6] }
  };

  var frame = document.createElement("canvas");      // the picture as analysed and shown
  var fctx = frame.getContext("2d", { willReadFrequently: true });
  var hasFrame = false, counted = false, token = 0, video = null, videoUrl = null;
  var checks = { faces: { state: "idle" }, text: { state: "idle" }, density: null };

  function track(type, meta) { if (window.plTrack) window.plTrack(type, meta); }
  function setStatus(msg) { status.textContent = msg; }
  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  /* ---- Loading ---- */

  function drawFrame(src, w, h) {
    var s = Z.analysisSize(w, h, 960);
    frame.width = s.w; frame.height = s.h;
    fctx.drawImage(src, 0, 0, s.w, s.h);
    canvas.width = s.w; canvas.height = s.h;
    hasFrame = true;
    stage.hidden = false;
    runChecks();
  }

  function releaseVideo() {
    if (video) { video.removeAttribute("src"); video.load(); video = null; }
    if (videoUrl) { URL.revokeObjectURL(videoUrl); videoUrl = null; }
  }

  function fmtTime(t) {
    var m = Math.floor(t / 60), s = (t - m * 60).toFixed(1);
    return m + ":" + (s < 10 ? "0" : "") + s;
  }

  function loadImage(file) {
    releaseVideo();
    scrubWrap.hidden = true;
    if (file.size > MAX_IMAGE_BYTES) { setStatus("That image is over 100 MB. Choose a smaller one."); track("tool_outcome", "limit"); return; }
    createImageBitmap(file).then(function (bmp) {
      drawFrame(bmp, bmp.width, bmp.height);
      if (bmp.close) bmp.close();
      setStatus("Showing " + file.name + ".");
    }, function () {
      setStatus("This browser could not read that image. Try a PNG or JPG.");
      track("tool_outcome", "error");
    });
  }

  function loadVideo(file) {
    releaseVideo();
    video = document.createElement("video");
    video.muted = true; video.playsInline = true; video.preload = "auto";
    videoUrl = URL.createObjectURL(file);
    var v = video;
    v.addEventListener("loadedmetadata", function () {
      if (v !== video) return;
      var d = isFinite(v.duration) ? v.duration : 0;
      scrub.max = String(Math.max(0, Math.floor(d * 10) / 10));
      scrub.value = "0";
      scrubWrap.hidden = false;
      scrubTime.textContent = fmtTime(0) + " of " + fmtTime(d);
      v.currentTime = Math.min(0.1, d / 2);
    });
    v.addEventListener("seeked", function () {
      if (v !== video || !v.videoWidth) return;
      scrubTime.textContent = fmtTime(v.currentTime) + " of " + fmtTime(v.duration || 0);
      drawFrame(v, v.videoWidth, v.videoHeight);
      setStatus("Showing " + file.name + " at " + fmtTime(v.currentTime) + ".");
    });
    v.addEventListener("error", function () {
      if (v !== video) return;
      setStatus("This browser cannot play that video. Try an MP4 (H.264), or export one frame as an image and drop that.");
      track("tool_outcome", "error");
    });
    // The address comes from URL.createObjectURL on the chosen file. Only a blob: address is ever handed to the player.
    if (!/^blob:/.test(videoUrl)) { setStatus("This browser could not open that video."); return; }
    v.src = videoUrl.replace(/[^\x21-\x7e]/g, "");
    setStatus("Reading the video.");
  }

  function takeFile(file) {
    if (!file) return;
    if (!counted) { counted = true; track("tool_use", "caption-safe-zone-checker"); }
    var isVideo = /^video\//.test(file.type) || /\.(mp4|mov|m4v|webm)$/i.test(file.name);
    var isImage = /^image\//.test(file.type) || /\.(png|jpe?g|webp|gif|avif)$/i.test(file.name);
    if (isVideo) loadVideo(file);
    else if (isImage) loadImage(file);
    else setStatus("Choose an image (PNG, JPG, WebP) or a video (MP4, MOV, WebM).");
  }

  fileIn.addEventListener("change", function () { takeFile(fileIn.files && fileIn.files[0]); });
  ["dragenter", "dragover"].forEach(function (ev) {
    drop.addEventListener(ev, function (e) { e.preventDefault(); drop.classList.add("is-over"); });
  });
  ["dragleave", "drop"].forEach(function (ev) {
    drop.addEventListener(ev, function (e) { e.preventDefault(); drop.classList.remove("is-over"); });
  });
  drop.addEventListener("drop", function (e) { takeFile(e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0]); });

  scrub.addEventListener("input", function () {
    if (video) video.currentTime = parseFloat(scrub.value) || 0;
  });

  /* ---- Checks ---- */

  function detect(name, label, done) {
    var Ctor = window[name];
    if (typeof Ctor !== "function") { done({ state: "missing", label: label }); return; }
    var my = token;
    var det;
    try { det = new Ctor(name === "FaceDetector" ? { fastMode: true } : undefined); } catch (e) { done({ state: "error", label: label, msg: String(e && e.message || e) }); return; }
    det.detect(frame).then(function (list) {
      if (my !== token) return;
      var boxes = [];
      list.forEach(function (r) { var b = Z.normBox(r.boundingBox, frame.width, frame.height); if (b) boxes.push(b); });
      done({ state: "ran", label: label, boxes: boxes });
    }, function (e) {
      if (my !== token) return;
      done({ state: "error", label: label, msg: String(e && e.message || e) });
    });
  }

  function runChecks() {
    token++;
    var my = token;
    checks = { faces: { state: "running" }, text: { state: "running" }, density: null };
    // Edge estimate, on a smaller copy so it stays quick.
    var s = Z.analysisSize(frame.width, frame.height, 480);
    var small = document.createElement("canvas");
    small.width = s.w; small.height = s.h;
    var sctx = small.getContext("2d", { willReadFrequently: true });
    sctx.drawImage(frame, 0, 0, s.w, s.h);
    var px = sctx.getImageData(0, 0, s.w, s.h).data;
    var gray = new Uint8Array(s.w * s.h);
    for (var i = 0, j = 0; i < px.length; i += 4, j++) gray[j] = (px[i] * 299 + px[i + 1] * 587 + px[i + 2] * 114) / 1000;
    checks.density = Z.densityReport(gray, s.w, s.h, Z.ORDER);
    render();
    detect("FaceDetector", "Faces", function (r) { if (my === token) { checks.faces = r; render(); finish(my); } });
    detect("TextDetector", "Text", function (r) { if (my === token) { checks.text = r; render(); finish(my); } });
  }

  var reported = 0;
  function finish(my) {
    if (checks.faces.state === "running" || checks.text.state === "running" || reported === my) return;
    reported = my;
    track("tool_outcome", "ok");
  }

  /* ---- The caption box ---- */

  function markedBox() {
    if (!markOn.checked) return null;
    var t = parseFloat(markIn.top.value), b = parseFloat(markIn.bottom.value);
    var l = parseFloat(markIn.left.value), r = parseFloat(markIn.right.value);
    if ([t, b, l, r].some(function (n) { return !isFinite(n); })) return null;
    var box = { x: Math.min(l, r) / 100, y: Math.min(t, b) / 100, w: Math.abs(r - l) / 100, h: Math.abs(b - t) / 100 };
    return box.w > 0 && box.h > 0 ? box : null;
  }

  function setBox(x1, y1, x2, y2) {
    var c = function (n) { return String(Math.round(Math.min(100, Math.max(0, n * 100)))); };
    markIn.left.value = c(Math.min(x1, x2)); markIn.right.value = c(Math.max(x1, x2));
    markIn.top.value = c(Math.min(y1, y2)); markIn.bottom.value = c(Math.max(y1, y2));
  }

  function syncMarking() {
    canvas.classList.toggle("is-marking", markOn.checked);
    if (markOn.checked && !markedBox()) setBox(0.08, 0.7, 0.92, 0.82);
    render();
  }
  markOn.addEventListener("change", syncMarking);
  Object.keys(markIn).forEach(function (k) { markIn[k].addEventListener("input", render); });
  platChecks.forEach(function (c) { c.addEventListener("change", render); });

  var dragFrom = null;
  function fracAt(e) {
    var r = canvas.getBoundingClientRect();
    return { x: Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), y: Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)) };
  }
  canvas.addEventListener("pointerdown", function (e) {
    if (!markOn.checked || !hasFrame) return;
    dragFrom = fracAt(e);
    try { canvas.setPointerCapture(e.pointerId); } catch (err) { /* a pointer that cannot be captured still drags */ }
    e.preventDefault();
  });
  canvas.addEventListener("pointermove", function (e) {
    if (!dragFrom) return;
    var p = fracAt(e);
    setBox(dragFrom.x, dragFrom.y, p.x, p.y);
    render();
  });
  function endDrag() { dragFrom = null; }
  canvas.addEventListener("pointerup", endDrag);
  canvas.addEventListener("pointercancel", endDrag);

  /* ---- Drawing ---- */

  function selectedIds() { return Z.ORDER.filter(function (id, i) { return platChecks[i].checked; }); }

  function strokeBox(b, color, width, dash) {
    ctx.save();
    ctx.setLineDash(dash || []);
    ctx.lineWidth = width; ctx.strokeStyle = color;
    ctx.strokeRect(b.x * canvas.width, b.y * canvas.height, b.w * canvas.width, b.h * canvas.height);
    ctx.restore();
  }

  function label(text, x, y, color) {
    var size = Math.max(12, Math.round(canvas.width / 45));
    ctx.save();
    ctx.font = "600 " + size + "px sans-serif";
    ctx.textBaseline = "top";
    var w = ctx.measureText(text).width + 8;
    ctx.fillStyle = "rgba(0, 0, 0, 0.7)";
    ctx.fillRect(x, y, w, size + 6);
    ctx.fillStyle = color;
    ctx.fillText(text, x + 4, y + 3);
    ctx.restore();
  }

  function draw(ids, marked) {
    var W = canvas.width, H = canvas.height;
    ctx.clearRect(0, 0, W, H);
    ctx.drawImage(frame, 0, 0);
    ids.forEach(function (id, n) {
      var st = STYLE[id];
      Z.rects(id).forEach(function (r) {
        ctx.fillStyle = st.fill;
        ctx.fillRect(r.x * W, r.y * H, r.w * W, r.h * H);
      });
      var zn = Z.ZONES[id];
      var safe = { x: zn.left, y: zn.top, w: 1 - zn.left - zn.right, h: 1 - zn.top - zn.bottom };
      strokeBox({ x: safe.x, y: safe.y, w: safe.w, h: safe.h }, st.line, Math.max(2, W / 360), st.dash);
      label(zn.name, safe.x * W + 6, safe.y * H + 6 + n * Math.max(12, Math.round(W / 45)) * 1.5, st.line);
    });
    (checks.faces.boxes || []).forEach(function (b) { strokeBox(b, "rgb(255, 255, 255)", Math.max(2, W / 300)); });
    (checks.text.boxes || []).forEach(function (b) { strokeBox(b, "rgb(190, 150, 255)", Math.max(2, W / 300)); });
    if (marked) {
      ctx.save();
      ctx.fillStyle = "rgba(255, 255, 255, 0.14)";
      ctx.fillRect(marked.x * W, marked.y * H, marked.w * W, marked.h * H);
      ctx.restore();
      strokeBox(marked, "rgb(255, 255, 255)", Math.max(3, W / 240), [6, 4]);
    }
  }

  /* ---- Results as text ---- */

  function detectorLine(r, noun, name) {
    if (r.state === "running") return name + ": checking.";
    if (r.state === "missing") return name + ": not checked. This browser has no " + name + " (the Shape Detection API is in some Chrome and Edge builds, not in Safari or Firefox). Use the caption box and the estimate below.";
    if (r.state === "error") return name + ": not checked. The browser's detector failed (" + r.msg + ").";
    if (!r.boxes.length) return name + ": checked, and it found no " + noun + ". Detectors miss things, so this is not proof there are none.";
    return name + ": checked, and it found " + r.boxes.length + " " + (r.boxes.length === 1 ? noun.replace(/s$/, "") : noun) + ".";
  }

  function platformResult(id, marked) {
    var inputs = {
      faces: checks.faces.state === "ran" ? checks.faces.boxes : null,
      texts: checks.text.state === "ran" ? checks.text.boxes : null,
      marked: marked
    };
    var hard = Z.assess(inputs, id).map(Z.sentence);
    var est = [];
    var dens = checks.density && checks.density.platforms[id];
    if (dens) dens.forEach(function (d) {
      if (d.busy) est.push("Estimate: a lot of fine, high-contrast detail sits under the " + d.label + " (" + Z.pct(d.density) + " of its pixels, against " + Z.pct(checks.density.average) + " across the frame). It could be text, or only a busy background.");
    });
    return { hard: hard, est: est };
  }

  function renderResults(ids, marked) {
    results.textContent = "";
    var summary = [];

    var done = el("div", "sz-box");
    done.appendChild(el("h3", null, "What was checked"));
    var ul = el("ul", "sz-list");
    ul.appendChild(el("li", null, detectorLine(checks.faces, "faces", "FaceDetector")));
    ul.appendChild(el("li", null, detectorLine(checks.text, "text blocks", "TextDetector")));
    ul.appendChild(el("li", null, marked ? "Caption box: checked, using the area you marked." : "Caption box: not checked. Turn on Mark the caption area to place one."));
    ul.appendChild(el("li", null, "Edge estimate: ran. It measures fine high-contrast detail under each zone. It cannot read text or tell text from texture."));
    if (!Z.isVertical(frame.width, frame.height)) {
      ul.appendChild(el("li", null, "This frame is " + frame.width + " by " + frame.height + ", not 9:16. The zones are drawn as shares of this frame, so crop or resize to vertical before you trust them."));
    }
    done.appendChild(ul);
    results.appendChild(done);

    if (!ids.length) { results.appendChild(el("p", "sz-note", "Choose at least one platform to compare.")); return "No platform selected."; }

    var warned = 0;
    ids.forEach(function (id) {
      var r = platformResult(id, marked);
      var box = el("div", "sz-box");
      box.appendChild(el("h3", null, Z.ZONES[id].name));
      var any = r.hard.length || r.est.length;
      if (any) warned++;
      box.appendChild(el("p", "sz-verdict" + (any ? " is-warn" : ""), r.hard.length ? "Warning" : r.est.length ? "Possible problem (estimate)" : "No warning from the checks that ran"));
      if (any) {
        var l = el("ul", "sz-list");
        r.hard.concat(r.est).forEach(function (s) { l.appendChild(el("li", null, s)); });
        box.appendChild(l);
      }
      results.appendChild(box);
    });
    summary.push(warned + " of " + ids.length + " platforms flagged");
    return summary.join(". ");
  }

  function render() {
    if (!hasFrame) return;
    var ids = selectedIds(), marked = markedBox();
    draw(ids, marked);
    var sum = renderResults(ids, marked);
    var f = checks.faces.state === "ran" ? checks.faces.boxes.length + " faces detected" : "faces not checked";
    var t = checks.text.state === "ran" ? checks.text.boxes.length + " text blocks detected" : "text not checked";
    canvas.setAttribute("aria-label", "Your frame with the interface zones of " + (ids.map(function (i) { return Z.ZONES[i].name; }).join(", ") || "no platform") +
      " drawn over it. " + f + ", " + t + ". " + sum + ". The results below describe each warning in text.");
  }
})();
