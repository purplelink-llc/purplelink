// Applies Preview's own Reduce File Size Quartz filter (/System/Library/Filters) while writing a copy, as File > Export does.
// Usage: osascript -l JavaScript reduce-file-size.js in.pdf out.pdf
ObjC.import("PDFKit");ObjC.import("Quartz");
function run(a){var d=$.PDFDocument.alloc.initWithURL($.NSURL.fileURLWithPath(a[0]));
 var f=$.QuartzFilter.quartzFilterWithURL($.NSURL.fileURLWithPath("/System/Library/Filters/Reduce File Size.qfilter"));
 var o=$.NSMutableDictionary.dictionary; o.setObjectForKey(f,"QuartzFilter");
 return String(d.writeToURLWithOptions($.NSURL.fileURLWithPath(a[1]),o));}
