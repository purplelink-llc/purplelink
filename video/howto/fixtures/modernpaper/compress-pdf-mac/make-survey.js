// Invented photo report for the compress-pdf-mac video: page 1 from survey.txt, then N picture pages made from
// Core Image noise over a gradient (no real photo). Usage: osascript -l JavaScript make-survey.js in.pdf out.pdf N
ObjC.import("PDFKit");ObjC.import("AppKit");ObjC.import("CoreImage");
function pic(w,h,seed){
  var noise=$.CIFilter.filterWithName("CIRandomGenerator").outputImage;
  noise=noise.imageByApplyingTransform($.CGAffineTransformMakeTranslation(seed*997,seed*577));
  var g=$.CIFilter.filterWithName("CILinearGradient");
  g.setValueForKey($.CIVector.vectorWithXY(0,0),"inputPoint0");g.setValueForKey($.CIVector.vectorWithXY(0,h),"inputPoint1");
  g.setValueForKey($.CIColor.colorWithRedGreenBlue(0.25+0.1*seed,0.45,0.25),"inputColor0");g.setValueForKey($.CIColor.colorWithRedGreenBlue(0.55,0.72,0.92),"inputColor1");
  var grad=g.outputImage;
  var b=$.CIFilter.filterWithName("CISoftLightBlendMode");b.setValueForKey(noise,"inputImage");b.setValueForKey(grad,"inputBackgroundImage");
  var out=b.outputImage.imageByCroppingToRect($.CGRectMake(0,0,w,h));
  var rep=$.NSBitmapImageRep.alloc.initWithCIImage(out);
  var im=$.NSImage.alloc.initWithSize($.NSMakeSize(w,h));im.addRepresentation(rep);return im;}
function run(a){
  var d=$.PDFDocument.alloc.initWithURL($.NSURL.fileURLWithPath(a[0]));
  for(var i=1;i<=Number(a[2]);i++){var p=$.PDFPage.alloc.initWithImage(pic(3000,2250,i));d.insertPageAtIndex(p,d.pageCount);}
  d.writeToURL($.NSURL.fileURLWithPath(a[1]));return "pages "+d.pageCount;}
