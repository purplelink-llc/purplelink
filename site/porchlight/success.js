// /porchlight/success/: turn a paid Stripe session into the key and the download (porchlight-download).
(function () {
  function el(id) { return document.getElementById(id); }
  var keyStatus = el("key-status"), dlNote = el("dl-note");
  if (!keyStatus) return;

  function fail(message) {
    keyStatus.textContent = message;
    dlNote.textContent = "Use the link in your receipt email, or email us and we will help.";
  }

  function showKey(key, paidUntil) {
    el("key-text").textContent = key;
    el("key-open").href = "porchlight://key/" + key;
    if (paidUntil) el("paid-until").textContent = "It is paid until " + paidUntil + ".";
    el("key-box").hidden = false;
    keyStatus.textContent = "Your key is ready.";
    el("key-copy").addEventListener("click", function () {
      var note = el("copy-note");
      var select = function () {
        var range = document.createRange();
        range.selectNodeContents(el("key-text"));
        var selection = window.getSelection();
        selection.removeAllRanges();
        selection.addRange(range);
        note.textContent = "Selected. Press Command and C to copy.";
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(key).then(function () { note.textContent = "Copied."; }, select);
      } else select();
    });
  }

  var sessionId = new URLSearchParams(window.location.search).get("session_id") || "";
  if (!/^cs_[A-Za-z0-9_]{10,200}$/.test(sessionId)) {
    fail("We could not find your order from this address. Your key is in your receipt email.");
    return;
  }

  fetch("/.netlify/functions/porchlight-download?session_id=" + encodeURIComponent(sessionId))
    .then(function (resp) { return resp.json().then(function (body) { return { ok: resp.ok, body: body }; }); })
    .then(function (r) {
      if (!r.ok) { fail((r.body && r.body.detail) || "We could not get your order. Please try again in a minute."); return; }
      if (r.body.license) showKey(r.body.license, r.body.paidUntil);
      else keyStatus.textContent = "Your key is not ready yet. Try this page again in a few minutes, or email us.";
      var file = r.body.files && r.body.files[0];
      if (!file) { dlNote.textContent = "The download is not ready. Email us and we will send it."; return; }
      var link = document.createElement("a");
      link.className = "btn btn-primary";
      link.href = file.url;
      link.setAttribute("download", "");
      link.textContent = "Download for your Mac";
      el("downloads").appendChild(link);
      dlNote.textContent = file.label;
    })
    .catch(function () { fail("We could not get your order. Check your internet connection and try again."); });
})();
