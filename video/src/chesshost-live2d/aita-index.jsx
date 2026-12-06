// Remotion entry for the AITA host Short only (Ines, the jenny Live2D model). Kept apart from the main Root, so the scheduled jobs
// that bundle src/index.jsx never import pixi.js or the Live2D plugin. Bundled only by build-aita-host.mjs.
import React from "react";
import { Composition, registerRoot } from "remotion";
import { AitaShort } from "./AitaShort.jsx";

const EMPTY = { lipMode: "vowel", track: { lip: [[0, 0, 0, 0, 0]], open: [0], cues: [], words: [], blinks: [], mouthVowel: [[0, 0]], mouthLoud: [[0, 0]], frames: 30, meta: { title: "" } } };
const Root = () => (
  <Composition id="L2dAita" component={AitaShort} width={1080} height={1920} fps={30} durationInFrames={30} defaultProps={EMPTY}
    calculateMetadata={({ props }) => ({ durationInFrames: props.track.frames })} />
);
registerRoot(Root);
