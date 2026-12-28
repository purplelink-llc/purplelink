// Prints the text of a PDF, the same text Preview copies (PDFKit). osascript -l JavaScript pdftext.js FILE.pdf
ObjC.import("PDFKit");
function run(argv) {
  return $.PDFDocument.alloc.initWithURL($.NSURL.fileURLWithPath(argv[0])).string.js;
}
