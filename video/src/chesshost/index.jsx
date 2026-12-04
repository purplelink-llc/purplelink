// Separate Remotion entry for the chess host spike, so the main Root (and the scheduled jobs that bundle it) never
// imports @pixiv/three-vrm. Bundled only by build-chess-host.mjs.
import React from "react";
import { Composition, registerRoot } from "remotion";
import { HostOnly, HostOverBoard } from "./Spike.jsx";

const EMPTY = { track: { lip: [[0, 0, 0, 0, 0]], open: [0], cues: [], words: [], frames: 30 }, spring: 0 };
const meta = ({ props }) => ({ durationInFrames: props.track.frames });
const Root = () => (
  <>
    <Composition id="ChessHostWide" component={HostOverBoard} width={1920} height={1080} fps={30} durationInFrames={30} defaultProps={EMPTY} calculateMetadata={meta} />
    <Composition id="ChessHostTall" component={HostOverBoard} width={1080} height={1920} fps={30} durationInFrames={30} defaultProps={EMPTY} calculateMetadata={meta} />
    <Composition id="HostOnlyWide" component={HostOnly} width={1920} height={1080} fps={30} durationInFrames={30} defaultProps={EMPTY} calculateMetadata={meta} />
    <Composition id="HostOnlyTall" component={HostOnly} width={1080} height={1920} fps={30} durationInFrames={30} defaultProps={EMPTY} calculateMetadata={meta} />
  </>
);
registerRoot(Root);
