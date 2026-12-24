/* Lecture Video to Slides page. External file so the strict CSP permits it. The video is played from a blob: URL made
   from the chosen file, so it is never sent anywhere. Frames are drawn to a canvas, the slide changes are found by
   LectureSlides (lecture-slides-core.js), and kept frames are stored as JPEG blobs. */
(function () {
  "use strict";
  var LS = window.LectureSlides;
  var $ = function (id) { return document.getElementById(id); };
  var drop = $("ls-drop");
  if (!LS || !drop) return;

  var MAX_SAMPLES = 5401, MAX_SLIDES = 400, GRAY_W = 320, SEEK_TIMEOUT = 8000, PROBES = 16;
  var SAME = 0.0001; // two pictures this close count as the same
  var fileIn = $("ls-file"), work = $("ls-work"), video = $("ls-video"), stage = $("ls-stage"), draw = $("ls-draw"), regionEl = $("ls-region"), cropEl = $("ls-crop"), boxErr = $("ls-box-error");
  var statusEl = $("ls-status"), progWrap = $("ls-progress-wrap"), prog = $("ls-progress"), progText = $("ls-progress-text");
  var runBtn = $("ls-run"), cancelBtn = $("ls-cancel"), scrub = $("ls-scrub"), scrubOut = $("ls-scrub-out"), addBtn = $("ls-add");
  var fromIn = $("ls-from"), toIn = $("ls-to"), intIn = $("ls-interval"), sens = $("ls-sens"), builds = $("ls-builds");
  var sizeSel = $("ls-size"), planEl = $("ls-plan"), areaSel = $("ls-area"), movingBox = $("ls-moving"), drawBtn = $("ls-draw-btn"), clearBtn = $("ls-clear");
  var rIn = { x: $("ls-rx"), y: $("ls-ry"), w: $("ls-rw"), h: $("ls-rh") };
  var results = $("ls-results"), resHead = $("ls-res-h"), thumbs = $("ls-thumbs"), countEl = $("ls-count"), staleEl = $("ls-stale");
  var saveBtn = $("ls-save"), linkEl = $("ls-link"), allBtn = $("ls-all"), noneBtn = $("ls-none");
  var viewer = $("ls-viewer"), viewCanvas = $("ls-view-canvas"), viewTitle = $("ls-view-h"), viewKeep = $("ls-view-keep"), viewPrev = $("ls-view-prev"), viewNext = $("ls-view-next"), viewClose = $("ls-view-close");

  var source = null, pdfUrl = null, duration = 0, region = null, slides = [], outputKey = "", partial = "";
  var added = []; // pictures the visitor asked for: { t, keep }. Kept for the whole file, also when a search leaves them out
  var running = false, saving = "", cancelled = false, counted = false, loadGen = 0, viewAt = 0, viewGen = 0;

  function track(type, meta) { if (window.plTrack) window.plTrack(type, meta); }
  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; }
  function setStatus(msg) { statusEl.textContent = msg; }
  function bytes(n) { return n >= 1048576 ? (n / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(n / 1024)) + " KB"; }
  function count(n, one, many) { return n.toLocaleString("en-US") + " " + (n === 1 ? one : many || one + "s"); }
  function wait(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  function span(sec) {
    if (sec < 60) return count(Math.max(1, Math.round(sec)), "second");
    return "about " + count(Math.round(sec / 60), "minute");
  }

  /* ---------- loading the video ---------- */

  var CANNOT = "This browser cannot play that file. The video is probably in a format browsers do not support, such as HEVC (H.265), MKV or AVI. " +
    "Convert it to MP4 with H.264 video, for example with HandBrake or ffmpeg, and choose the new file.";

  function release(o) { if (!o) return; o.el.onerror = o.el.onloadeddata = o.el.ondurationchange = null; o.el.removeAttribute("src"); o.el.load(); URL.revokeObjectURL(o.url); }

  /* Open a file in a video element of its own and resolve once a picture can be drawn from it. Nothing on the page changes
     until then, so a file that does not work leaves the present video and its slides alone. */
  function openVideo(f) {
    return new Promise(function (resolve, reject) {
      var v = document.createElement("video"), o = { el: v, url: URL.createObjectURL(f), file: f }, timer = null, nudge = null;
      function end(msg) {
        clearTimeout(timer); clearTimeout(nudge);
        v.onerror = v.onloadeddata = v.ondurationchange = null;
        if (msg) { release(o); reject(new Error(msg)); return; }
        v.pause(); o.duration = v.duration; o.w = v.videoWidth; o.h = v.videoHeight; resolve(o);
      }
      function known() { return isFinite(v.duration) && v.duration > 0; }
      v.muted = true; v.playsInline = true; v.setAttribute("playsinline", ""); v.preload = "auto";
      timer = setTimeout(function () { end("The video took too long to open. Try it again. If it still does not open, convert it to MP4 with H.264 video and choose the new file."); }, 20000);
      /* Some phones load no picture until the video plays. It is muted and is paused again as soon as the picture is there. */
      nudge = setTimeout(function () { var p = v.play(); if (p && p.catch) p.catch(function () {}); }, 2500);
      v.onerror = function () { end(CANNOT); };
      v.onloadeddata = function () {
        v.onloadeddata = null; clearTimeout(nudge);
        if (!v.videoWidth || !v.videoHeight) { end("This browser found no picture in that file. If it is a video, convert it to MP4 with H.264 video, for example with HandBrake or ffmpeg, and choose the new file."); return; }
        if (known()) { end(); return; }
        /* Recordings made in a browser often do not say how long they are. Jumping far past the end makes the browser find out. */
        clearTimeout(timer);
        timer = setTimeout(function () { end("This browser cannot tell how long that video is. Convert it to MP4 with H.264 video and choose the new file."); }, 8000);
        v.ondurationchange = function () { if (known()) end(); };
        v.currentTime = 1e7;
      };
      v.src = o.url.replace(/[^\x21-\x7e]/g, ""); v.load(); // a blob: address made by the browser; nothing else may pass
    });
  }

  async function loadFile(f) {
    if (running || saving) { setStatus(running ? "A search is running. Cancel it first, then choose another video." : saving + " Choose another video when it is done."); return; }
    if (!counted) { counted = true; track("tool_use", "lecture-video-to-slides"); }
    var still = source ? " " + source.file.name + " is still open." : "", o;
    if (!/^video\//.test(f.type) && !/\.(mp4|m4v|mov|webm)$/i.test(f.name)) {
      setStatus("That is not a video file. Choose an MP4, WebM or MOV file." + still); track("tool_outcome", "error"); return;
    }
    var gen = ++loadGen;
    setStatus("Opening " + f.name + "…");
    try { o = await openVideo(f); }
    catch (err) { if (gen === loadGen) { setStatus(err.message + still); track("tool_outcome", "error"); } return; }
    if (gen !== loadGen) { release(o); return; } // another file was chosen meanwhile
    if (running || saving) { release(o); setStatus("The new video was not opened because the page was busy. Choose it again."); return; }
    var old = source;
    if (viewer.open) viewer.close();
    source = o; duration = o.duration;
    setDrawing(false);
    slides = []; added = []; partial = ""; dropPdf(); region = null; areaSel.value = "keep"; renderRegion(); renderResults();
    video.onerror = function () { if (source === o) setStatus("The preview cannot be shown. You can still try Find slides."); };
    video.src = o.url; release(old);
    $("ls-file-info").textContent = f.name + " (" + LS.fmtTime(duration) + ", " + o.w + " by " + o.h + " pixels, " + bytes(f.size) + ")";
    drop.classList.add("has-file"); $("ls-pick").textContent = "Choose another video";
    scrub.max = String(Math.ceil(duration)); fromIn.value = "0:00"; toIn.value = LS.fmtTime(duration);
    showPosition(0);
    work.hidden = false; setStatus("Video ready. Choose Find slides to start.");
    updatePlan();
  }

  /* ---------- seeking ---------- */

  /* The search and every saved picture use source.el, a video element that is not on the page, so the preview stays where
     the visitor left it. Resolves once the frame at t can be drawn. Rejects when the browser never gets there, so a frame
     from the wrong moment is never taken for the right one. */
  var stopSeek = null;
  /* The last frame of a video often cannot be reached, so a time at the very end means just before it. */
  function frameTime(t) { return Math.max(0, Math.min(t, Math.max(0, duration - 0.05))); }
  function seekTo(t) {
    var v = source.el;
    return new Promise(function (resolve, reject) {
      var done = false, to = null, short = null, handle = null;
      var rvfc = typeof v.requestVideoFrameCallback === "function";
      var target = frameTime(t);
      function end(ok) {
        if (done) return; done = true; stopSeek = null;
        clearTimeout(to); clearTimeout(short);
        if (handle != null) v.cancelVideoFrameCallback(handle);
        v.removeEventListener("seeked", onSeeked); v.removeEventListener("error", onError);
        if (ok) resolve(); else { var e = new Error("seek"); e.at = t; reject(e); }
      }
      function onError() { end(false); }
      function onSeeked() {
        if (v.seeking) return;
        /* seeked means the frame is decoded. The frame callback confirms it was presented, but on a paused video it can be
           slow or never come, so it only gets a short wait. */
        if (rvfc) { handle = v.requestVideoFrameCallback(function () { handle = null; end(true); }); short = setTimeout(function () { end(true); }, 80); } else end(true);
      }
      stopSeek = function () { end(false); };
      if (Math.abs(v.currentTime - target) < 0.001 && v.readyState >= 2 && !v.seeking) { short = setTimeout(function () { end(true); }, 30); return; }
      v.addEventListener("seeked", onSeeked); v.addEventListener("error", onError);
      to = setTimeout(function () { end(false); }, SEEK_TIMEOUT);
      v.currentTime = target;
    });
  }
  /* One retry: a single slow seek is common on a busy computer. */
  function seekSure(t) { return seekTo(t).catch(function (e) { if (cancelled) throw e; return seekTo(t); }); }
  function showPosition(t) {
    var text = LS.fmtTime(t);
    scrub.value = String(t === duration ? Math.ceil(t) : Math.floor(t)); scrubOut.textContent = text; scrub.setAttribute("aria-valuetext", text + " of " + LS.fmtTime(duration));
  }
  scrub.addEventListener("input", function () {
    var t = Math.min(parseFloat(scrub.value), duration); showPosition(t); video.currentTime = Math.min(t, Math.max(0, duration - 0.05));
  });

  /* ---------- the box ---------- */

  /* With the box cropped away, dim what the PDF will lose. */
  function showCrop() {
    var on = !!region && areaSel.value === "crop";
    cropEl.hidden = !on; if (!on) return;
    var W = source.w, H = source.h, r = LS.largestClearRect(W, H, region); // the same sum as capture(), so the preview is what the PDF gets
    cropEl.style.left = r.x / W * 100 + "%"; cropEl.style.top = r.y / H * 100 + "%"; cropEl.style.width = r.w / W * 100 + "%"; cropEl.style.height = r.h / H * 100 + "%";
  }
  function placeRegion() {
    regionEl.hidden = !region; areaSel.disabled = !region || running;
    clearBtn.disabled = running || (!region && Object.keys(rIn).every(function (k) { return !Number(rIn[k].value); }));
    showCrop();
    if (!region) return;
    regionEl.style.left = region.x * 100 + "%"; regionEl.style.top = region.y * 100 + "%";
    regionEl.style.width = region.w * 100 + "%"; regionEl.style.height = region.h * 100 + "%";
  }
  function fillFields() {
    var v = region || { x: 0, y: 0, w: 0, h: 0 };
    Object.keys(rIn).forEach(function (k) { rIn[k].value = Math.round(v[k] * 100); });
  }
  function renderRegion() { fillFields(); placeRegion(); updateStale(); updatePlan(); }
  function setRegion(r) {
    /* Whole percentages, so the fields, the box on the picture and the search all use the same numbers. */
    if (r) { var x = Math.round(r.x * 100), y = Math.round(r.y * 100); r = { x: x / 100, y: y / 100, w: (Math.round((r.x + r.w) * 100) - x) / 100, h: (Math.round((r.y + r.h) * 100) - y) / 100 }; }
    region = LS.normRect(r);
  }
  function fromFields() {
    var p = function (k) { var n = parseFloat(rIn[k].value); return isNaN(n) ? 0 : n / 100; };
    setRegion(LS.normRect({ x: p("x"), y: p("y"), w: p("w"), h: p("h") }));
    placeRegion(); updateStale();
  }
  Object.keys(rIn).forEach(function (k) {
    rIn[k].addEventListener("input", fromFields);
  });
  clearBtn.addEventListener("click", function () { region = null; areaSel.value = "keep"; renderRegion(); drawBtn.focus(); });

  /* Drawing is a mode, so that a finger on the picture scrolls the page the rest of the time. */
  var dragStart = null, dragId = null, before = null;
  function setDrawing(on) {
    stage.classList.toggle("is-drawing", on); drawBtn.setAttribute("aria-pressed", String(on));
    drawBtn.textContent = on ? "Drag on the picture" : "Draw a box";
    dragStart = dragId = null;
  }
  function frac(e) {
    var b = draw.getBoundingClientRect();
    return { x: Math.max(0, Math.min(1, (e.clientX - b.left) / b.width)), y: Math.max(0, Math.min(1, (e.clientY - b.top) / b.height)) };
  }
  drawBtn.addEventListener("click", function () {
    var on = !stage.classList.contains("is-drawing");
    setDrawing(on);
    if (on) stage.scrollIntoView({ block: "nearest" });
  });
  draw.addEventListener("pointerdown", function (e) {
    if (running || saving || dragId != null || !e.isPrimary || e.button !== 0) return;
    dragId = e.pointerId; dragStart = frac(e); before = region; draw.setPointerCapture(e.pointerId);
  });
  function dragTo(p) {
    setRegion({ x: Math.min(dragStart.x, p.x), y: Math.min(dragStart.y, p.y), w: Math.abs(p.x - dragStart.x), h: Math.abs(p.y - dragStart.y) });
    renderRegion();
  }
  draw.addEventListener("pointermove", function (e) {
    if (e.pointerId !== dragId) return;
    dragTo(frac(e));
  });
  draw.addEventListener("pointerup", function (e) {
    if (e.pointerId !== dragId) return;
    var p = frac(e), moved = Math.abs(p.x - dragStart.x) >= 0.01 && Math.abs(p.y - dragStart.y) >= 0.01;
    if (moved) dragTo(p);
    if (!moved || !region) { region = before; renderRegion(); setDrawing(true); return; } // a tap is not a box
    setDrawing(false); drawBtn.focus();
  });
  draw.addEventListener("pointercancel", function (e) { if (e.pointerId === dragId) { region = before; renderRegion(); setDrawing(true); } });

  /* ---------- settings ---------- */

  function boxError() {
    var n = {}; Object.keys(rIn).forEach(function (k) { n[k] = rIn[k].value.trim() === "" ? 0 : Number(rIn[k].value); });
    if (!n.x && !n.y && !n.w && !n.h) return "";
    var bad = ["x", "y", "w", "h"].find(function (k) { return !(n[k] >= 0 && n[k] <= 100 && Number.isInteger(n[k])); });
    if (bad) return { error: "The box needs whole numbers from 0 to 100.", field: rIn[bad] };
    if (!n.w || !n.h) return { error: "The box needs a width and a height. Choose Remove the box to search without one.", field: n.w ? rIn.h : rIn.w };
    if (n.x + n.w > 100) return { error: "Left plus width cannot be more than 100.", field: rIn.w };
    if (n.y + n.h > 100) return { error: "Top plus height cannot be more than 100.", field: rIn.h };
    if (n.w * n.h > 9000) return { error: "The box covers almost the whole picture. Make it smaller.", field: rIn.w };
    return "";
  }
  function readSettings() {
    var from = LS.parseTime(fromIn.value), to = LS.parseTime(toIn.value), interval = intIn.value.trim() === "" ? NaN : Number(intIn.value);
    if (isNaN(from)) return { error: "Start is not a time. Use minutes and seconds, such as 1:30.", field: fromIn };
    if (isNaN(to)) return { error: "End is not a time. Use minutes and seconds, such as 45:00.", field: toIn };
    if (from >= duration) return { error: "Start must be earlier than the end of the video (" + LS.fmtTime(duration) + ").", field: fromIn };
    if (to === Math.floor(duration)) to = duration; // the field shows whole seconds; the last part of a second belongs too
    if (to > duration) return { error: "End must be no later than the end of the video (" + LS.fmtTime(duration) + ").", field: toIn };
    if (from >= to) return { error: "Start must be earlier than End.", field: fromIn };
    if (!(interval >= 0.5 && interval <= 60 && Number.isInteger(interval * 2))) return { error: "Seconds between looks must be from 0.5 to 60, in steps of 0.5.", field: intIn };
    var box = boxError(); if (box) return box;
    return { from: from, to: to, interval: interval, threshold: parseFloat(sens.value), builds: builds.value };
  }
  function updatePlan() {
    if (!source) return;
    var s = readSettings(), box = boxError();
    boxErr.textContent = box ? box.error : ""; boxErr.hidden = !box;
    updateStale();
    [fromIn, toIn, intIn, rIn.x, rIn.y, rIn.w, rIn.h].forEach(function (n) { if (s.field === n || (box && box.field === n)) n.setAttribute("aria-invalid", "true"); else n.removeAttribute("aria-invalid"); });
    planEl.classList.toggle("is-error", !!s.error);
    if (s.error) { planEl.textContent = s.error; return; }
    var p = LS.planSamples(s.from, s.to, s.interval, MAX_SAMPLES);
    planEl.textContent = p.capped
      ? "This needs " + count(p.needed, "look") + " and the limit is " + MAX_SAMPLES.toLocaleString("en-US") + ", so they will be " + "about " + (Math.round(p.interval * 100) / 100) + " seconds apart. Set Start and End to do it in parts."
      : count(p.times.length, "look") + " at the video, one every " + (s.interval === 1 ? "second" : s.interval + " seconds") + ".";
  }
  [fromIn, toIn, intIn].concat(Object.keys(rIn).map(function (k) { return rIn[k]; })).forEach(function (n) { n.addEventListener("input", updatePlan); });

  /* ---------- the search ---------- */

  function outputSettings() { return JSON.stringify([sizeSel.value, region ? areaSel.value : "keep", region && areaSel.value !== "keep" ? region : null]); }
  function isStale() { return slides.length > 0 && (outputSettings() !== outputKey || !!boxError()); }
  /* Pictures already taken do not follow a later change of size or box, so saving and adding wait for a new search or for
     the old settings. Otherwise a webcam someone asked to cover would still be in the PDF. */
  function updateStale() {
    var on = isStale();
    staleEl.hidden = !on;
    if (on) dropPdf();
    if (!running && !saving) { saveBtn.disabled = on || !kept().length; addBtn.disabled = on; }
  }
  [sizeSel, areaSel].forEach(function (n) { n.addEventListener("change", function () { showCrop(); updateStale(); }); });

  /* The middle colour of the pixels just around a rectangle, so a covered webcam blends into the slide. */
  function edgeColour(g, x, y, w, h, W, H) {
    var px = [];
    function take(x0, y0, w0, h0) {
      x0 = Math.max(0, x0); y0 = Math.max(0, y0); w0 = Math.min(w0, W - x0); h0 = Math.min(h0, H - y0);
      if (w0 < 1 || h0 < 1) return;
      var d = g.getImageData(x0, y0, w0, h0).data;
      for (var i = 0; i < d.length; i += 4) px.push([d[i], d[i + 1], d[i + 2]]);
    }
    if (y >= 3) take(x, y - 3, w, 2);
    if (y + h + 3 <= H) take(x, y + h + 1, w, 2);
    if (x >= 3) take(x - 3, y, 2, h);
    if (x + w + 3 <= W) take(x + w + 1, y, 2, h);
    if (!px.length) return "rgb(0, 0, 0)";
    return "rgb(" + [0, 1, 2].map(function (c) { return px.map(function (p) { return p[c]; }).sort(function (a, b) { return a - b; })[px.length >> 1]; }).join(", ") + ")";
  }

  /* t: when the slide was first seen, for its label. from: the moment the picture is taken at, when that is later. */
  function capture(t, from) {
    var vw = source.w, vh = source.h, area = region ? areaSel.value : "keep", colors = tint();
    var rect = area === "crop" ? LS.largestClearRect(vw, vh, region) : { x: 0, y: 0, w: vw, h: vh };
    var small = sizeSel.value === "small", scale = small ? Math.min(1, 1280 / rect.w) : 1;
    var cw = Math.max(1, Math.round(rect.w * scale)), ch = Math.max(1, Math.round(rect.h * scale));
    var c = document.createElement("canvas"); c.width = cw; c.height = ch;
    var g = c.getContext("2d"); g.imageSmoothingQuality = "high";
    g.drawImage(source.el, rect.x, rect.y, rect.w, rect.h, 0, 0, cw, ch);
    if (area === "cover") {
      var x = Math.floor(region.x * cw), y = Math.floor(region.y * ch), w = Math.ceil((region.x + region.w) * cw) - x, h = Math.ceil((region.y + region.h) * ch) - y;
      g.fillStyle = edgeColour(g, x, y, w, h, cw, ch); g.fillRect(x, y, w, h);
    }
    var tw = 480, th = Math.max(1, Math.round(tw * ch / cw)), tc = document.createElement("canvas"); tc.width = tw; tc.height = th;
    var tg = tc.getContext("2d"); tg.imageSmoothingQuality = "high"; tg.drawImage(c, 0, 0, tw, th);
    var thumb = tc.toDataURL("image/jpeg", 0.75);
    return new Promise(function (resolve, reject) {
      c.toBlob(function (blob) {
        c.width = c.height = 0;
        if (blob && blob.type === "image/jpeg") resolve({ t: t, taken: frameTime(from == null ? t : from), blob: blob, thumb: thumb, w: cw, h: ch, tint: colors, keep: true });
        else reject(new Error("The picture at " + LS.fmtTime(t) + " could not be saved, probably because memory ran out. Choose the smaller slide size and try again."));
      }, "image/jpeg", small ? 0.8 : 0.9);
    });
  }

  function setBusy(on) {
    if (on) setDrawing(false);
    Array.prototype.forEach.call(document.querySelectorAll("#ls-work input, #ls-work select, #ls-work button, #ls-results button, #ls-results input, #ls-file"), function (n) { if (n !== cancelBtn) n.disabled = on; });
    drop.classList.toggle("is-busy", on);
    if (!on) { placeRegion(); updateCount(); }
  }
  function setRunning(on) {
    running = on; setBusy(on);
    runBtn.hidden = on; cancelBtn.hidden = !on; cancelBtn.disabled = false; progWrap.hidden = !on;
  }

  /* The small grey copy of the picture at t that slides are compared with. */
  var gc = document.createElement("canvas"), gx = gc.getContext("2d", { willReadFrequently: true });
  function grayHeight() { return Math.max(8, Math.round(GRAY_W * source.h / source.w)); }
  async function look(t) {
    var h = grayHeight();
    await seekSure(t);
    if (gc.width !== GRAY_W || gc.height !== h) { gc.width = GRAY_W; gc.height = h; }
    gx.imageSmoothingQuality = "high"; gx.drawImage(source.el, 0, 0, GRAY_W, h);
    return LS.toGray(gx.getImageData(0, 0, GRAY_W, h).data, GRAY_W, h);
  }

  /* The grey copy is blind to color, so before two pictures count as the same, a very small color copy is compared too. */
  var tc80 = document.createElement("canvas"), tx = tc80.getContext("2d", { willReadFrequently: true });
  function tint() {
    var w = GRAY_W / 4, h = Math.floor(grayHeight() / 4);
    if (tc80.width !== w || tc80.height !== h) { tc80.width = w; tc80.height = h; }
    tx.imageSmoothingQuality = "high"; tx.drawImage(source.el, 0, 0, w, h);
    return tx.getImageData(0, 0, w, h).data;
  }
  /* What the PDF leaves out of the picture: nothing, the covered box, or everything the crop removes. */
  function pdfMask() {
    var h = grayHeight(); if (!region || areaSel.value === "keep") return null;
    var m = LS.makeSkip(GRAY_W, h, region);
    return areaSel.value === "crop" ? LS.joinSkip(m, LS.skipOutside(GRAY_W, h, LS.largestClearRect(source.w, source.h, region), source.w, source.h)) : m;
  }
  function sameTint(a, b, skip) {
    var w = GRAY_W / 4, off = 0;
    for (var i = 0; i < a.length; i += 4) {
      var c = i / 4, x = c % w, y = (c - x) / w;
      if (skip && skip[(y * 4 + 2) * GRAY_W + x * 4 + 2]) continue;
      if (Math.max(Math.abs(a[i] - b[i]), Math.abs(a[i + 1] - b[i + 1]), Math.abs(a[i + 2] - b[i + 2])) > LS.NOISE && ++off > 2) return false;
    }
    return true;
  }

  async function run() {
    var s = readSettings();
    if (s.error) { setStatus(s.error); var box = s.field.closest("details"); if (box) box.open = true; s.field.focus(); return; }
    var plan = LS.planSamples(s.from, s.to, s.interval, MAX_SAMPLES), times = plan.times;
    if (plan.capped) track("tool_outcome", "limit");
    var vw = source.w, vh = source.h, gh = grayHeight();
    var skip = LS.makeSkip(GRAY_W, gh, region);
    if (region && areaSel.value === "crop") skip = pdfMask();

    var mine = added.filter(function (o) { return o.t >= s.from && o.t <= s.to; }), outside = added.length - mine.length;
    var before = slides.filter(function (o) { return o.gray && o.t >= s.from && o.t <= s.to; }), sameAs = Math.min(s.threshold / 4, 0.0005); // the detector's own limit for "shown before"
    /* The slide in list that shows the same as gray, or -1. */
    function match(list, gray, limit) {
      var best = -1, least = limit;
      list.forEach(function (o, i) { var d = o.gray ? LS.diffFraction(o.gray, gray, skip) : 1; if (d <= least && (best < 0 || d < least)) { best = i; least = d; } });
      return best;
    }
    var found = [], key = outputSettings(), capAt = null, failed = null, busy = null, det = null, began = Date.now(), started = began, lastSay = 0, reached = s.from;
    cancelled = false; setRunning(true); prog.value = 0; progText.textContent = "Looking for slides…";
    setStatus("Looking for slides. You can cancel at any time."); cancelBtn.focus();
    try {
      if (movingBox.checked && s.to - s.from > 5) {
        var pairs = [];
        progText.textContent = "Checking for a webcam or other moving parts…";
        for (var k = 0; k < PROBES && !cancelled; k++) {
          var at = s.from + (s.to - s.from - 1) * (k + 0.5) / PROBES, one = await look(at);
          if (!cancelled) pairs.push([one, await look(at + 0.8)]);
        }
        busy = LS.busyMask(pairs, GRAY_W, gh, skip);
        if (busy && busy.skip) skip = LS.joinSkip(skip, busy.skip);
      }
      det = new LS.Detector({ threshold: s.threshold, builds: s.builds, skip: skip });
      var take = async function (hit, now) {
        if (!hit || cancelled) return true;
        if (!hit.replace && found.length >= MAX_SLIDES) { capAt = hit.at; return false; }
        var shot = await capture(hit.at, now);
        shot.gray = det.kept[det.kept.length - 1]; shot.loose = !!hit.loose;
        var old = match(before, shot.gray, sameAs); if (old >= 0) shot.keep = before[old].keep; // deselected before, deselected again
        if (hit.replace) found[found.length - 1] = shot; else found.push(shot);
        return true;
      };
      started = Date.now();
      for (var i = 0; i < times.length && !cancelled; i++) {
        var t = times[i];
        if (!(await take(det.push(t, await look(t)), t))) break;
        reached = t;
        /* After the last look there may be nothing later to compare with, so a slide that only just appeared is checked
           half a second earlier instead. */
        var atEnd = i === times.length - 1, near = t + 0.5 < (atEnd ? s.to : times[i + 1]) ? t + 0.5 : atEnd ? Math.max(s.from, frameTime(t) - 0.5) : null;
        if (near != null && det.wantsCloser() && !cancelled) {
          if (!(await take(det.push(Math.max(t, near), await look(near)), near))) break;
          reached = Math.max(t, near);
        }
        var now = Date.now();
        if (!cancelled && (now - lastSay > 700 || i === times.length - 1)) {
          lastSay = now; prog.value = (i + 1) / (times.length + mine.length) * 100;
          var left = (now - started) / (i + 1) * (times.length + mine.length - i - 1) / 1000;
          progText.textContent = LS.fmtTime(t) + " of " + LS.fmtTime(s.to) + ". " + count(found.length, "slide") + " so far." + (i > 9 && left > 5 ? " Time left: " + span(left) + "." : "");
        }
        if (i % 20 === 19) await wait(0);
      }
      if (!cancelled && capAt == null) await take(det.finish(), reached);
      /* Pictures the visitor asked for are taken again with the present settings. Where the search found the same slide,
         the visitor's picture takes its place. */
      for (var m = 0; m < mine.length && !cancelled; m++) {
        progText.textContent = "Taking the pictures you added again, " + (m + 1) + " of " + mine.length + ".";
        var g = await look(mine[m].t), again = await capture(mine[m].t), same = match(found.map(function (o) { return o.mine || !sameTint(o.tint, again.tint, skip) ? {} : o; }), g, SAME);
        again.mine = mine[m]; again.keep = mine[m].keep; again.gray = g;
        /* A slide that came back later is a second showing: another slide lies between, so the picture gets its own place. */
        if (same >= 0 && found.some(function (o) { return (o.t - found[same].t) * (o.t - mine[m].t) < 0; })) same = -1;
        if (same >= 0) { again.t = found[same].t; found[same] = again; } else insert(found, again);
        prog.value = (times.length + m + 1) / (times.length + mine.length) * 100;
      }
      for (var z = found.length - 1; z >= 0 && found.length > MAX_SLIDES; z--) if (!found[z].mine) capAt = found.splice(z, 1)[0].t;
    } catch (err) { if (!cancelled) failed = err; }

    var onCancel = document.activeElement === cancelBtn || document.activeElement === document.body;
    setRunning(false);
    var hadOld = slides.length > 0, n = found.length, loose = found.filter(function (o) { return o.loose; }).length, msg;
    var why = failed && (failed.at != null ? "The video could not be read at " + LS.fmtTime(failed.at) + "." : failed.message || String(failed));
    if (cancelled || failed) {
      msg = failed ? why : "Stopped.";
      if (hadOld) msg += " The slides from your last search are still below.";
      else if (n) msg += " The " + (n === 1 ? "slide" : count(n, "slide")) + " found before that " + (n === 1 ? "is" : "are") + " below.";
      if (failed) track("tool_outcome", "error");
    } else if (capAt != null) {
      msg = "The limit is " + MAX_SLIDES + " slides, so slides from " + LS.fmtTime(capAt) + " on were left out. Look for bigger changes only, or save these and set Start to " + LS.fmtTime(capAt) + " for the rest.";
      track("tool_outcome", "limit");
    } else {
      msg = "Done in " + span((Date.now() - began) / 1000) + ". " + (det.fallback ? "The picture never stood still, so the last one was kept for you to check." : count(n, "slide") + " found. Check " + (n === 1 ? "it" : "them") + ", then save the PDF.");
      if (det.merged) msg += " " + count(det.merged, "unfinished step") + " of slides that build up " + (det.merged === 1 ? "was" : "were") + " left out.";
      if (outside) msg += " " + count(outside, "picture") + " you added " + (outside === 1 ? "is" : "are") + " outside Start and End, so " + (outside === 1 ? "it was" : "they were") + " left out this time.";
      if (busy && busy.skip) msg += " A part that kept moving, such as a webcam, was left out of the comparison.";
      if (busy && !busy.skip) msg += " A large part of the picture kept moving, so check these with care: this may not be a slide recording.";
      else if (loose) msg += " " + count(loose, "picture") + " came from a part that never stood still, such as a film clip.";
      track("tool_outcome", "ok");
    }
    if (n && !(hadOld && (cancelled || failed))) { slides = found; outputKey = key; partial = capAt != null ? "The limit of " + MAX_SLIDES + " slides was reached, so slides from " + LS.fmtTime(capAt) + " on were left out" + (mine.length ? ", apart from pictures you added." : ".") : cancelled || failed ? "The search stopped at " + LS.fmtTime(reached) + ", so later slides may be missing." : ""; dropPdf(); renderResults(); }
    setStatus(msg);
    if (onCancel) { if (slides.length && !cancelled && !failed) resHead.focus(); else runBtn.focus(); }
  }
  runBtn.addEventListener("click", run);
  cancelBtn.addEventListener("click", function () { cancelled = true; cancelBtn.disabled = true; progText.textContent = "Stopping…"; if (stopSeek) stopSeek(); });

  function insert(list, shot) { var i = 0; while (i < list.length && list[i].t <= shot.t) i++; list.splice(i, 0, shot); return i; }
  addBtn.addEventListener("click", async function () {
    if (running || saving || !source) return;
    var t = Math.min(parseFloat(scrub.value) || 0, duration), bad = boxError();
    if (bad) { setStatus(bad.error); bad.field.closest("details").open = true; bad.field.focus(); return; }
    if (Math.max(slides.length, added.length) >= MAX_SLIDES) { setStatus("The limit is " + MAX_SLIDES + " slides, counting pictures you added outside Start and End."); return; }
    if (slides.some(function (s) { return s.taken === frameTime(t); })) { setStatus("The list already has a slide from " + LS.fmtTime(t) + "."); return; }
    saving = "A picture is being added."; cancelled = false; setBusy(true);
    try {
      var gray = await look(t);
      var shot = await capture(t), entry = added.find(function (o) { return o.t === t; });
      if (!entry) { entry = { t: t, keep: true }; added.push(entry); }
      entry.keep = true; shot.mine = entry; shot.gray = gray;
      if (!slides.length) { outputKey = outputSettings(); partial = ""; }
      var i = insert(slides, shot); dropPdf(); renderResults();
      var left = pdfMask(), twin = slides.findIndex(function (o) { return o !== shot && o.gray && LS.diffFraction(o.gray, gray, left) <= SAME && sameTint(o.tint, shot.tint, left); });
      setStatus("Added the picture at " + LS.fmtTime(t) + " as slide " + (i + 1) + "." + (twin >= 0 ? " It looks the same as slide " + (twin + 1) + ", so you may want to deselect one." : ""));
    } catch (err) { setStatus(err.at != null ? "The video could not be read at " + LS.fmtTime(t) + "." : err.message); }
    saving = ""; setBusy(false); addBtn.focus();
  });

  /* ---------- results ---------- */

  /* A saved PDF is out of date as soon as the slides or the choice change, so its link goes. */
  function dropPdf() { if (pdfUrl) URL.revokeObjectURL(pdfUrl); pdfUrl = null; linkEl.hidden = true; linkEl.removeAttribute("href"); }
  function kept() { return slides.filter(function (s) { return s.keep; }); }
  function updateCount() {
    var n = kept().length;
    countEl.textContent = n === slides.length ? count(n, "slide") + ", all selected." : n + " of " + count(slides.length, "slide") + " selected.";
    if (partial) countEl.textContent += " " + partial;
    saveBtn.textContent = n ? "Save PDF (" + count(n, "page") + ")" : "Save PDF";
    saveBtn.disabled = n === 0; allBtn.disabled = n === slides.length; noneBtn.disabled = n === 0;
    updateStale();
  }
  function mark(i, on) {
    slides[i].keep = on; if (slides[i].mine) slides[i].mine.keep = on;
    var li = thumbs.children[i];
    li.classList.toggle("is-off", !on); li.querySelector("input").checked = on;
  }
  function setKeep(i, on) { mark(i, on); dropPdf(); updateCount(); }
  function renderResults() {
    thumbs.textContent = "";
    slides.forEach(function (s, i) {
      var li = el("li", "ls-card" + (s.keep ? "" : " is-off")), name = "slide " + (i + 1);
      var open = el("button", "ls-card-open"); open.type = "button"; open.setAttribute("aria-label", "View " + name + " larger");
      var img = el("img"); img.src = s.thumb; img.alt = ""; img.width = 480; img.height = Math.round(480 * s.h / s.w); open.appendChild(img);
      open.addEventListener("click", function () { openViewer(i); });
      var label = el("label", "ls-card-line"), cb = el("input"); cb.type = "checkbox"; cb.checked = s.keep;
      cb.addEventListener("change", function () { setKeep(i, cb.checked); });
      label.appendChild(cb); label.appendChild(el("span", null, "Slide " + (i + 1))); label.appendChild(el("span", "ls-card-time", LS.fmtTime(s.t)));
      li.appendChild(open); li.appendChild(label); thumbs.appendChild(li);
    });
    results.hidden = !slides.length;
    updateCount();
  }
  function setAll(on) { slides.forEach(function (s, i) { mark(i, on); }); dropPdf(); updateCount(); (on ? noneBtn : allBtn).focus(); }
  allBtn.addEventListener("click", function () { setAll(true); });
  noneBtn.addEventListener("click", function () { setAll(false); });

  /* The larger view draws the saved JPEG on a canvas: the site's security policy does not allow blob: pictures. */
  async function showSlide(i) {
    viewAt = i; var s = slides[i], gen = ++viewGen, name = "Slide " + (i + 1) + " of " + slides.length + ", from " + LS.fmtTime(s.t), bmp = null;
    var had = document.activeElement;
    viewTitle.textContent = name; viewCanvas.setAttribute("aria-label", name); viewKeep.checked = s.keep;
    viewCanvas.width = s.w; viewCanvas.height = s.h; // also clears the slide shown before
    viewPrev.disabled = i === 0; viewNext.disabled = i === slides.length - 1;
    if (!had || had === document.body || had.disabled) [viewNext, viewPrev, viewClose].find(function (b) { return !b.disabled; }).focus();
    try { bmp = await createImageBitmap(s.blob); } catch (e) { if (gen === viewGen) viewTitle.textContent = name + ". This picture could not be shown."; return; }
    if (gen === viewGen) viewCanvas.getContext("2d").drawImage(bmp, 0, 0);
    bmp.close();
  }
  function openViewer(i) { viewer.showModal(); showSlide(i); }
  function step(d) { var i = viewAt + d; if (i >= 0 && i < slides.length) showSlide(i); }
  viewPrev.addEventListener("click", function () { step(-1); });
  viewNext.addEventListener("click", function () { step(1); });
  viewKeep.addEventListener("change", function () { setKeep(viewAt, viewKeep.checked); });
  viewClose.addEventListener("click", function () { viewer.close(); });
  viewer.addEventListener("keydown", function (e) { if (e.key === "ArrowLeft") { step(-1); e.preventDefault(); } if (e.key === "ArrowRight") { step(1); e.preventDefault(); } });
  viewer.addEventListener("click", function (e) { if (e.target === viewer) viewer.close(); });
  viewer.addEventListener("close", function () { viewGen++; viewCanvas.width = viewCanvas.height = 0; var li = thumbs.children[viewAt]; if (li) li.querySelector("button").focus(); });

  saveBtn.addEventListener("click", async function () {
    var picks = kept(), title = source.file.name.replace(/\.[^.]+$/, "") || "lecture";
    if (!picks.length || saving || running || isStale()) return;
    saving = "The PDF is being written."; setBusy(true); setStatus("Writing the PDF…");
    try {
      var pages = [];
      for (var i = 0; i < picks.length; i++) pages.push({ jpeg: new Uint8Array(await picks[i].blob.arrayBuffer()) });
      var blob = new Blob(LS.buildPdf(pages, { title: title }), { type: "application/pdf" });
      dropPdf(); pdfUrl = URL.createObjectURL(blob);
      linkEl.href = pdfUrl; linkEl.download = title.replace(/[\\/:*?"<>|\u0000-\u001f]+/g, "-") + "-slides.pdf"; linkEl.hidden = false;
      linkEl.click();
      setStatus("PDF ready: " + count(picks.length, "page") + ", " + bytes(blob.size) + ". If the download did not start, choose Download again.");
    } catch (err) {
      setStatus("The PDF could not be written: " + (err.message || err)); track("tool_outcome", "error");
    }
    saving = ""; setBusy(false); saveBtn.focus();
  });

  /* ---------- choosing a file ---------- */

  fileIn.addEventListener("change", function () { var f = fileIn.files && fileIn.files[0]; fileIn.value = ""; if (f) loadFile(f); });
  ["dragenter", "dragover"].forEach(function (n) { drop.addEventListener(n, function (e) { e.preventDefault(); if (!running && !saving) drop.classList.add("is-over"); }); });
  drop.addEventListener("dragleave", function (e) { if (!drop.contains(e.relatedTarget)) drop.classList.remove("is-over"); });
  drop.addEventListener("drop", function (e) {
    e.preventDefault(); drop.classList.remove("is-over");
    var fs = e.dataTransfer && e.dataTransfer.files;
    if (fs && fs.length > 1) setStatus("Drop one video at a time."); else if (fs && fs[0]) loadFile(fs[0]);
  });
  window.addEventListener("pagehide", function (e) { if (!e.persisted) { if (source) URL.revokeObjectURL(source.url); if (pdfUrl) URL.revokeObjectURL(pdfUrl); } });
  renderResults();
})();
