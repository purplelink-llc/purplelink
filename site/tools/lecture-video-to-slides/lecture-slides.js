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
  var fileIn = $("ls-file"), work = $("ls-work"), video = $("ls-video"), stage = $("ls-stage"), draw = $("ls-draw"), regionEl = $("ls-region");
  var statusEl = $("ls-status"), progWrap = $("ls-progress-wrap"), prog = $("ls-progress"), progText = $("ls-progress-text");
  var runBtn = $("ls-run"), cancelBtn = $("ls-cancel"), scrub = $("ls-scrub"), scrubOut = $("ls-scrub-out"), addBtn = $("ls-add");
  var fromIn = $("ls-from"), toIn = $("ls-to"), intIn = $("ls-interval"), sens = $("ls-sens"), builds = $("ls-builds");
  var sizeSel = $("ls-size"), planEl = $("ls-plan"), areaSel = $("ls-area"), drawBtn = $("ls-draw-btn"), clearBtn = $("ls-clear");
  var rIn = { x: $("ls-rx"), y: $("ls-ry"), w: $("ls-rw"), h: $("ls-rh") };
  var results = $("ls-results"), resHead = $("ls-res-h"), thumbs = $("ls-thumbs"), countEl = $("ls-count"), staleEl = $("ls-stale");
  var saveBtn = $("ls-save"), linkEl = $("ls-link"), allBtn = $("ls-all"), noneBtn = $("ls-none");
  var viewer = $("ls-viewer"), viewCanvas = $("ls-view-canvas"), viewTitle = $("ls-view-h"), viewKeep = $("ls-view-keep"), viewPrev = $("ls-view-prev"), viewNext = $("ls-view-next");

  var file = null, objUrl = null, pdfUrl = null, duration = 0, region = null, slides = [], outputKey = "";
  var running = false, saving = false, cancelled = false, counted = false, loadGen = 0, loadTimer = null, seekGen = 0, viewAt = 0, viewGen = 0;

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

  function closeVideo() {
    clearTimeout(loadTimer);
    video.onerror = video.onloadeddata = video.ondurationchange = null;
    video.removeAttribute("src");
    video.load();
    if (objUrl) { URL.revokeObjectURL(objUrl); objUrl = null; }
  }

  function loadFile(f) {
    if (running || saving) { setStatus(running ? "A search is running. Cancel it first, then choose another video." : "The PDF is being written. Choose another video when it is done."); return; }
    if (!counted) { counted = true; track("tool_use", "lecture-video-to-slides"); }
    var gen = ++loadGen;
    closeVideo(); dropPdf(); setDrawing(false);
    file = null; slides = []; region = null; areaSel.value = "keep"; renderRegion(); renderResults(); work.hidden = true;
    drop.classList.remove("has-file"); $("ls-pick").textContent = "Choose a video"; $("ls-file-info").textContent = "";
    setStatus("Opening " + f.name + "…");
    if (!/^video\//.test(f.type) && !/\.(mp4|m4v|mov|webm)$/i.test(f.name)) {
      setStatus("That is not a video file. Choose an MP4, WebM or MOV file."); track("tool_outcome", "error"); return;
    }
    function fail(msg) { if (gen !== loadGen) return; closeVideo(); setStatus(msg); track("tool_outcome", "error"); }
    function finish() {
      if (gen !== loadGen) return;
      clearTimeout(loadTimer); video.onloadeddata = video.ondurationchange = null;
      video.onerror = null;
      ready(f);
    }
    objUrl = URL.createObjectURL(f);
    loadTimer = setTimeout(function () {
      fail("The video took too long to open. Try it again. If it still does not open, convert it to MP4 with H.264 video and choose the new file.");
    }, 20000);
    video.onerror = function () { fail(CANNOT); };
    video.onloadeddata = function () {
      if (gen !== loadGen) return;
      video.onloadeddata = null;
      if (!video.videoWidth || !video.videoHeight) { fail("The file opened, but this browser found no picture in it. " + CANNOT.slice(CANNOT.indexOf("The video"))); return; }
      if (isFinite(video.duration) && video.duration > 0) { finish(); return; }
      /* Recordings made in a browser often do not say how long they are. Jumping far past the end makes the browser find out. */
      video.ondurationchange = function () { if (isFinite(video.duration) && video.duration > 0) finish(); };
      video.currentTime = 1e7;
    };
    video.src = objUrl;
    video.load();
  }

  function ready(f) {
    file = f; duration = video.duration;
    $("ls-file-info").textContent = f.name + " (" + LS.fmtTime(duration) + ", " + video.videoWidth + " by " + video.videoHeight + " pixels, " + bytes(f.size) + ")";
    drop.classList.add("has-file"); $("ls-pick").textContent = "Choose another video";
    scrub.max = String(Math.floor(duration)); fromIn.value = "0:00"; toIn.value = LS.fmtTime(duration);
    showPosition(0);
    work.hidden = false; setStatus("Video ready. Choose Find slides to start.");
    preview(0);
    updatePlan();
  }

  /* ---------- seeking ---------- */

  /* Jump to t and resolve once that frame can be drawn. Rejects when the browser never gets there, so a frame from the
     wrong moment is never taken for the right one. */
  function seekTo(t) {
    var gen = ++seekGen;
    return new Promise(function (resolve, reject) {
      var done = false, to = null, short = null, handle = null;
      var rvfc = typeof video.requestVideoFrameCallback === "function";
      var target = Math.max(0, Math.min(t, Math.max(0, duration - 0.05)));
      function end(ok) {
        if (done) return; done = true;
        clearTimeout(to); clearTimeout(short);
        if (handle != null) video.cancelVideoFrameCallback(handle);
        video.removeEventListener("seeked", onSeeked); video.removeEventListener("error", onError);
        if (ok) resolve(gen === seekGen); else { var e = new Error("seek"); e.at = t; reject(e); }
      }
      function onError() { end(false); }
      function onSeeked() {
        if (video.seeking) return;
        /* seeked means the frame is decoded. The frame callback confirms it was presented, but on a paused video it can be
           slow or never come, so it only gets a short wait. */
        if (rvfc) { handle = video.requestVideoFrameCallback(function () { handle = null; end(true); }); short = setTimeout(function () { end(true); }, 80); } else end(true);
      }
      if (Math.abs(video.currentTime - target) < 0.001 && video.readyState >= 2 && !video.seeking) { short = setTimeout(function () { end(true); }, 30); return; }
      video.addEventListener("seeked", onSeeked); video.addEventListener("error", onError);
      to = setTimeout(function () { end(false); }, SEEK_TIMEOUT);
      video.currentTime = target;
    });
  }
  /* One retry: a single slow seek is common on a busy computer. */
  function seekSure(t) { return seekTo(t).catch(function () { return seekTo(t); }); }
  function preview(t) { return seekTo(t).catch(function () { setStatus("The video could not be read at " + LS.fmtTime(t) + "."); return false; }); }
  function showPosition(t) {
    var text = LS.fmtTime(t);
    scrub.value = String(Math.floor(t)); scrubOut.textContent = text; scrub.setAttribute("aria-valuetext", text + " of " + LS.fmtTime(duration));
  }
  scrub.addEventListener("input", function () {
    if (running) return;
    var t = parseFloat(scrub.value); showPosition(t); preview(t);
  });

  /* ---------- the box ---------- */

  function placeRegion() {
    regionEl.hidden = !region; clearBtn.disabled = areaSel.disabled = !region || running;
    if (!region) return;
    regionEl.style.left = region.x * 100 + "%"; regionEl.style.top = region.y * 100 + "%";
    regionEl.style.width = region.w * 100 + "%"; regionEl.style.height = region.h * 100 + "%";
  }
  function fillFields() {
    var v = region || { x: 0, y: 0, w: 0, h: 0 };
    Object.keys(rIn).forEach(function (k) { rIn[k].value = Math.round(v[k] * 100); });
  }
  function renderRegion() { placeRegion(); fillFields(); updateStale(); }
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
    rIn[k].addEventListener("change", function () { if (region) fillFields(); });
  });
  clearBtn.addEventListener("click", function () { region = null; areaSel.value = "keep"; renderRegion(); drawBtn.focus(); });

  /* Drawing is a mode, so that a finger on the picture scrolls the page the rest of the time. */
  var dragStart = null, dragId = null;
  function setDrawing(on) {
    stage.classList.toggle("is-drawing", on); drawBtn.setAttribute("aria-pressed", String(on));
    drawBtn.textContent = on ? "Drag on the picture" : "Draw a box";
    if (!on) dragStart = dragId = null;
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
    if (running || dragId != null || !e.isPrimary || e.button !== 0) return;
    dragId = e.pointerId; dragStart = frac(e); draw.setPointerCapture(e.pointerId);
  });
  draw.addEventListener("pointermove", function (e) {
    if (e.pointerId !== dragId) return;
    var p = frac(e);
    setRegion({ x: Math.min(dragStart.x, p.x), y: Math.min(dragStart.y, p.y), w: Math.abs(p.x - dragStart.x), h: Math.abs(p.y - dragStart.y) });
    renderRegion();
  });
  draw.addEventListener("pointerup", function (e) { if (e.pointerId === dragId) setDrawing(!region); });
  draw.addEventListener("pointercancel", function (e) { if (e.pointerId === dragId) setDrawing(true); });

  /* ---------- settings ---------- */

  function readSettings() {
    var from = LS.parseTime(fromIn.value), to = LS.parseTime(toIn.value), interval = intIn.value.trim() === "" ? NaN : Number(intIn.value);
    if (isNaN(from)) return { error: "Start is not a time. Use minutes and seconds, such as 1:30.", field: fromIn };
    if (isNaN(to)) return { error: "End is not a time. Use minutes and seconds, such as 45:00.", field: toIn };
    if (from >= duration) return { error: "Start is after the end of the video, which is " + LS.fmtTime(duration) + " long.", field: fromIn };
    if (to >= Math.floor(duration)) to = duration;
    if (from >= to) return { error: "Start must be earlier than End.", field: fromIn };
    if (!(interval >= 0.5 && interval <= 60)) return { error: "Seconds between looks must be from 0.5 to 60.", field: intIn };
    if (region && region.w * region.h > 0.9) return { error: "The box covers almost the whole picture. Make it smaller.", field: rIn.w };
    return { from: from, to: to, interval: interval, threshold: parseFloat(sens.value), builds: builds.value };
  }
  function updatePlan() {
    if (!file) return;
    var s = readSettings();
    [fromIn, toIn, intIn].forEach(function (n) { if (s.field === n) n.setAttribute("aria-invalid", "true"); else n.removeAttribute("aria-invalid"); });
    planEl.classList.toggle("is-error", !!s.error);
    if (s.error) { planEl.textContent = s.error; return; }
    var p = LS.planSamples(s.from, s.to, s.interval, MAX_SAMPLES);
    planEl.textContent = p.capped
      ? "This needs " + count(p.needed, "look") + " and the limit is " + MAX_SAMPLES.toLocaleString("en-US") + ", so they will be " + (Math.ceil(p.interval * 10) / 10) + " seconds apart. Set Start and End to do it in parts."
      : count(p.times.length, "look") + " at the video, one every " + (s.interval === 1 ? "second" : s.interval + " seconds") + ".";
  }
  [fromIn, toIn, intIn].concat(Object.keys(rIn).map(function (k) { return rIn[k]; })).forEach(function (n) { n.addEventListener("input", updatePlan); });

  /* ---------- the search ---------- */

  function outputSettings() { return JSON.stringify([sizeSel.value, region ? areaSel.value : "keep", region && areaSel.value !== "keep" ? region : null]); }
  function updateStale() { staleEl.hidden = !slides.length || outputSettings() === outputKey; }
  [sizeSel, areaSel].forEach(function (n) { n.addEventListener("change", updateStale); });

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

  function capture(t) {
    var vw = video.videoWidth, vh = video.videoHeight, area = region ? areaSel.value : "keep";
    var rect = area === "crop" ? LS.largestClearRect(vw, vh, region) : { x: 0, y: 0, w: vw, h: vh };
    var small = sizeSel.value === "small", scale = small ? Math.min(1, 1280 / rect.w) : 1;
    var cw = Math.max(1, Math.round(rect.w * scale)), ch = Math.max(1, Math.round(rect.h * scale));
    var c = document.createElement("canvas"); c.width = cw; c.height = ch;
    var g = c.getContext("2d"); g.imageSmoothingQuality = "high";
    g.drawImage(video, rect.x, rect.y, rect.w, rect.h, 0, 0, cw, ch);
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
        if (blob && blob.type === "image/jpeg") resolve({ t: t, blob: blob, thumb: thumb, w: cw, h: ch, keep: true });
        else reject(new Error("The picture at " + LS.fmtTime(t) + " could not be saved, probably because memory ran out. Choose the smaller slide size and try again."));
      }, "image/jpeg", small ? 0.8 : 0.9);
    });
  }

  function setBusy(on) {
    Array.prototype.forEach.call(document.querySelectorAll("#ls-work input, #ls-work select, #ls-work button, #ls-results button, #ls-results input, #ls-file"), function (n) { if (n !== cancelBtn) n.disabled = on; });
    drop.classList.toggle("is-busy", on);
    if (!on) { placeRegion(); updateCount(); }
  }
  function setRunning(on) {
    running = on; setBusy(on);
    runBtn.hidden = on; cancelBtn.hidden = !on; cancelBtn.disabled = false; progWrap.hidden = !on;
    if (on) setDrawing(false);
  }

  async function run() {
    var s = readSettings();
    if (s.error) { setStatus(s.error); var box = s.field.closest("details"); if (box) box.open = true; s.field.focus(); return; }
    var plan = LS.planSamples(s.from, s.to, s.interval, MAX_SAMPLES), times = plan.times;
    if (plan.capped) track("tool_outcome", "limit");
    var vw = video.videoWidth, vh = video.videoHeight, gh = Math.max(8, Math.round(GRAY_W * vh / vw)), back = parseFloat(scrub.value) || 0;
    var gc = document.createElement("canvas"); gc.width = GRAY_W; gc.height = gh;
    var gx = gc.getContext("2d", { willReadFrequently: true }); gx.imageSmoothingQuality = "high";
    async function look(t) {
      await seekSure(t);
      gx.drawImage(video, 0, 0, GRAY_W, gh);
      return LS.toGray(gx.getImageData(0, 0, GRAY_W, gh).data, GRAY_W, gh);
    }
    var skip = LS.makeSkip(GRAY_W, gh, region);
    if (region && areaSel.value === "crop") skip = LS.joinSkip(skip, LS.skipOutside(GRAY_W, gh, LS.largestClearRect(vw, vh, region), vw, vh));

    var found = [], key = outputSettings(), capAt = null, failed = null, busy = null, det = null, started = Date.now(), lastSay = 0;
    cancelled = false; setRunning(true); prog.value = 0; progText.textContent = "Checking for a webcam or other moving parts…";
    setStatus("Looking for slides. You can cancel at any time."); cancelBtn.focus();
    try {
      if (s.to - s.from > 20) {
        var pairs = [];
        for (var k = 0; k < PROBES && !cancelled; k++) {
          var at = s.from + (s.to - s.from - 1) * (k + 0.5) / PROBES, one = await look(at), two = await look(at + 0.8);
          pairs.push([one, two].map(function (g) { if (skip) for (var i = 0; i < g.length; i++) if (skip[i]) g[i] = 0; return g; }));
        }
        busy = LS.busyMask(pairs, GRAY_W, gh);
        if (busy && busy.skip) skip = LS.joinSkip(skip, busy.skip);
      }
      det = new LS.Detector({ threshold: s.threshold, builds: s.builds, skip: skip });
      var take = async function (hit) {
        if (!hit || cancelled) return true;
        if (!hit.replace && found.length >= MAX_SLIDES) { capAt = hit.at; return false; }
        var shot = await capture(hit.at);
        if (hit.replace) found[found.length - 1] = shot; else found.push(shot);
        return true;
      };
      started = Date.now();
      for (var i = 0; i < times.length && !cancelled; i++) {
        var t = times[i];
        if (!(await take(det.push(t, await look(t))))) break;
        if (det.wantsCloser() && !cancelled && t + 0.5 < (i + 1 < times.length ? times[i + 1] : s.to)) {
          if (!(await take(det.push(t + 0.5, await look(t + 0.5))))) break;
        }
        var now = Date.now();
        if (!cancelled && (now - lastSay > 700 || i === times.length - 1)) {
          lastSay = now; prog.value = (i + 1) / times.length * 100;
          var left = (now - started) / (i + 1) * (times.length - i - 1) / 1000;
          progText.textContent = LS.fmtTime(t) + " of " + LS.fmtTime(s.to) + ". " + count(found.length, "slide") + " so far." + (i > 9 && left > 5 ? " Time left: " + span(left) + "." : "");
        }
        if (i % 20 === 19) await wait(0);
      }
      if (!cancelled && capAt == null) await take(det.finish());
    } catch (err) { failed = err; }

    var onCancel = document.activeElement === cancelBtn || document.activeElement === document.body;
    setRunning(false);
    preview(back);
    var hadOld = slides.length > 0, n = found.length, msg;
    var why = failed && (failed.at != null ? "The video could not be read at " + LS.fmtTime(failed.at) + "." : failed.message || String(failed));
    if (cancelled || failed) {
      msg = failed ? why : "Stopped.";
      if (hadOld) msg += " The slides from your last search are still below.";
      else if (n) msg += " The " + (n === 1 ? "slide" : count(n, "slide")) + " found before that " + (n === 1 ? "is" : "are") + " below.";
      if (failed) track("tool_outcome", "error");
    } else if (capAt != null) {
      msg = "Stopped at " + LS.fmtTime(capAt) + ", at the limit of " + MAX_SLIDES + " slides. Look for bigger changes only, or save these and set Start to " + LS.fmtTime(capAt) + " for the rest.";
      track("tool_outcome", "limit");
    } else {
      msg = "Done in " + span((Date.now() - started) / 1000) + ". " + count(n, "slide") + " found. Check them, then save the PDF.";
      if (busy && busy.skip) msg += " Part of the picture that kept moving, such as a webcam, was ignored.";
      if (busy && !busy.skip) msg += " Most of the picture kept moving, so check these with care: this may not be a slide recording.";
      else if (det.unsettled) msg += " " + count(det.unsettled, "picture") + " came from a part that never stood still, such as a film clip.";
      track("tool_outcome", "ok");
    }
    if (n && !(hadOld && (cancelled || failed))) { slides = found; outputKey = key; dropPdf(); renderResults(); }
    setStatus(msg);
    if (onCancel) { if (slides.length && !cancelled && !failed) resHead.focus(); else runBtn.focus(); }
  }
  runBtn.addEventListener("click", run);
  cancelBtn.addEventListener("click", function () { cancelled = true; cancelBtn.disabled = true; progText.textContent = "Stopping…"; });

  addBtn.addEventListener("click", async function () {
    if (running || saving || !file) return;
    var t = parseFloat(scrub.value) || 0;
    if (slides.length >= MAX_SLIDES) { setStatus("There are already " + MAX_SLIDES + " slides, which is the limit."); return; }
    if (slides.some(function (s) { return s.t === t; })) { setStatus("The list already has a slide from " + LS.fmtTime(t) + "."); return; }
    setBusy(true); saving = true;
    try {
      await seekSure(t);
      var shot = await capture(t), i = 0;
      while (i < slides.length && slides[i].t < t) i++;
      if (!slides.length) outputKey = outputSettings();
      slides.splice(i, 0, shot); dropPdf(); renderResults();
      setStatus("Added the picture at " + LS.fmtTime(t) + " as slide " + (i + 1) + ".");
    } catch (err) { setStatus(err.at != null ? "The video could not be read at " + LS.fmtTime(t) + "." : err.message); }
    saving = false; setBusy(false); addBtn.focus();
  });

  /* ---------- results ---------- */

  /* A saved PDF is out of date as soon as the slides or the choice change, so its link goes. */
  function dropPdf() { if (pdfUrl) URL.revokeObjectURL(pdfUrl); pdfUrl = null; linkEl.hidden = true; linkEl.removeAttribute("href"); }
  function kept() { return slides.filter(function (s) { return s.keep; }); }
  function updateCount() {
    var n = kept().length;
    countEl.textContent = n === slides.length ? count(n, "slide") + ", all selected." : n + " of " + count(slides.length, "slide") + " selected.";
    saveBtn.textContent = n ? "Save PDF (" + count(n, "page") + ")" : "Save PDF";
    saveBtn.disabled = n === 0; allBtn.disabled = n === slides.length; noneBtn.disabled = n === 0;
    updateStale();
  }
  function setKeep(i, on) {
    slides[i].keep = on; var li = thumbs.children[i];
    li.classList.toggle("is-off", !on); li.querySelector("input").checked = on;
    dropPdf(); updateCount();
  }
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
  function setAll(on) { slides.forEach(function (s, i) { if (s.keep !== on) setKeep(i, on); }); (on ? noneBtn : allBtn).focus(); }
  allBtn.addEventListener("click", function () { setAll(true); });
  noneBtn.addEventListener("click", function () { setAll(false); });

  /* The larger view draws the saved JPEG on a canvas: the site's security policy does not allow blob: pictures. */
  async function showSlide(i) {
    viewAt = i; var s = slides[i], gen = ++viewGen, name = "Slide " + (i + 1) + " of " + slides.length + ", at " + LS.fmtTime(s.t);
    viewTitle.textContent = name; viewCanvas.setAttribute("aria-label", name); viewKeep.checked = s.keep;
    viewPrev.disabled = i === 0; viewNext.disabled = i === slides.length - 1;
    if (document.activeElement === document.body || document.activeElement.disabled) (viewNext.disabled ? viewPrev : viewNext).focus();
    try {
      var bmp = await createImageBitmap(s.blob);
      if (gen === viewGen) { viewCanvas.width = bmp.width; viewCanvas.height = bmp.height; viewCanvas.getContext("2d").drawImage(bmp, 0, 0); }
      bmp.close();
    } catch (e) { if (gen === viewGen) viewTitle.textContent = name + ". The picture could not be shown."; }
  }
  function openViewer(i) { viewer.showModal(); showSlide(i); }
  function step(d) { var i = viewAt + d; if (i >= 0 && i < slides.length) showSlide(i); }
  viewPrev.addEventListener("click", function () { step(-1); });
  viewNext.addEventListener("click", function () { step(1); });
  viewKeep.addEventListener("change", function () { setKeep(viewAt, viewKeep.checked); });
  $("ls-view-close").addEventListener("click", function () { viewer.close(); });
  viewer.addEventListener("keydown", function (e) { if (e.key === "ArrowLeft") { step(-1); e.preventDefault(); } if (e.key === "ArrowRight") { step(1); e.preventDefault(); } });
  viewer.addEventListener("click", function (e) { if (e.target === viewer) viewer.close(); });
  viewer.addEventListener("close", function () { viewGen++; viewCanvas.width = viewCanvas.height = 0; var li = thumbs.children[viewAt]; if (li) li.querySelector("button").focus(); });

  saveBtn.addEventListener("click", async function () {
    var picks = kept(), title = file ? file.name.replace(/\.[^.]+$/, "") : "Lecture";
    if (!picks.length || saving || running) return;
    saving = true; setBusy(true); setStatus("Writing the PDF…");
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
    saving = false; setBusy(false); saveBtn.focus();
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
  window.addEventListener("pagehide", function (e) { if (!e.persisted) { if (objUrl) URL.revokeObjectURL(objUrl); if (pdfUrl) URL.revokeObjectURL(pdfUrl); } });
  renderResults();
})();
