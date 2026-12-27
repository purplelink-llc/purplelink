/* "Try it here" on /keyfeel/: five of the app's recordings, played only after a click or a key press.
   Typing in the box picks a recording by the key pressed. The text is not read, stored or sent. */
(function () {
  "use strict";
  var box = document.getElementById("kf-try");
  if (!box) return;
  var KS = window.KeySounds;
  var note = document.getElementById("kf-hear-status");
  var btn = document.getElementById("kf-hear");
  var field = document.getElementById("kf-type");
  var picks = [].slice.call(box.querySelectorAll('input[name="kf-sound"]'));
  var idle = note.textContent;
  var ready = {}, timers = [];

  function chosen() {
    for (var i = 0; i < picks.length; i++) if (picks[i].checked) return picks[i].value;
    return "tactile";
  }
  function fail(text) { note.textContent = text; return Promise.resolve(false); }

  /* Runs inside the click or key press, because browsers only start audio there. */
  function prepare(set) {
    if (!KS || !KS.unlock()) return fail("This browser cannot play these sounds. The free trial plays all of them.");
    if (ready[set]) return Promise.resolve(true);
    note.textContent = "Loading the sound...";
    return KS.load(set).then(function (ok) {
      if (!ok) return fail("The sound could not be loaded. Check your connection and try again.");
      ready[set] = true;
      note.textContent = idle;
      return true;
    });
  }

  function demo() {
    var set = chosen();
    timers.forEach(clearTimeout);
    timers = [];
    btn.setAttribute("aria-disabled", "true");
    prepare(set).then(function (ok) {
      btn.removeAttribute("aria-disabled");
      if (!ok || set !== chosen()) return;
      ["KeyK", "KeyE", "KeyY", "KeyS", "Space", "Enter"].forEach(function (code, i) {
        timers.push(setTimeout(function () { KS.play(set, "down", code); }, i * 170));
        timers.push(setTimeout(function () { KS.play(set, "up", code); }, i * 170 + 80));
      });
    });
  }

  btn.addEventListener("click", demo);
  picks.forEach(function (p) { p.addEventListener("change", demo); });
  field.addEventListener("keydown", function (e) {
    if (e.repeat) return;
    var set = chosen(), code = e.code;
    prepare(set).then(function (ok) { if (ok) KS.play(set, "down", code); });
  });
  field.addEventListener("keyup", function (e) {
    var set = chosen();
    if (ready[set]) KS.play(set, "up", e.code);
  });
})();
