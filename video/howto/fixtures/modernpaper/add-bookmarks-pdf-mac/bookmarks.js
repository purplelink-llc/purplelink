// Prints a PDF's page count and its top-level bookmarks with the page each one opens (PDFKit, read only).
ObjC.import('PDFKit');
function run(a) {
  var d = $.PDFDocument.alloc.initWithURL($.NSURL.fileURLWithPath(a[0]));
  var root = d.outlineRoot, out = [];
  var n = root.isNil() ? 0 : root.numberOfChildren;
  for (var i = 0; i < n; i++) {
    var o = root.childAtIndex(i);
    out.push(o.label.js + " p" + (Number(d.indexForPage(o.destination.page)) + 1));
  }
  return d.pageCount + " pages, " + n + (n == 1 ? " bookmark" : " bookmarks") + (n ? ": " + out.join(", ") : "");
}
