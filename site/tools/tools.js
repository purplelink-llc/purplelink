// Shared client logic for purplelink LaTeX tool pages.
// The Modal endpoint base is defined ONCE here.
const API_BASE = "https://ben-ampel--purplelink-latextools-web.modal.run";
const MAX_TEX_BYTES = 5 * 1024 * 1024;   // 5 MB for a single .tex file
const MAX_ZIP_BYTES = 10 * 1024 * 1024;  // 10 MB for a project .zip
const MAX_BIB_BYTES = 2 * 1024 * 1024;   // 2 MB for a .bib file
const MAX_DOCX_BYTES = 5 * 1024 * 1024;  // 5 MB for a .docx file
const MAX_DOC2MD_BYTES = 20 * 1024 * 1024; // 20 MB for file-to-markdown uploads

function escapeHtml(s) {
  const d = document.createElement("div");
  d.textContent = s;
  return d.innerHTML;
}

// Wire a dropzone+file input to a hidden chosen-file store.
function wireDropzone(zoneId, inputId, onFile) {
  const zone = document.getElementById(zoneId);
  const input = document.getElementById(inputId);
  zone.addEventListener("click", () => input.click());
  // The chosen file name is written inside the zone, which is a role="button", and assistive tech reads that as
  // presentational. A separate, empty live region next to the zone says what was chosen.
  const live = document.createElement("p");
  live.className = "visually-hidden";
  live.setAttribute("role", "status");
  zone.insertAdjacentElement("afterend", live);
  const choose = onFile;
  onFile = function (file) {
    choose(file);
    live.textContent = "";
    setTimeout(() => { live.textContent = "Chosen: " + file.name + "."; }, 50);
  };
  zone.setAttribute("tabindex", "0");
  zone.setAttribute("role", "button");
  zone.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); input.click(); }
  });
  zone.addEventListener("dragover", (e) => { e.preventDefault(); zone.classList.add("dragover"); });
  zone.addEventListener("dragleave", (e) => {
    if (zone.contains(e.relatedTarget)) return;
    zone.classList.remove("dragover");
  });
  zone.addEventListener("drop", (e) => {
    e.preventDefault();
    zone.classList.remove("dragover");
    if (e.dataTransfer.files.length) { input.files = e.dataTransfer.files; onFile(input.files[0]); }
  });
  input.addEventListener("change", () => { if (input.files.length) onFile(input.files[0]); });
}

function validClientSide(file, statusEl) {
  const name = file.name.toLowerCase();
  const isTex = name.endsWith(".tex");
  const isZip = name.endsWith(".zip");
  if (!isTex && !isZip) { statusEl.textContent = "Please choose a .tex file or a project .zip."; return false; }
  const maxBytes = isZip ? MAX_ZIP_BYTES : MAX_TEX_BYTES;
  if (file.size > maxBytes) { statusEl.textContent = `File is too large (max ${isZip ? "10" : "5"} MB).`; return false; }
  if (file.size === 0) { statusEl.textContent = "That file is empty."; return false; }
  return true;
}

function validDocxClientSide(file, statusEl) {
  if (!file.name.toLowerCase().endsWith(".docx")) { statusEl.textContent = "Please choose a .docx file."; return false; }
  if (file.size === 0) { statusEl.textContent = "That file is empty."; return false; }
  if (file.size > MAX_DOCX_BYTES) { statusEl.textContent = "File is too large (max 5 MB)."; return false; }
  return true;
}

function validBibClientSide(file, statusEl) {
  if (!file.name.toLowerCase().endsWith(".bib")) { statusEl.textContent = "Please choose a .bib file."; return false; }
  if (file.size === 0) { statusEl.textContent = "That file is empty."; return false; }
  if (file.size > MAX_BIB_BYTES) { statusEl.textContent = "File is too large (max 2 MB)."; return false; }
  return true;
}

// A failed run is when the page's ModernTex card is most relevant, but the card sits below the FAQ where few scroll
// (5 views in five weeks against about 30 failed runs, 2026-10-22). On the first failure, move that same card up under
// the error. It keeps its analytics (offer_view, offer_click) and its link gains utm_content=after-error.
function surfaceOffer(resultEl) {
  const card = document.querySelector("aside.tool-offer[data-offer]");
  if (!card || card.dataset.surfaced) return;
  card.dataset.surfaced = "1";
  const link = card.querySelector("a.tool-offer-link");
  if (link) {
    try {
      const u = new URL(link.getAttribute("href"), window.location.href);
      u.searchParams.set("utm_content", "after-error");
      link.setAttribute("href", u.pathname + u.search);
    } catch (_) { /* keep the original link */ }
  }
  resultEl.insertAdjacentElement("afterend", card);
}

function renderError(resultEl, status, payload) {
  renderErrorText(resultEl, status, payload);
  if (status !== 429) surfaceOffer(resultEl);
}

function renderErrorText(resultEl, status, payload) {
  if (status === 429) { resultEl.innerHTML = '<div class="tool-error" role="alert">You\'ve reached the daily limit. Please try again tomorrow.</div>'; return; }
  if (payload && payload.error === "timeout") { resultEl.innerHTML = '<div class="tool-error" role="alert">Compilation reached the free tool\'s time limit (60 seconds for a .tex file, 120 for a .zip project or a diff). Your document may have an infinite loop or be too large for the free tool.</div>'; return; }
  // A compile failure. Each error may carry "hint" (what to change) and "learn_more" (a purplelink.llc guide) from the
  // backend's compile_explain rules; line 0 means no line of the document (a package or latexdiff error). An empty
  // error list still has a log, and "Something went wrong. Please try again." was wrong for it: a retry cannot help
  // (replay of 38 documents, 2026-12-09).
  if (payload && payload.error === "compile") {
    const errs = Array.isArray(payload.errors) ? payload.errors : [];
    const lines = errs.map(function (e) {
      let s = (e.line > 0 ? `Line ${e.line}: ` : "") + escapeHtml(String(e.message || ""));
      if (e.hint) s += `\n  What to change: ${escapeHtml(String(e.hint))}`;
      if (typeof e.learn_more === "string" && e.learn_more.indexOf("https://purplelink.llc/") === 0) {
        s += `\n  <a href="${escapeHtml(e.learn_more)}">More about this error</a>`;
      }
      return s;
    }).join("\n");
    let html = `<div class="tool-error" role="alert">Compilation failed:\n${lines || "LaTeX stopped without naming an error. The full log below shows the last thing it read."}</div>`;
    if (payload.log) {
      html += `<details class="compile-log"><summary>Full compile log</summary><pre tabindex="0">${escapeHtml(payload.log)}</pre></details>`;
    }
    resultEl.innerHTML = html;
    return;
  }
  const detail = payload && payload.detail ? escapeHtml(payload.detail) : "Something went wrong. Please try again.";
  resultEl.innerHTML = `<div class="tool-error" role="alert">${detail}</div>`;
}

/** The compiler's notes on a PDF it had to repair (a substituted font, figures drawn as boxes), from the
    X-Compile-Notes header: a JSON list of strings. Anything else gives no notes. */
function compileNotes(headerValue) {
  if (!headerValue) return [];
  try {
    const v = JSON.parse(headerValue);
    return Array.isArray(v) ? v.filter((n) => typeof n === "string" && n.trim()).slice(0, 10) : [];
  } catch (_) {
    return [];
  }
}

function showPdf(resultEl, blob, downloadName, notes) {
  const url = URL.createObjectURL(blob);
  resultEl.dataset.blobUrl = url;
  const list = (notes || []).map((n) => `<li>${escapeHtml(n)}</li>`).join("");
  resultEl.innerHTML =
    (list ? `<div class="tool-note" role="status"><p>The PDF was built with a change:</p><ul>${list}</ul></div>` : "") +
    `<a class="btn btn-primary" href="${url}" download="${escapeHtml(downloadName)}">Download ${escapeHtml(downloadName)}</a>` +
    `<div class="tool-preview"><iframe title="PDF preview" src="${url}"></iframe></div>`;
}

// POST a FormData; on a file response, offer a download link (no preview).
// mime may be one type or a list; downloadName may be a function of the type that matched (word-to-latex answers with a
// .zip when the document has images, and a .tex otherwise).
async function postForDownload(path, formData, statusEl, resultEl, downloadName, mime) {
  const accepted = Array.isArray(mime) ? mime : [mime];
  statusEl.innerHTML = '<span class="tool-spinner" aria-hidden="true"></span>Working… this can take up to a minute.';
  const prevUrl = resultEl.dataset.blobUrl;
  if (prevUrl) { URL.revokeObjectURL(prevUrl); delete resultEl.dataset.blobUrl; }
  resultEl.innerHTML = "";
  try {
    const resp = await fetch(API_BASE + path, { method: "POST", body: formData });
    const ctype = resp.headers.get("content-type") || "";
    const hit = accepted.find((m) => ctype.includes(m));
    if (resp.ok && hit) {
      if (typeof downloadName === "function") downloadName = downloadName(hit);
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      resultEl.dataset.blobUrl = url;
      statusEl.textContent = "Done.";
      resultEl.innerHTML =
        `<a class="btn btn-primary" href="${url}" download="${escapeHtml(downloadName)}">Download ${escapeHtml(downloadName)}</a>`;
    } else {
      let payload = null;
      try { payload = await resp.json(); } catch (_) {}
      statusEl.textContent = "";
      renderError(resultEl, resp.status, payload);
    }
  } catch (_) {
    statusEl.textContent = "";
    resultEl.innerHTML = '<div class="tool-error" role="alert">Network error. Please check your connection and try again.</div>';
  }
}

// POST a FormData to API_BASE+path; on PDF success call showPdf, else renderError.
async function postForPdf(path, formData, statusEl, resultEl, downloadName) {
  statusEl.innerHTML = '<span class="tool-spinner" aria-hidden="true"></span>Working… this can take up to a minute.';
  const prevUrl = resultEl.dataset.blobUrl;
  if (prevUrl) { URL.revokeObjectURL(prevUrl); delete resultEl.dataset.blobUrl; }
  resultEl.innerHTML = "";
  try {
    const resp = await fetch(API_BASE + path, { method: "POST", body: formData });
    const ctype = resp.headers.get("content-type") || "";
    if (resp.ok && ctype.includes("application/pdf")) {
      const blob = await resp.blob();
      statusEl.textContent = "Done.";
      showPdf(resultEl, blob, downloadName, compileNotes(resp.headers.get("X-Compile-Notes")));
    } else {
      let payload = null;
      try { payload = await resp.json(); } catch (_) {}
      statusEl.textContent = "";
      renderError(resultEl, resp.status, payload);
    }
  } catch (_) {
    statusEl.textContent = "";
    resultEl.innerHTML = '<div class="tool-error" role="alert">Network error. Please check your connection and try again.</div>';
  }
}

/** The files a .tex pulls in with \input, \include, \subfile or \import, outside comments, without the ones TeX
    ships itself. Used to warn before a single-file upload that cannot compile alone. */
function texIncludes(text) {
  const builtIn = ["glyphtounicode", "glyphtounicode.tex"];
  const found = [];
  String(text).split("\n").forEach(function (line) {
    const code = line.replace(/(^|[^\\])%.*$/, "$1");
    const re = /\\(input|include|subfile|subimport|import)\s*(?:\{([^{}]*)\}\s*)?\{([^{}]+)\}/g;
    let m;
    while ((m = re.exec(code))) {
      const dir = (m[1] === "import" || m[1] === "subimport") ? (m[2] || "") : "";
      let name = (dir ? dir.replace(/\/?$/, "/") : "") + m[3].trim();
      if (!name || builtIn.indexOf(name) !== -1) continue;
      if (!/\.[a-z]{2,4}$/i.test(name)) name += ".tex";
      if (found.indexOf(name) === -1) found.push(name);
    }
  });
  return found;
}
