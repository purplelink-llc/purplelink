// Prints the window colour macOS uses in the light and dark appearance, and the paper colour of a PDF's first page
// drawn by PDFKit under the same two appearances. Run: osascript -l JavaScript page-colour.js file.pdf
ObjC.import('PDFKit'); ObjC.import('AppKit');
function hex(rep, x, y) {
  const c = rep.colorAtXY(x, y);
  return '#' + [c.redComponent, c.greenComponent, c.blueComponent].map(v => Math.round(v * 255).toString(16).toUpperCase().padStart(2, '0')).join('');
}
function bitmap(draw) {
  const rep = $.NSBitmapImageRep.alloc.initWithBitmapDataPlanesPixelsWidePixelsHighBitsPerSampleSamplesPerPixelHasAlphaIsPlanarColorSpaceNameBytesPerRowBitsPerPixel(null, 40, 40, 8, 4, true, false, 'NSDeviceRGBColorSpace', 0, 0);
  const g = $.NSGraphicsContext.graphicsContextWithBitmapImageRep(rep);
  $.NSGraphicsContext.setCurrentContext(g); draw(); g.flushGraphics;
  return rep;
}
function run(argv) {
  const page = $.PDFDocument.alloc.initWithURL($.NSURL.fileURLWithPath(argv[0])).pageAtIndex(0);
  return [['light', 'NSAppearanceNameAqua'], ['dark', 'NSAppearanceNameDarkAqua']].map(([label, name]) => {
    $.NSAppearance.setCurrentAppearance($.NSAppearance.appearanceNamed(name));
    const win = bitmap(() => { $.NSColor.windowBackgroundColor.setFill; $.NSRectFill($.NSMakeRect(0, 0, 40, 40)); });
    const pdf = $.NSBitmapImageRep.imageRepWithData(page.thumbnailOfSizeForBox($.NSMakeSize(400, 400), 0).TIFFRepresentation);
    return label + ': window ' + hex(win, 20, 20) + ', page ' + hex(pdf, 5, 5);
  }).join('\n');
}
