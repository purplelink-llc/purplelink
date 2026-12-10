/* Lecture Video to Slides page. External file so the strict CSP permits it. The video is played from a blob: URL made
   from the chosen file, so it is never read whole into memory and never sent anywhere. Frames are drawn to a canvas,
   the slide changes are found by LectureSlides (lecture-slides-core.js), and kept frames are stored as JPEG blobs. */
(function () {
  "use strict";
  var LS = window.LectureSlides;
  var $ = function (id) { return document.getElementById(id); };
  var drop = $("ls-drop");
  if (!LS || !drop) return;

  var MAX_SAMPLES = 3000, MAX_SLIDES = 400, GRAY_W = 160, SEEK_TIMEOUT = 8000;
  var fileIn = $("ls-file"), work = $("ls-work"), video = $("ls-video"), draw = $("ls-draw"), regionEl = $("ls-region");
  var statusEl = $("ls-status"), progWrap = $("ls-progress-wrap"), prog = $("ls-progress");
  var runBtn = $("ls-run"), cancelBtn = $("ls-cancel"), scrub = $("ls-scrub"), scrubOut = $("ls-scrub-out");
  var fromIn = $("ls-from"), toIn = $("ls-to"), intIn = $("ls-interval"), gapIn = $("ls-gap"), sens = $("ls-sens"), sensOut = $("ls-sens-out");
  var sizeSel = $("ls-size"), planEl = $("ls-plan"), cropBox = $("ls-crop");
  var rIn = { x: $("ls-rx"), y: $("ls-ry"), w: $("ls-rw"), h: $("ls-rh") };
  var results = $("ls-results"), thumbs = $("ls-thumbs"), countEl = $("ls-count"), saveBtn = $("ls-save"), linkEl = $("ls-link");

  var file = null, objUrl = null, duration = 0, region = null, slides = [], running = false, cancelled = false, counted = false;
  var pdfUrl = null;

  function track(type, meta) { if (window.plTrack) window.plTrack(type, meta); }
  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; }
  function setStatus(msg) { statusEl.textContent = msg; }
  function bytes(n) { return n >= 1048576 ? (n / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(n / 1024)) + " KB"; }
  function wait(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }

  /* ---------- loading the video ---------- */

  var CANNOT = "This browser cannot play that file. The video is probably in a format browsers do not support, such as HEVC (H.265), MKV or AVI. " +
    "Convert it to MP4 with H.264 video, for example with HandBrake or ffmpeg, and add the new file.";

  function closeVideo() {
    video.removeAttribute("src");
    video.load();
    if (objUrl) { URL.revokeObjectURL(objUrl); objUrl = null; }
  }

  function loadFile(f) {
    if (running) return;
    if (!counted) { counted = true; track("tool_use", "lecture-video-to-slides"); }
    closeVideo();
    file = null; slides = []; region = null; renderRegion(); renderResults(); results.hidden = true; work.hidden = true;
    setStatus("Opening " + f.name + "…");
    progWrap.hidden = true;
    var isVideo = /^video\//.test(f.type) || /\.(mp4|m4v|mov|webm)$/i.test(f.name);
    if (!isVideo) { setStatus("That is not a video file. Choose an MP4, WebM or MOV file."); track("tool_outcome", "error"); return; }
    objUrl = URL.createObjectURL(f);
    var settled = false;
    function fail(msg) { if (settled) return; settled = true; closeVideo(); setStatus(msg); track("tool_outcome", "error"); }
    var timer = setTimeout(function () { fail(CANNOT); }, 20000);
    video.onerror = function () { clearTimeout(timer); fail(CANNOT); };
    video.onloadeddata = function () {
      if (settled) return;
      clearTimeout(timer);
      if (!video.videoWidth || !video.videoHeight) { fail("This browser opened the file but found no picture in it, usually because the video is in a format it cannot decode (such as HEVC). " + CANNOT); return; }
      if (!isFinite(video.duration) || video.duration <= 0) { fail("This browser cannot tell how long that video is, so it cannot be searched. Convert it to MP4 with H.264 video and add the new file."); return; }
      settled = true;
      ready(f);
    };
    video.src = objUrl;
    video.load();
  }

  function ready(f) {
    file = f; duration = video.duration;
    $("ls-file-info").textContent = f.name + ", " + bytes(f.size) + ", " + LS.fmtTime(duration) + ", " + video.videoWidth + " by " + video.videoHeight + " pixels.";
    scrub.max = String(Math.floor(duration)); scrub.value = "0"; scrubOut.textContent = "0:00";
    fromIn.value = "0:00"; toIn.value = LS.fmtTime(Math.floor(duration));
    work.hidden = false; setStatus("");
    video.currentTime = 0;
    updatePlan();
  }

  /* ---------- seeking ---------- */

  /* Jump to t and resolve once that frame can be drawn. A seek can finish with no frame callback (the same frame, a
     hidden tab), so each wait is raced against a timer. */
  function seekTo(t) {
    return new Promise(function (resolve) {
      var done = false, to = null, rvfc = typeof video.requestVideoFrameCallback === "function";
      var target = Math.max(0, Math.min(t, Math.max(0, duration - 0.05)));
      function fin() {
        if (done) return; done = true; clearTimeout(to);
        video.removeEventListener("seeked", onSeeked);
        resolve();
      }
      function onSeeked() {
        /* seeked means the frame is decoded. The frame callback confirms it was presented, but it can be slow or never come
           on a paused video, so it only gets a short wait. */
        if (rvfc) { video.requestVideoFrameCallback(function () { fin(); }); setTimeout(fin, 80); } else fin();
      }
      if (Math.abs(video.currentTime - target) < 0.001 && video.readyState >= 2) { requestAnimationFrame(fin); to = setTimeout(fin, 500); return; }
      video.addEventListener("seeked", onSeeked);
      to = setTimeout(fin, SEEK_TIMEOUT);
      video.currentTime = target;
    });
  }

  /* ---------- the ignored region ---------- */

  function renderRegion() {
    var r = LS.normRect(region);
    regionEl.hidden = !r;
    if (r) {
      regionEl.style.left = r.x * 100 + "%"; regionEl.style.top = r.y * 100 + "%";
      regionEl.style.width = r.w * 100 + "%"; regionEl.style.height = r.h * 100 + "%";
    }
    var v = r || { x: 0, y: 0, w: 0, h: 0 };
    rIn.x.value = Math.round(v.x * 100); rIn.y.value = Math.round(v.y * 100); rIn.w.value = Math.round(v.w * 100); rIn.h.value = Math.round(v.h * 100);
  }
  function regionFromInputs() {
    var p = function (k) { var n = parseFloat(rIn[k].value); return isNaN(n) ? 0 : n / 100; };
    region = LS.normRect({ x: p("x"), y: p("y"), w: p("w"), h: p("h") });
    var r = region;
    regionEl.hidden = !r;
    if (r) {
      regionEl.style.left = r.x * 100 + "%"; regionEl.style.top = r.y * 100 + "%";
      regionEl.style.width = r.w * 100 + "%"; regionEl.style.height = r.h * 100 + "%";
    }
  }
  Object.keys(rIn).forEach(function (k) { rIn[k].addEventListener("input", regionFromInputs); });
  var CORNERS = { br: { x: 0.75, y: 0.75 }, bl: { x: 0, y: 0.75 }, tr: { x: 0.75, y: 0 }, tl: { x: 0, y: 0 } };
  Array.prototype.forEach.call(document.querySelectorAll("[data-corner]"), function (b) {
    b.addEventListener("click", function () { var c = CORNERS[b.getAttribute("data-corner")]; region = { x: c.x, y: c.y, w: 0.25, h: 0.25 }; renderRegion(); });
  });
  $("ls-clear").addEventListener("click", function () { region = null; renderRegion(); });

  var dragStart = null;
  function frac(e) {
    var b = draw.getBoundingClientRect();
    return { x: Math.max(0, Math.min(1, (e.clientX - b.left) / b.width)), y: Math.max(0, Math.min(1, (e.clientY - b.top) / b.height)) };
  }
  draw.addEventListener("pointerdown", function (e) {
    if (running) return;
    dragStart = frac(e); draw.setPointerCapture(e.pointerId);
  });
  draw.addEventListener("pointermove", function (e) {
    if (!dragStart) return;
    var p = frac(e);
    region = LS.normRect({ x: Math.min(dragStart.x, p.x), y: Math.min(dragStart.y, p.y), w: Math.abs(p.x - dragStart.x), h: Math.abs(p.y - dragStart.y) });
    renderRegion();
  });
  function endDrag() { dragStart = null; }
  draw.addEventListener("pointerup", endDrag);
  draw.addEventListener("pointercancel", endDrag);

  /* ---------- settings ---------- */

  function readSettings() {
    var from = LS.parseTime(fromIn.value), to = LS.parseTime(toIn.value), interval = parseFloat(intIn.value), gap = parseFloat(gapIn.value);
    if (isNaN(from)) return { error: "From is not a time. Use minutes and seconds, such as 1:30." };
    if (isNaN(to)) return { error: "To is not a time. Use minutes and seconds, such as 45:00." };
    to = Math.min(to, duration);
    if (from >= to) return { error: "From must be earlier than To." };
    if (isNaN(interval) || interval < 0.5) return { error: "Check every must be at least 0.5 seconds." };
    if (isNaN(gap) || gap < 0) gap = 0;
    return { from: from, to: to, interval: interval, gap: gap, threshold: parseFloat(sens.value) / 100 };
  }
  function updatePlan() {
    sensOut.textContent = parseFloat(sens.value) + "%";
    var s = readSettings();
    if (s.error) { planEl.textContent = s.error; return; }
    var p = LS.planSamples(s.from, s.to, s.interval, MAX_SAMPLES);
    var msg = "About " + p.times.length + " frames, from " + LS.fmtTime(s.from) + " to " + LS.fmtTime(s.to) + ".";
    if (p.capped) msg += " That is more than the " + MAX_SAMPLES + " frame limit, so frames will be " + (Math.round(p.interval * 10) / 10) + " seconds apart. Narrow From and To to keep the interval you set.";
    else if (p.times.length > 1200) msg += " That is a long run and can take several minutes.";
    planEl.textContent = msg;
  }
  [fromIn, toIn, intIn, gapIn, sens].forEach(function (n) { n.addEventListener("input", updatePlan); });

  scrub.addEventListener("input", function () {
    if (running) return;
    var t = parseFloat(scrub.value);
    scrubOut.textContent = LS.fmtTime(t);
    seekTo(t);
  });

  /* ---------- the run ---------- */

  function capture() {
    var vw = video.videoWidth, vh = video.videoHeight;
    var rect = cropBox.checked ? LS.largestClearRect(vw, vh, region) : { x: 0, y: 0, w: vw, h: vh };
    var small = sizeSel.value === "small", scale = small ? Math.min(1, 1280 / rect.w) : 1;
    var cw = Math.max(1, Math.round(rect.w * scale)), ch = Math.max(1, Math.round(rect.h * scale));
    var c = document.createElement("canvas"); c.width = cw; c.height = ch;
    c.getContext("2d").drawImage(video, rect.x, rect.y, rect.w, rect.h, 0, 0, cw, ch);
    var tw = 320, th = Math.max(1, Math.round(tw * ch / cw));
    var tc = document.createElement("canvas"); tc.width = tw; tc.height = th;
    tc.getContext("2d").drawImage(c, 0, 0, tw, th);
    var thumb = tc.toDataURL("image/jpeg", 0.7);
    return new Promise(function (resolve) {
      c.toBlob(function (blob) { c.width = 0; c.height = 0; resolve({ blob: blob, thumb: thumb, w: cw, h: ch }); }, "image/jpeg", small ? 0.8 : 0.88);
    });
  }

  function setRunning(on) {
    running = on;
    runBtn.hidden = on; cancelBtn.hidden = !on; progWrap.hidden = !on;
    scrub.disabled = on; fileIn.disabled = on;
    Array.prototype.forEach.call(work.querySelectorAll("input, select, button"), function (n) { if (n !== cancelBtn && n !== scrub) n.disabled = on; });
    draw.classList.toggle("is-busy", on);
  }

  async function run() {
    var s = readSettings();
    if (s.error) { setStatus(s.error); return; }
    slides = []; renderResults(); results.hidden = true;
    var plan = LS.planSamples(s.from, s.to, s.interval, MAX_SAMPLES);
    if (plan.capped) track("tool_outcome", "limit");
    var gh = Math.max(8, Math.round(GRAY_W * video.videoHeight / video.videoWidth));
    var gc = document.createElement("canvas"); gc.width = GRAY_W; gc.height = gh;
    var gx = gc.getContext("2d", { willReadFrequently: true });
    var det = new LS.Detector({ threshold: s.threshold, minGap: s.gap, skip: LS.makeSkip(GRAY_W, gh, region) });
    cancelled = false; setRunning(true); prog.value = 0; cancelBtn.focus();
    var started = Date.now(), lastSay = 0, capHit = false, failed = null;
    try {
      for (var i = 0; i < plan.times.length && !cancelled; i++) {
        var t = plan.times[i];
        await seekTo(t);
        gx.drawImage(video, 0, 0, GRAY_W, gh);
        var gray = LS.toGray(gx.getImageData(0, 0, GRAY_W, gh).data, GRAY_W, gh);
        if (det.push(t, gray)) {
          if (slides.length >= MAX_SLIDES) { capHit = true; break; }
          var c = await capture(); slides.push({ t: t, blob: c.blob, thumb: c.thumb, keep: true });
        }
        prog.value = Math.round(((i + 1) / plan.times.length) * 100);
        var now = Date.now();
        if (now - lastSay > 3000 || i === plan.times.length - 1) {
          lastSay = now;
          setStatus("Looked at " + (i + 1) + " of " + plan.times.length + " frames. " + slides.length + " slides so far.");
        }
        if (i % 20 === 19) await wait(0);
      }
      if (!cancelled && !capHit && det.finish()) {
        if (slides.length < MAX_SLIDES) { var c2 = await capture(); slides.push({ t: plan.times[plan.times.length - 1], blob: c2.blob, thumb: c2.thumb, keep: true }); }
      }
    } catch (err) { failed = err; }
    setRunning(false); runBtn.focus();
    seekTo(parseFloat(scrub.value) || 0);
    var secs = Math.round((Date.now() - started) / 1000);
    if (failed) { setStatus("Something went wrong while reading frames: " + (failed.message || failed) + ". The slides found so far are below."); track("tool_outcome", "error"); }
    else if (cancelled) setStatus("Stopped. " + slides.length + " slides were found before that.");
    else if (capHit) { setStatus("Stopped at the limit of " + MAX_SLIDES + " slides. Lower the sensitivity range or set From and To to cover the rest in a second run."); track("tool_outcome", "limit"); }
    else if (!slides.length) setStatus("No slides found.");
    else {
      var msg = "Done in " + secs + " seconds. " + slides.length + " slides found. Untick any you do not want, then save the PDF.";
      if (det.unsettled) msg += " Something in the picture kept moving, so some slides may be missing or taken at the wrong moment. Draw a box over a webcam or speaker and run it again.";
      setStatus(msg); track("tool_outcome", "ok");
    }
    renderResults();
    results.hidden = !slides.length;
    if (slides.length && results.scrollIntoView) results.scrollIntoView({ block: "nearest" });
  }
  runBtn.addEventListener("click", run);
  cancelBtn.addEventListener("click", function () { cancelled = true; setStatus("Stopping…"); });

  /* ---------- results ---------- */

  function kept() { return slides.filter(function (s) { return s.keep; }); }
  function updateCount() {
    var n = kept().length;
    countEl.textContent = n + " of " + slides.length + " slides kept.";
    saveBtn.textContent = "Save PDF (" + n + " " + (n === 1 ? "slide" : "slides") + ")";
    saveBtn.disabled = n === 0;
  }
  function renderResults() {
    thumbs.textContent = "";
    slides.forEach(function (s, i) {
      var li = el("li", "ls-card" + (s.keep ? "" : " is-off"));
      var label = el("label");
      var img = el("img"); img.src = s.thumb; img.alt = "Slide " + (i + 1) + " at " + LS.fmtTime(s.t); img.loading = "lazy";
      var line = el("span", "ls-card-line");
      var cb = el("input"); cb.type = "checkbox"; cb.checked = s.keep;
      cb.addEventListener("change", function () { s.keep = cb.checked; li.classList.toggle("is-off", !s.keep); updateCount(); });
      line.appendChild(cb); line.appendChild(el("span", null, "Keep slide " + (i + 1) + " (" + LS.fmtTime(s.t) + ")"));
      label.appendChild(img); label.appendChild(line); li.appendChild(label); thumbs.appendChild(li);
    });
    updateCount();
  }
  function setAll(v) { slides.forEach(function (s) { s.keep = v; }); renderResults(); }
  $("ls-all").addEventListener("click", function () { setAll(true); });
  $("ls-none").addEventListener("click", function () { setAll(false); });

  saveBtn.addEventListener("click", async function () {
    var picks = kept();
    if (!picks.length) { setStatus("Keep at least one slide first."); return; }
    saveBtn.disabled = true; setStatus("Writing the PDF…");
    try {
      var pages = [];
      for (var i = 0; i < picks.length; i++) pages.push({ jpeg: new Uint8Array(await picks[i].blob.arrayBuffer()) });
      var title = file ? file.name.replace(/\.[^.]+$/, "") : "Slides";
      var blob = new Blob(LS.buildPdf(pages, { title: title }), { type: "application/pdf" });
      if (pdfUrl) URL.revokeObjectURL(pdfUrl);
      pdfUrl = URL.createObjectURL(blob);
      var name = title.replace(/[\\/:*?"<>|]+/g, "-") + "-slides.pdf";
      var a = document.createElement("a"); a.href = pdfUrl; a.download = name; document.body.appendChild(a); a.click(); a.remove();
      linkEl.href = pdfUrl; linkEl.download = name; linkEl.hidden = false;
      setStatus("Saved " + name + ": " + picks.length + " pages, " + bytes(blob.size) + ".");
    } catch (err) {
      setStatus("The PDF could not be written: " + (err.message || err));
    }
    updateCount();
  });

  /* ---------- adding a file ---------- */

  fileIn.addEventListener("change", function () { if (fileIn.files && fileIn.files[0]) loadFile(fileIn.files[0]); });
  ["dragenter", "dragover"].forEach(function (n) { drop.addEventListener(n, function (e) { e.preventDefault(); drop.classList.add("is-over"); }); });
  ["dragleave", "drop"].forEach(function (n) { drop.addEventListener(n, function (e) { e.preventDefault(); drop.classList.remove("is-over"); }); });
  drop.addEventListener("drop", function (e) { var f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0]; if (f) loadFile(f); });
  window.addEventListener("pagehide", function () { if (objUrl) URL.revokeObjectURL(objUrl); if (pdfUrl) URL.revokeObjectURL(pdfUrl); });
  renderResults();
})();
