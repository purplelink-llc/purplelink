// Separate Remotion entry for the Live2D host spike, so the main Root (and the scheduled jobs that bundle it) never
// imports pixi.js or the Live2D plugin. Bundled only by build-chess-host-live2d.mjs.
import React from "react";
import { Composition, registerRoot } from "remotion";
import { HostOnly, HostOverBoard } from "./Spike.jsx";

const EMPTY = { track: { lip: [[0, 0, 0, 0, 0]], open: [0], cues: [], words: [], blinks: [], mouthVowel: [[0, 0]], mouthLoud: [[0, 0]], frames: 30 }, lipMode: "vowel" };
const meta = ({ props }) => ({ durationInFrames: props.track.frames });
const Root = () => (
  <>
    <Composition id="L2dBoardWide" component={HostOverBoard} width={1920} height={1080} fps={30} durationInFrames={30} defaultProps={EMPTY} calculateMetadata={meta} />
    <Composition id="L2dBoardTall" component={HostOverBoard} width={1080} height={1920} fps={30} durationInFrames={30} defaultProps={EMPTY} calculateMetadata={meta} />
    <Composition id="L2dAloneWide" component={HostOnly} width={1920} height={1080} fps={30} durationInFrames={30} defaultProps={EMPTY} calculateMetadata={meta} />
    <Composition id="L2dAloneTall" component={HostOnly} width={1080} height={1920} fps={30} durationInFrames={30} defaultProps={EMPTY} calculateMetadata={meta} />
  </>
);
registerRoot(Root);
