// Prints how many pages a PDF has and which are wider than tall as shown (PDFKit, macOS only).
// Usage: osascript -l JavaScript pages.js file.pdf
ObjC.import("PDFKit");
function run(a) {
  var d = $.PDFDocument.alloc.initWithURL($.NSURL.fileURLWithPath(a[0])), wide = [];
  for (var i = 0; i < d.pageCount; i++) {
    var p = d.pageAtIndex(i), s = p.boundsForBox($.kPDFDisplayBoxCropBox).size, turned = p.rotation % 180 !== 0;
    if (turned ? s.height > s.width : s.width > s.height) wide.push(i + 1);
  }
  return d.pageCount + " pages, landscape: " + (wide.join(", ") || "none");
}
