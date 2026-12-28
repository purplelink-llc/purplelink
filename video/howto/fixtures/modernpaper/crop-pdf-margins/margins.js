// Prints the left and right margin of the text on the first two pages of a PDF, then how much of page 2's text falls
// outside a rectangle drawn around page 1's text (PDFKit, macOS only). Usage: osascript -l JavaScript margins.js file.pdf
ObjC.import("PDFKit");
function text(p) {   // left and right edge of the text, in points: the union of its lines' boxes
  var r = p.selectionForRange($.NSMakeRange(0, p.numberOfCharacters)).selectionsByLine, a = 1e9, b = 0;
  for (var i = 0; i < r.count; i++) {
    var s = r.objectAtIndex(i), q = s.boundsForPage(p);
    if (!s.string.js.trim()) continue;
    a = Math.min(a, q.origin.x); b = Math.max(b, q.origin.x + q.size.width);
  }
  return [a, b];
}
function run(a) {
  var d = $.PDFDocument.alloc.initWithURL($.NSURL.fileURLWithPath(a[0])), out = [], t = [], n = (x) => (x / 72).toFixed(1);
  for (var i = 0; i < 2; i++) {
    var p = d.pageAtIndex(i), w = p.boundsForBox($.kPDFDisplayBoxCropBox).size.width;
    t.push(text(p));
    out.push("page " + (i + 1) + ": left margin " + n(t[i][0]) + " in, right margin " + n(w - t[i][1]) + " in");
  }
  out.push("page 1's crop on page 2: cuts off " + n(Math.max(0, t[0][0] - t[1][0])) + " in of text");
  return out.join("\n");
}
