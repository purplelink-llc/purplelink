// VRM host on a transparent three.js canvas. The model file is staged into the public dir at build time and never
// lives in the repo (see build-chess-host.mjs).
import React, { useEffect, useMemo, useState } from "react";
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { VRMLoaderPlugin, VRMUtils } from "@pixiv/three-vrm";
import { continueRender, delayRender, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { ThreeCanvas } from "@remotion/three";
import { useThree } from "@react-three/fiber";
import { blinkSchedule, poseAt } from "./motion.js";

function useVRM(file) {
  const [handle] = useState(() => delayRender("vrm load", { timeoutInMilliseconds: 120000 }));
  const [vrm, setVrm] = useState(null);
  useEffect(() => {
    const loader = new GLTFLoader();
    loader.register((parser) => new VRMLoaderPlugin(parser));
    loader.load(staticFile(file), (gltf) => {
      const v = gltf.userData.vrm;
      VRMUtils.removeUnnecessaryVertices(gltf.scene);
      VRMUtils.rotateVRM0(v); // no-op for VRM 1.0; turns a 0.x model to face +Z
      v.scene.traverse((o) => { o.frustumCulled = false; });
      const em = v.expressionManager;
      // a smile must not freeze the mouth or the blink: the sample's "happy" blocks both by default
      for (const e of em.expressions) { e.overrideMouth = "none"; e.overrideBlink = "none"; e.overrideLookAt = "none"; }
      v.lookAt.autoUpdate = false;
      console.log("CHESSHOST_META " + JSON.stringify({
        metaVersion: v.meta.metaVersion, name: v.meta.name || v.meta.title, authors: v.meta.authors || v.meta.author,
        licenseUrl: v.meta.licenseUrl, commercialUsage: v.meta.commercialUsage, allowRedistribution: v.meta.allowRedistribution,
        modification: v.meta.modification, creditNotation: v.meta.creditNotation,
        expressions: em.expressions.map((e) => e.expressionName), lookAt: v.lookAt.applier?.constructor?.name,
        springJoints: v.springBoneManager ? v.springBoneManager.joints.size : 0,
      }));
      setVrm(v);
      continueRender(handle);
    }, undefined, (e) => { console.error("CHESSHOST vrm load failed", e); });
  }, [file, handle]);
  return vrm;
}

function setPose(vrm, p) {
  const b = (n) => vrm.humanoid.getNormalizedBoneNode(n);
  const rot = (n, [x, y, z]) => { const o = b(n); if (o) o.rotation.set(x, y, z); };
  rot("head", p.head); rot("neck", p.neck); rot("chest", p.chest); rot("spine", p.spine);
  // arms down from the T-pose, hands resting in front of the hips
  rot("leftShoulder", [0, 0, -0.05 + p.shoulderLift]); rot("rightShoulder", [0, 0, 0.05 - p.shoulderLift]);
  rot("leftUpperArm", [0.1, 0, -1.22]); rot("rightUpperArm", [0.1, 0, 1.22]);
  rot("leftLowerArm", [0, -0.25, -0.12]); rot("rightLowerArm", [0, 0.25, 0.12]);
  const em = vrm.expressionManager;
  for (const [k, v] of Object.entries(p.mouth)) em.setValue(k, v * (1 - 0.35 * p.smile));
  em.setValue("happy", 0.32 * p.smile);
  em.setValue("relaxed", 0.25 * p.think);
  em.setValue("blink", p.blink);
  vrm.lookAt.yaw = p.gaze.yaw; vrm.lookAt.pitch = p.gaze.pitch;
}

// spring: frames of hair and cloth simulation replayed before each frame (0 = springs frozen at rest)
function Driver({ vrm, track, spring }) {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();
  const blinks = useMemo(() => blinkSchedule(durationInFrames / fps), [durationInFrames, fps]);
  const ctx = { ...track, blinks };
  const sb = vrm.springBoneManager;
  if (sb && spring > 0) {
    sb.reset();
    for (let k = spring; k >= 1; k--) {
      setPose(vrm, poseAt(frame - k, fps, ctx));
      vrm.humanoid.update();
      vrm.scene.updateMatrixWorld(true);
      sb.update(1 / fps);
    }
  }
  setPose(vrm, poseAt(frame, fps, ctx));
  vrm.humanoid.update(); vrm.lookAt.update(1 / fps); vrm.expressionManager.update();
  if (sb && spring > 0) { vrm.scene.updateMatrixWorld(true); sb.update(1 / fps); }
  vrm.nodeConstraintManager?.update();
  return <primitive object={vrm.scene} />;
}

function Camera({ y, dist }) {
  const { camera } = useThree();
  camera.position.set(0, y, dist);
  camera.lookAt(0, y - 0.03, 0);
  camera.updateProjectionMatrix();
  return null;
}

// width/height in px; frame "bust" (head and shoulders) or "waist"
export function Host({ width, height, track, file = "chess-host/host.vrm", spring = 0, framing = "bust", dpr = 1 }) {
  const vrm = useVRM(file);
  if (!vrm) return null;
  const eye = vrm.humanoid.getNormalizedBoneNode("head").getWorldPosition(new THREE.Vector3()).y;
  const tall = height > width;
  const view = framing === "waist" ? { y: eye - 0.16, dist: tall ? 1.55 : 1.9 } : { y: eye - 0.04, dist: tall ? 1.05 : 1.25 };
  return (
    <ThreeCanvas width={width} height={height} flat dpr={dpr} camera={{ fov: tall ? 30 : 22, near: 0.1, far: 20 }}
      gl={{ antialias: true, alpha: true, preserveDrawingBuffer: true }}>
      <Camera {...view} />
      <ambientLight intensity={1.1} />
      <directionalLight position={[1.2, 2.2, 2.5]} intensity={1.6} />
      <Driver vrm={vrm} track={track} spring={spring} />
    </ThreeCanvas>
  );
}
