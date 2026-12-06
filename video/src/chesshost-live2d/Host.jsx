// Live2D host: Cubism 5 model drawn with Pixi v8 through the naari3 fork of pixi-live2d-display.
// Every frame is a pure function of the frame number: physics and the other stateful bits are replayed from a short
// run-in, so Remotion can render frames in any order across any number of tabs and get the same picture.
import React, { useLayoutEffect, useRef } from "react";
import { cancelRender, continueRender, delayRender, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { poseAt } from "./motion.js";

const DIR = "chess-host-live2d";
const RUN_IN = 45; // frames replayed before the target frame so physics (hair, bust) settles
const DEG = 57.2958;
const IDS = { // Haru ships the older upper-case ids; newer models use ParamAngleX and so on. Resolved once per model.
  angleX: ["ParamAngleX", "PARAM_ANGLE_X"], angleY: ["ParamAngleY", "PARAM_ANGLE_Y"], angleZ: ["ParamAngleZ", "PARAM_ANGLE_Z"],
  bodyX: ["ParamBodyAngleX", "PARAM_BODY_ANGLE_X"], bodyZ: ["ParamBodyAngleZ", "PARAM_BODY_ANGLE_Z"],
  eyeL: ["ParamEyeLOpen", "PARAM_EYE_L_OPEN"], eyeR: ["ParamEyeROpen", "PARAM_EYE_R_OPEN"],
  eyeLSmile: ["ParamEyeLSmile", "PARAM_EYE_L_SMILE"], eyeRSmile: ["ParamEyeRSmile", "PARAM_EYE_R_SMILE"],
  ballX: ["ParamEyeBallX", "PARAM_EYE_BALL_X"], ballY: ["ParamEyeBallY", "PARAM_EYE_BALL_Y"],
  browLY: ["ParamBrowLY", "PARAM_BROW_L_Y"], browRY: ["ParamBrowRY", "PARAM_BROW_R_Y"],
  browLAngle: ["ParamBrowLAngle", "PARAM_BROW_L_ANGLE"], browRAngle: ["ParamBrowRAngle", "PARAM_BROW_R_ANGLE"],
  mouthOpen: ["ParamMouthOpenY", "PARAM_MOUTH_OPEN_Y"], mouthForm: ["ParamMouthForm", "PARAM_MOUTH_FORM"],
  breath: ["ParamBreath", "PARAM_BREATH"], tere: ["ParamCheek", "PARAM_TERE"],
};

// The Cubism mask pass sets the GL clear colour to opaque white and Pixi does not set it again, so a model with masks turned every later frame white. Put it back before each render.
const clearTransparent = (app) => { const gl = app.renderer.gl; if (gl) gl.clearColor(0, 0, 0, 0); };

let enginePromise;
function engine() {
  if (!enginePromise) {
    enginePromise = (async () => {
      if (!window.Live2DCubismCore) {
        await new Promise((ok, no) => {
          const s = document.createElement("script");
          s.src = staticFile(`${DIR}/live2dcubismcore.min.js`);
          s.onload = ok; s.onerror = () => no(new Error("Cubism Core did not load"));
          document.head.appendChild(s);
        });
      }
      const [pixi, l2d] = await Promise.all([import("pixi.js"), import("@naari3/pixi-live2d-display/cubism5")]);
      return { pixi, Live2DModel: l2d.Live2DModel };
    })();
  }
  return enginePromise;
}

// framing: where the model sits in the canvas. "bust" fills a corner panel with head and shoulders,
// "waist" is the host alone on a key colour.
const FRAMING = { face: { scale: 3.4, cx: 0.5, top: -0.07 }, bust: { scale: 2.5, cx: 0.5, top: -0.01 }, upper: { scale: 2.25, cx: 0.5, top: 0 }, waist: { scale: 2.0, cx: 0.5, top: 0.01 } };

export function Host({ width: outW, height: outH, track, framing = "waist", lipMode = "vowel", dpr: outDpr = 1 }) {
  // Models with clipping masks are drawn wrongly when the canvas has a device pixel ratio above 1 (the mask pass uses the wrong viewport), so they are drawn at
  // ratio 1 on a canvas k times larger and shrunk with a transform; --model-super k in the build sets k.
  const k = track.hostSuper || 1, width = outW * k, height = outH * k, dpr = k > 1 ? 1 : outDpr;
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const host = useRef(null);
  const state = useRef(null);
  const ready = useRef(null);

  if (!ready.current) {
    ready.current = (async () => {
      const { pixi, Live2DModel } = await engine();
      const app = new pixi.Application();
      await app.init({ width, height, resolution: dpr, autoDensity: true, backgroundAlpha: 0, antialias: true, autoStart: false, preference: "webgl", preserveDrawingBuffer: true });
      window.app = app; // the plugin looks the renderer up here when it is not given one
      const model = await Live2DModel.from(staticFile(`${DIR}/${track.hostModel || "haru/haru.model3.json"}`), { autoUpdate: false, autoInteract: false, autoFocus: false, autoHitTest: false });
      model.setRenderer?.(app.renderer);
      const core = model.internalModel.coreModel;
      // The plugin's updateWebGLContext assumes a clipping manager exists; a model without masks has none, so give it an inert one.
      const rend = model.internalModel.renderer;
      // The stub exists only while it runs: draw() treats any clipping manager as real.
      const im = model.internalModel, origCtx = im.updateWebGLContext.bind(im);
      im.updateWebGLContext = (gl, id) => {
        const fake = rend && !rend._clippingManager;
        if (fake) rend._clippingManager = { _currentFrameNo: 0, _maskTexture: undefined, setGL() {} };
        try { origCtx(gl, id); } finally { if (fake) rend._clippingManager = undefined; }
      };
      console.log("CHESSHOST_META masking " + core.isUsingMasking?.());
      // Core 6 (Cubism SDK for Web 5-r.5) dropped drawables.renderOrders for Model.getRenderOrders(); the plugin still reads the old field.
      if (!core.getModel().drawables.renderOrders) core.getDrawableRenderOrders = () => core.getModel().getRenderOrders();
      const ids = {};
      const handles = new Map(); // parameter name -> the model's own id handle (the framework wants handles, not strings)
      for (let i = 0; i < core.getParameterCount(); i++) { const h = core.getParameterId(i); handles.set(h.getString().s, h); }
      for (const [k, list] of Object.entries(IDS)) { const n = list.find((id) => handles.has(id)); ids[k] = n ? handles.get(n) : null; }
      { const miss = Object.entries(ids).filter(([, v]) => !v).map(([k]) => k); console.log("CHESSHOST_META params missing: " + (miss.length ? miss.join(",") : "none")); }
      const fr = FRAMING[framing];
      const natH = model.height / model.scale.y;
      const s = (Math.min(height, width * 1.05) * fr.scale) / natH; // tall frames size by width so the host is not cropped
      const HP = track.hostProfile; // models whose head is not near the top of the canvas: size and place by the head instead
      const HEAD = { face: { box: 0.66, at: 0.06 }, bust: { box: 0.46, at: 0.07 }, upper: { box: 0.36, at: 0.03 }, waist: { box: 0.24, at: 0.08 } }[framing];
      const sc = HP ? (Math.min(height, width * 1.05) * HEAD.box) / (HP.size * natH) : s;
      model.scale.set(sc);
      model.anchor.set(0.5, 0);
      model.x = width * fr.cx;
      model.y = HP ? height * HEAD.at - HP.top * natH * sc : height * fr.top;
      const hideIdx = [];
      for (let i = 0; i < core.getPartCount(); i++) { if ((track.hostHide || []).includes(core.getPartId(i).getString().s)) hideIdx.push(i); }
      if (track.hostNoPhysics) { model.internalModel.physics = undefined; }
      // The plugin's own breath effect (internalModel.breath) keeps a private clock that nothing resets, so with the run-in replay it advances
      // about 46 steps per frame: in a video the breath sine runs ~46x fast and aliases into a whole-body bounce every few frames (a still starts
      // it fresh, so stills never show it). Breathing is driven here instead (p.breath01 below), so the plugin's is switched off.
      model.internalModel.breath = undefined;
      const st = { app, model, ids, cur: null };
      // Physics writes its outputs onto parameters that nothing resets while no motion plays, so chained outputs (jenny's rig feeds one pendulum into another) added up from
      // frame to frame and the head shook. Restore the saved base values before every step; track.hostLoadParams switches this on (Haru does not need it).
      if (track.hostLoadParams) model.internalModel.on("beforeMotionUpdate", () => core.loadParameters());
      // Parameters pinned after physics runs (id=value list): used to stop a rig's own body-sway pendulums from moving the whole figure.
      const pins = (track.hostPin || []).map((kv) => { const [id, v] = kv.split("="); return [id, Number(v)]; });
      const pinHandles = pins.map(([id, v]) => [handles.get(id), v]).filter(([h]) => h);
      if (pinHandles.length) model.internalModel.on("beforeModelUpdate", () => { for (const [h, v] of pinHandles) core.setParameterValueById(h, v); });
      model.internalModel.on("afterMotionUpdate", () => {
        const p = st.cur;
        if (!p) return;
        for (const i of hideIdx) core.setPartOpacityByIndex(i, 0);
        const set = (k, v) => { if (ids[k]) core.setParameterValueById(ids[k], v); };
        set("angleX", p.head[1] * DEG * 1.6); set("angleY", -p.head[0] * DEG * 1.6); set("angleZ", -p.head[2] * DEG * 1.4);
        set("bodyX", p.chest[1] * DEG * 2); set("bodyZ", -p.head[2] * DEG * 0.6);
        const open = 1 - p.blink; set("eyeL", open); set("eyeR", open);
        set("eyeLSmile", p.smile); set("eyeRSmile", p.smile);
        set("ballX", Math.max(-1, Math.min(1, p.gaze.yaw / 20))); set("ballY", Math.max(-1, Math.min(1, p.gaze.pitch / 20)));
        set("browLY", 0.55 * p.think + 0.2 * p.smile); set("browRY", 0.55 * p.think + 0.2 * p.smile);
        set("browLAngle", -0.5 * p.think); set("browRAngle", 0.5 * p.think);
        set("mouthOpen", p.mouth.open); set("mouthForm", Math.max(-1, Math.min(1, p.mouth.form + 0.45 * p.smile)));
        set("breath", p.breath01); set("tere", 0.35 * p.smile);
      });
      // The plugin's first draw in a page only uploads the textures and sets up the GL context, so it comes out blank. Do it now, off the clock.
      app.stage.addChild(model);
      for (let i = 0; i < 3; i++) { model.update(1); clearTransparent(app), app.renderer.render(app.stage); }
      return st;
    })();
  }

  useLayoutEffect(() => {
    const handle = delayRender(`live2d frame ${frame}`, { timeoutInMilliseconds: 120000 });
    ready.current.then((st) => {
      const { app, model } = st;
      const dt = 1000 / fps, blinks = track.blinks;
      const start = Math.max(0, frame - (track.hostRunIn || RUN_IN));
      if (track.hostPhysicsReset) model.internalModel.physics?.initialize(); // every frame replays its own run-in from rest, so no state leaks from the previous frame (a lively rig otherwise builds up a shake)
      for (let f = start; f <= frame; f++) {
        const p = poseAt(f, fps, { lip: track.lip, open: track.open, cues: track.cues, blinks });
        const m = track[lipMode === "loud" ? "mouthLoud" : "mouthVowel"][Math.min(track.frames - 1, f)] || [0, 0];
        p.mouth = { open: m[0], form: m[1] };
        p.breath01 = 0.5 + 0.5 * Math.sin((2 * Math.PI * f) / fps / 3.8);
        st.cur = p;
        model.elapsedTime = (f * dt);
        const n = track.hostSubSteps || 1; // a stiff physics rig is unstable at 30 steps a second (it shakes); n smaller steps per frame keep it calm
        for (let q = 0; q < n - 1; q++) model.internalModel.update(dt / n, f * dt);
        if (f < frame) { model.internalModel.update(dt / n, f * dt); } else { model.update(dt / n); clearTransparent(app), app.renderer.render(app.stage); }
      }
      if (!app.canvas.isConnected) host.current.appendChild(app.canvas); // before continueRender, so the screenshot always sees it
      continueRender(handle);
    }).catch((e) => { console.error("CHESSHOST_LIVE2D", e && e.stack || e); cancelRender(e); });
  }, [frame]);

  return <div style={{ width: outW, height: outH, position: "relative", overflow: "hidden" }}><div ref={host} style={{ width, height, position: "absolute", left: 0, top: 0, transform: `scale(${1 / k})`, transformOrigin: "0 0" }} /></div>;
}
