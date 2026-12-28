/**
 * Success page for RubbleFront.
 *
 * Reads the Stripe Checkout Session id from the URL, asks the download function for the files that order is allowed
 * to fetch, and shows one button per platform. Each zip arrives in parts: they are fetched in order, checked for
 * length, joined, and only then offered to the browser as one file, so a short file is never saved.
 */
(function () {
  const box = document.getElementById("downloads");
  if (!box) return;

  const ENDPOINT = "/.netlify/functions/rubblefront-download";
  const TRIES = 3;
  const HELP = "Email ben@purplelink.llc with the address on your receipt and we will send the files directly.";

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text;
    return node;
  }

  function message(text) {
    box.textContent = "";
    box.appendChild(el("p", "tool-status", text));
  }

  function megabytes(bytes) {
    return Math.round(bytes / 1000000) + " MB";
  }

  async function fetchPart(file, index) {
    const expected = index < file.parts - 1 ? file.partSize : file.size - file.partSize * (file.parts - 1);
    let failure;
    for (let attempt = 0; attempt < TRIES; attempt++) {
      try {
        const res = await fetch(file.url + "&part=" + index);
        if (!res.ok) throw new Error("HTTP " + res.status);
        const blob = await res.blob();
        if (blob.size !== expected) throw new Error("short part");
        return blob;
      } catch (error) {
        failure = error;
      }
    }
    throw failure;
  }

  function save(link) {
    link.click();
  }

  async function download(file, button, status, link) {
    button.disabled = true;
    link.hidden = true;
    try {
      const parts = [];
      for (let i = 0; i < file.parts; i++) {
        status.textContent = "Downloading: " + Math.round((i / file.parts) * 100) + "% of " + megabytes(file.size) +
          ". Keep this page open.";
        parts.push(await fetchPart(file, i));
      }
      const whole = new Blob(parts, { type: "application/zip" });
      if (whole.size !== file.size) throw new Error("size mismatch");
      link.href = URL.createObjectURL(whole);
      link.download = file.name;
      link.textContent = "Save " + file.name;
      link.hidden = false;
      status.textContent = "Downloaded. If your browser did not save it, use the link below.";
      save(link);
    } catch {
      status.textContent = "The download did not finish. Press the button to try again. " + HELP;
    }
    button.disabled = false;
  }

  async function load() {
    const sessionId = new URLSearchParams(location.search).get("session_id");
    if (!sessionId || !/^cs_[A-Za-z0-9_]{10,200}$/.test(sessionId)) {
      message("Missing or invalid order reference. Open this page from the link Stripe sent you to after payment.");
      return;
    }
    try {
      const res = await fetch(ENDPOINT + "?session_id=" + encodeURIComponent(sessionId));
      const data = await res.json();
      if (!res.ok) {
        message(data.detail || "We could not prepare your download. " + HELP);
        return;
      }
      box.textContent = "";
      for (const file of data.files) {
        const wrap = el("div", "rf-file");
        const button = el("button", "btn btn-primary kit-dl-btn", "Download for " + file.label);
        button.type = "button";
        const status = el("p", "tool-status", "Version " + file.version + ", " + megabytes(file.size) + " zip.");
        const link = el("a", "rf-save");
        link.hidden = true;
        button.addEventListener("click", () => download(file, button, status, link));
        wrap.appendChild(button);
        wrap.appendChild(status);
        wrap.appendChild(link);
        box.appendChild(wrap);
      }
    } catch {
      message("We could not prepare your download. " + HELP);
    }
  }

  load();
})();
