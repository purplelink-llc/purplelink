// Remotion entry for the One Dollar live-counter Short only; bundled by build-one-dollar.mjs.
import React from "react";
import { Composition, registerRoot } from "remotion";
import { OneDollar } from "./OneDollar.jsx";

const EMPTY = { track: { stats: { visitors: 0, contributors: 0, feesCents: 0, netCents: 0 }, day: 1, starts: {}, words: [], shot: "", shotAspect: 1, url: "", disclosure: "", frames: 30 } };
const Root = () => (
  <Composition id="OneDollar" component={OneDollar} width={1080} height={1920} fps={30} durationInFrames={30} defaultProps={EMPTY}
    calculateMetadata={({ props }) => ({ durationInFrames: props.track.frames })} />
);
registerRoot(Root);
