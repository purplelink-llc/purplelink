/* Games: load the scripts a puzzle page does not need before the first move (achievements, confetti, share and the
   partner card) once the browser is idle, so the board is ready sooner on phones. Every caller checks that the
   script has loaded before using it. The URLs come from hidden anchors marked data-later, because the build stamps
   href attributes with a content hash and that stamp is what keeps a year-long cache correct. */
(function () {
  "use strict";
  var done = false;
  function load() {
    if (done) return;
    done = true;
    var links = document.querySelectorAll("a[data-later]");
    for (var i = 0; i < links.length; i++) {
      var s = document.createElement("script");
      s.src = links[i].getAttribute("href");
      s.async = false;   // keep their order
      document.body.appendChild(s);
    }
  }
  if ("requestIdleCallback" in window) window.requestIdleCallback(load, { timeout: 1500 });
  else window.setTimeout(load, 800);
  // a fast first move should not wait for idle time
  document.addEventListener("pointerdown", load, { once: true, capture: true });
  document.addEventListener("keydown", load, { once: true, capture: true });
})();
