// Lists the pages of a PDF that have no text on them (PDFKit, macOS only). Usage: osascript -l JavaScript pages.js file.pdf
ObjC.import("PDFKit");
function run(a) {
  var d = $.PDFDocument.alloc.initWithURL($.NSURL.fileURLWithPath(a[0])), n = d.pageCount, e = [];
  for (var i = 0; i < n; i++) { var s = d.pageAtIndex(i).string; if (!(s && s.js.trim())) e.push(i + 1); }
  return n + " pages, blank: " + e.join(", ");
}
