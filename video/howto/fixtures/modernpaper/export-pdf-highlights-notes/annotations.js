// Prints a PDF's page count and its highlights, how many carry a note, and the pages they are on (PDFKit, read only).
ObjC.import('PDFKit');
function run(a) {
  var d = $.PDFDocument.alloc.initWithURL($.NSURL.fileURLWithPath(a[0]));
  var h = 0, notes = 0, pages = [];
  for (var i = 0; i < d.pageCount; i++) {
    var an = d.pageAtIndex(i).annotations;
    for (var j = 0; j < an.count; j++) {
      var x = an.objectAtIndex(j);
      if (x.type.js !== 'Highlight') continue;
      h++; if (pages.indexOf(i + 1) < 0) pages.push(i + 1);
      if (!x.contents.isNil() && x.contents.js.length > 0) notes++;
    }
  }
  return d.pageCount + ' pages, ' + h + ' highlights, ' + notes + ' with notes, on pages ' + pages.join(', ');
}
