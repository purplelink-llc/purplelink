/* Keyboard sound test. Every click is built here from filtered noise and short resonant tones with the Web Audio API.
   No sound file is loaded and nothing typed leaves the page: the key handler reads the key name only to pick
   a deeper sound for Space, Enter and Delete. The AudioContext is created inside the click that turns sound on. */
(function () {
  "use strict";

  /* Each profile: a noise burst (type, frequency, Q, length in seconds, level) plus up to two tones
     (frequency, level, decay). "drop" bends the tone down, which is what makes a thock. "gap" delays the second tone. */
  var PROFILES = {
    clicky: {
      label: "Clicky",
      note: "A sharp, high click with a short ring, like a blue-style switch.",
      noise: { type: "highpass", freq: 3200, q: 0.8, len: 0.028, gain: 0.55 },
      tones: [{ freq: 4300, gain: 0.32, decay: 0.03, wave: "sine" }, { freq: 2350, gain: 0.26, decay: 0.045, wave: "triangle", gap: 0.011 }],
      up: { gain: 0.45 }
    },
    tactile: {
      label: "Tactile",
      note: "A rounded bump with a soft tick, like a brown-style switch.",
      noise: { type: "bandpass", freq: 1900, q: 1.1, len: 0.034, gain: 0.5 },
      tones: [{ freq: 980, gain: 0.34, decay: 0.05, wave: "triangle", drop: 0.82 }],
      up: { gain: 0.3 }
    },
    linear: {
      label: "Linear",
      note: "A smooth, low thock with no click, like a red-style switch on a padded board.",
      noise: { type: "lowpass", freq: 1500, q: 0.7, len: 0.03, gain: 0.35 },
      tones: [{ freq: 230, gain: 0.7, decay: 0.085, wave: "sine", drop: 0.6 }],
      up: { gain: 0.18 }
    },
    soft: {
      label: "Soft",
      note: "A quiet, muffled tap, like a laptop keyboard in a quiet room.",
      noise: { type: "lowpass", freq: 900, q: 0.6, len: 0.024, gain: 0.3 },
      tones: [{ freq: 170, gain: 0.4, decay: 0.06, wave: "sine", drop: 0.75 }],
      up: { gain: 0.1 }
    }
  };

  var ctx = null, master = null, noiseBuf = null;

  function unlock() {
    if (!ctx) {
      var AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return false;
      ctx = new AC();
      master = ctx.createGain();
      master.gain.value = 0.6;
      master.connect(ctx.destination);
      noiseBuf = ctx.createBuffer(1, Math.ceil(ctx.sampleRate * 0.1), ctx.sampleRate);
      var d = noiseBuf.getChannelData(0);
      for (var i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
    }
    if (ctx.state === "suspended" && ctx.resume) ctx.resume();
    return true;
  }

  function setVolume(v) { if (master) master.gain.value = Math.max(0, Math.min(1, v)); }

  /* kind: "down", "up" or "big" (Space, Enter, Delete). Small random changes keep repeated keys from sounding identical. */
  function play(name, kind) {
    var p = PROFILES[name];
    if (!ctx || !p) return;
    var t0 = ctx.currentTime + 0.005;
    var up = kind === "up";
    var scale = up ? p.up.gain : 1;
    var pitch = (kind === "big" ? 0.72 : 1) * (0.95 + Math.random() * 0.1);

    var n = ctx.createBufferSource();
    n.buffer = noiseBuf;
    var f = ctx.createBiquadFilter();
    f.type = p.noise.type;
    f.frequency.value = p.noise.freq * pitch * (up ? 0.85 : 1);
    f.Q.value = p.noise.q;
    var ng = ctx.createGain();
    ng.gain.setValueAtTime(p.noise.gain * scale, t0);
    ng.gain.exponentialRampToValueAtTime(0.0001, t0 + p.noise.len);
    n.connect(f); f.connect(ng); ng.connect(master);
    n.start(t0, Math.random() * 0.05, p.noise.len + 0.01);

    if (up && name !== "clicky") return; /* only the clicky profile has an audible release tone */
    p.tones.forEach(function (tn) {
      var s = t0 + (tn.gap || 0);
      var o = ctx.createOscillator();
      o.type = tn.wave;
      var fr = tn.freq * pitch * (up ? 0.9 : 1);
      o.frequency.setValueAtTime(fr, s);
      if (tn.drop) o.frequency.exponentialRampToValueAtTime(fr * tn.drop, s + tn.decay);
      var g = ctx.createGain();
      g.gain.setValueAtTime(tn.gain * scale, s);
      g.gain.exponentialRampToValueAtTime(0.0001, s + tn.decay);
      o.connect(g); g.connect(master);
      o.start(s);
      o.stop(s + tn.decay + 0.02);
    });
  }

  window.KeySynth = { PROFILES: PROFILES, unlock: unlock, play: play, setVolume: setVolume };

  /* ---- page ---- */
  var box = document.getElementById("ks-box");
  if (!box) return;
  var toggle = document.getElementById("ks-toggle");
  var status = document.getElementById("ks-status");
  var vol = document.getElementById("ks-volume");
  var volOut = document.getElementById("ks-volume-out");
  var note = document.getElementById("ks-note");
  var counter = document.getElementById("ks-count");
  var on = false, profile = "tactile", presses = 0, counted = false;
  var BIG = { Space: 1, Enter: 1, NumpadEnter: 1, Backspace: 1, Tab: 1 };
  var MOD = { ShiftLeft: 1, ShiftRight: 1, ControlLeft: 1, ControlRight: 1, AltLeft: 1, AltRight: 1, MetaLeft: 1, MetaRight: 1, CapsLock: 1, Fn: 1 };

  function say(msg) { status.textContent = msg; }

  function setProfile(name) {
    profile = name;
    note.textContent = PROFILES[name].note;
  }

  function turn(next) {
    if (next) {
      if (!unlock()) { say("This browser has no Web Audio support, so it cannot play the sounds."); return; }
      setVolume(vol.value / 100);
    }
    on = next;
    toggle.setAttribute("aria-checked", on ? "true" : "false");
    toggle.textContent = on ? "Sound on" : "Sound off";
    say(on ? "Sound is on. Type in the box to hear " + PROFILES[profile].label.toLowerCase() + " keys." : "Sound is off.");
    if (on && !counted) {
      counted = true;
      if (window.plTrack) window.plTrack("tool_use", "keyboard-sound-test");
    }
  }

  toggle.addEventListener("click", function () { turn(!on); });

  Array.prototype.forEach.call(document.querySelectorAll('input[name="ks-profile"]'), function (r) {
    r.addEventListener("change", function () {
      if (!r.checked) return;
      setProfile(r.value);
      if (on) say("Sound is on. Type in the box to hear " + PROFILES[profile].label.toLowerCase() + " keys.");
    });
  });

  vol.addEventListener("input", function () {
    volOut.textContent = vol.value + "%";
    setVolume(vol.value / 100);
  });

  /* A sample button plays one press even when the switch is off, because pressing it is an explicit request. */
  Array.prototype.forEach.call(document.querySelectorAll("[data-sample]"), function (b) {
    b.addEventListener("click", function () {
      if (!unlock()) { say("This browser has no Web Audio support, so it cannot play the sounds."); return; }
      setVolume(vol.value / 100);
      var name = b.getAttribute("data-sample");
      play(name, "down");
      setTimeout(function () { play(name, "up"); }, 90);
      setTimeout(function () { play(name, "big"); }, 420);
    });
  });

  function bump() {
    presses += 1;
    counter.textContent = String(presses);
  }

  box.addEventListener("keydown", function (e) {
    if (e.repeat || e.metaKey || e.ctrlKey) return;
    bump();
    if (!on) return;
    if (MOD[e.code]) { play(profile, "up"); return; }
    play(profile, BIG[e.code] ? "big" : "down");
  });
  box.addEventListener("keyup", function (e) {
    if (!on || e.metaKey || e.ctrlKey || MOD[e.code]) return;
    play(profile, "up");
  });

  document.getElementById("ks-clear").addEventListener("click", function () {
    box.value = ""; presses = 0; counter.textContent = "0"; box.focus();
  });

  volOut.textContent = vol.value + "%";
  setProfile(profile);
})();
