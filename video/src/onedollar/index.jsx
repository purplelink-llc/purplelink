// Remotion entry for the One Dollar live-counter Short only; bundled by build-one-dollar.mjs.
import React from "react";
import { Composition, registerRoot } from "remotion";
import { OneDollar } from "./OneDollar.jsx";

const EMPTY = { track: { plan: { day: 1, hook: { statement: "", number: { value: 0, fmt: "int", label: "" } }, motif: { motif: "D" }, motifData: { rows: [] }, variation: { palette: "violet", transition: "fade", layout: "center", camera: "zoom-in" }, today: { visitors: 0, contributors: 0, netCents: 0 }, arc: { line: "", name: null, gifts: 0, target: 100 }, share: "", disclosure: "", opener: { progress: null } }, starts: {}, words: [], url: "", frames: 30 } };
const Root = () => (
  <Composition id="OneDollar" component={OneDollar} width={1080} height={1920} fps={30} durationInFrames={30} defaultProps={EMPTY}
    calculateMetadata={({ props }) => ({ durationInFrames: props.track.frames })} />
);
registerRoot(Root);
