// Separate Remotion entry for the Live2D host spike, so the main Root (and the scheduled jobs that bundle it) never
// imports pixi.js or the Live2D plugin. Bundled only by build-chess-host-live2d.mjs.
import React from "react";
import { Composition, registerRoot } from "remotion";
import { HostOnly, HostOverBoard } from "./Spike.jsx";
import { Dashboard } from "./Dashboard.jsx";
import { Long, LongTall, Thumb, longMeta } from "./Long.jsx";
import { ThumbHype, ChannelBanner } from "./Thumbs.jsx";
import { Slide } from "./Carousel.jsx";

const EMPTY = { track: { lip: [[0, 0, 0, 0, 0]], open: [0], cues: [], words: [], blinks: [], board: [{ t: 0, ply: 0, evalPly: 0, fen: "8/8/8/8/8/8/8/8 w - - 0 1", last: [], marks: [], arrows: [] }], analysis: { id: "", rating: 0, plies: [{ turn: "w", depth: 0, nodes: 0, nps: 0, lines: [{ score: { cp: 0 }, san: [] }] }] }, mouthVowel: [[0, 0]], mouthLoud: [[0, 0]], frames: 30 }, lipMode: "vowel" };
const meta = ({ props }) => ({ durationInFrames: props.track.frames });
const Root = () => (
  <>
    <Composition id="L2dDashWide" component={Dashboard} width={1920} height={1080} fps={30} durationInFrames={30} defaultProps={EMPTY} calculateMetadata={meta} />
    <Composition id="L2dDashTall" component={Dashboard} width={1080} height={1920} fps={30} durationInFrames={30} defaultProps={EMPTY} calculateMetadata={meta} />
    <Composition id="L2dBoardWide" component={HostOverBoard} width={1920} height={1080} fps={30} durationInFrames={30} defaultProps={EMPTY} calculateMetadata={meta} />
    <Composition id="L2dBoardTall" component={HostOverBoard} width={1080} height={1920} fps={30} durationInFrames={30} defaultProps={EMPTY} calculateMetadata={meta} />
    <Composition id="L2dAloneWide" component={HostOnly} width={1920} height={1080} fps={30} durationInFrames={30} defaultProps={EMPTY} calculateMetadata={meta} />
    <Composition id="L2dAloneTall" component={HostOnly} width={1080} height={1920} fps={30} durationInFrames={30} defaultProps={EMPTY} calculateMetadata={meta} />
    <Composition id="L2dLong" component={Long} width={1920} height={1080} fps={30} durationInFrames={30} defaultProps={{ lipMode: "vowel", track: null }} calculateMetadata={longMeta} />
    <Composition id="L2dLongTall" component={LongTall} width={1080} height={1920} fps={30} durationInFrames={30} defaultProps={{ lipMode: "vowel", track: null }} calculateMetadata={longMeta} />
    <Composition id="L2dSlide" component={Slide} width={1080} height={1350} fps={30} durationInFrames={1} defaultProps={{ slide: null }} />
    <Composition id="L2dThumb" component={Thumb} width={1280} height={720} fps={30} durationInFrames={30} defaultProps={{ lipMode: "vowel", track: null, variant: "A" }} calculateMetadata={longMeta} />
    <Composition id="L2dThumbHype" component={ThumbHype} width={1280} height={720} fps={30} durationInFrames={30} defaultProps={{ lipMode: "vowel", track: null, variant: "L1" }} calculateMetadata={longMeta} />
    <Composition id="L2dBanner" component={ChannelBanner} width={2560} height={1440} fps={30} durationInFrames={30} defaultProps={{ lipMode: "vowel", track: null }} calculateMetadata={longMeta} />
  </>
);
registerRoot(Root);
