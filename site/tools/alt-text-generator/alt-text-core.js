/* Alt Text Generator core. Pure functions: no DOM, no network, no storage. The same file runs in the page and under
   node --test.

   This is a guided writer. Nothing here looks at an image or generates a description: the person writes the alt text,
   and these functions count it, check it for common problems and format it as an HTML snippet, Markdown, LaTeX
   or plain text.
   Checks follow WCAG 2.1 success criterion 1.1.1 and the W3C alt decision tree. The 125-character figure is a
   convention for screen-reader comfort. WCAG sets no limit, so it is reported as a guideline and never as a failure. */
(function (root, factory) {
  var api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.AltText = api;
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  var GUIDE_LENGTH = 125, LONG_LENGTH = 250;

  var TYPES = [
    { id: "informative", label: "Informative", hint: "A photo or illustration that adds something the page needs.",
      steps: [
        "Say what the image shows that matters on this page. Leave out what a reader does not need.",
        "Name the subject and what it is doing. Add the mood or setting only if the page depends on it.",
        "Do not start with \"image of\" or \"photo of\". A screen reader already says it is an image."
      ] },
    { id: "functional", label: "Link or button", hint: "The image is inside a link or a button, such as a logo that goes home.",
      steps: [
        "Describe where the link goes or what the button does, not what the picture looks like.",
        "\"Search\" is better than \"magnifying glass\". \"Purplelink home\" is better than \"purple logo\".",
        "Leave out \"link\", \"button\" and \"click\". Screen readers announce those already."
      ] },
    { id: "decorative", label: "Decorative", hint: "A flourish, a divider, or a picture beside text that says the same thing.",
      steps: [
        "If a reader would miss nothing without the image, the alt attribute stays but holds nothing: alt=\"\".",
        "Do not leave the attribute out. Some screen readers then read the file name aloud.",
        "When in doubt, describe it. A wrong empty alt hides content, and a plain description costs a reader a second."
      ] },
    { id: "complex", label: "Chart or diagram", hint: "A chart, graph, map or diagram that carries data or a process.",
      steps: [
        "Keep the alt short: name the kind of image and its main point, such as \"Bar chart: signups doubled between March and June.\"",
        "Put the full detail somewhere a reader can reach, as a data table or as text next to the image, and point to it.",
        "Do not read every number out in the alt. Long alt text is tiring to listen to and cannot be navigated."
      ] },
    { id: "text", label: "Text in the image", hint: "A banner, a quote card, a screenshot of a sentence, or a logo with words.",
      steps: [
        "The alt carries the same words that appear in the image, so no reader loses them.",
        "Real text on the page is better than text inside an image. Use the image only when you must.",
        "If the image also shows something that matters, add a short description after the words."
      ] }
  ];

  var STOP = ["the", "and", "for", "with", "that", "this", "from", "are", "was", "his", "her", "its", "has", "have", "into", "onto", "over", "near", "next", "out", "off", "one", "two", "who", "not", "but"];

  function normalize(s) {
    return String(s == null ? "" : s).replace(/\s+/g, " ").trim();
  }
  function chars(s) { return Array.from(s).length; }
  function words(s) { var n = normalize(s); return n ? n.split(" ").length : 0; }
  function flat(s) { return normalize(s).toLowerCase().replace(/[^\p{L}\p{N}\s]/gu, "").replace(/\s+/g, " ").trim(); }

  function measure(s) {
    var n = normalize(s), c = chars(n), w = words(n);
    var status = c === 0 ? "empty" : c <= GUIDE_LENGTH ? "ok" : c <= LONG_LENGTH ? "long" : "very-long";
    return { chars: c, words: w, status: status, guideline: GUIDE_LENGTH };
  }

  function typeById(id) {
    for (var i = 0; i < TYPES.length; i++) if (TYPES[i].id === id) return TYPES[i];
    return TYPES[0];
  }

  var PREFIX = /^(?:an?\s+|the\s+)?(?:image|picture|photo|photograph|graphic|icon)s?\s+(?:of|showing|that shows|depicting)\b/i;
  var FILE_EXT = /\.(?:jpe?g|png|gif|webp|svg|avif|heic|heif|bmp|tiff?)\b/i;
  var CAMERA = /^(?:img|dsc|dscn|dscf|pxl|image|photo|picture|screenshot|screen shot|untitled|scan)[\s_-]*\d{2,}/i;

  function looksLikeFileName(s) {
    if (FILE_EXT.test(s) || CAMERA.test(s)) return true;
    // One long token joined by underscores or hyphens, such as hero_banner_final or team-photo-2.
    return !/\s/.test(s) && s.length >= 6 && /[_-]/.test(s) && /^[\w.-]+$/.test(s);
  }

  function isAllCaps(s) {
    var letters = s.replace(/[^\p{L}]/gu, "");
    if (letters.length < 6) return false;
    var upper = letters.replace(/[^\p{Lu}]/gu, "");
    return upper.length / letters.length >= 0.8;
  }

  function looksStuffed(s) {
    var tokens = (flat(s).match(/[\p{L}\p{N}]{3,}/gu) || []).filter(function (t) { return STOP.indexOf(t) < 0; });
    var seen = {}, repeated = false;
    tokens.forEach(function (t) { seen[t] = (seen[t] || 0) + 1; if (seen[t] >= 3) repeated = true; });
    var parts = normalize(s).split(/\s*,\s*/).filter(Boolean);
    var list = parts.length >= 6 && parts.every(function (p) { return words(p) <= 3; });
    return repeated || list;
  }

  /* opts: { type, nearby, imageText }. Returns [{ id, level, text }]. level is "fix" (worth changing) or "tip" (optional). */
  function check(alt, opts) {
    opts = opts || {};
    var type = typeById(opts.type).id, raw = String(alt == null ? "" : alt), a = normalize(raw), out = [];
    function add(id, level, text) { out.push({ id: id, level: level, text: text }); }
    if (type === "decorative") {
      if (a) add("decorative-ignored", "tip", "A decorative image gets an empty alt, so the text you wrote is left out of the snippets. Pick another type to keep it.");
      return out;
    }
    if (!a) return out;
    if (/[\r\n]/.test(raw.trim())) add("line-breaks", "tip", "Line breaks are turned into spaces in the snippets.");
    if (PREFIX.test(a)) add("prefix", "fix", "Starts with \"image of\", \"photo of\" or similar. A screen reader already announces an image, so start with the subject.");
    if (looksLikeFileName(a)) add("filename", "fix", "Looks like a file name. Say what the image shows instead.");
    if (isAllCaps(a)) add("caps", "fix", "Mostly capital letters. Some screen readers spell these out letter by letter. Use ordinary capitalisation.");
    if (looksStuffed(a)) add("stuffing", "fix", "Reads like a list of keywords, or repeats a word. Write one natural description.");
    if (type === "functional" && /\b(?:link|button|click|icon)\b/i.test(a)) add("functional-words", "fix", "Says \"link\", \"button\", \"click\" or \"icon\". Screen readers announce the role already, so describe the destination or action.");
    var near = flat(opts.nearby || ""), me = flat(a);
    if (near && me.length >= 10 && near.indexOf(me) >= 0) add("repeats-nearby", "fix", "Repeats the text around the image. A reader would hear the same thing twice. Say what the image adds, or choose Decorative.");
    if (type === "text") {
      var shown = flat(opts.imageText || "");
      if (!shown) add("text-missing", "tip", "Type the words shown in the image into the box above and this checks that the alt includes them.");
      else if (me.indexOf(shown) < 0) add("text-not-included", "fix", "The alt does not include the words you typed from the image. Readers who cannot see it would miss them.");
    }
    var m = measure(a);
    if (m.chars > LONG_LENGTH) add("length", "fix", "Over " + LONG_LENGTH + " characters. Long alt text is tiring to listen to. Keep the main point here and put the rest in text next to the image.");
    else if (m.chars > GUIDE_LENGTH) add("length", "tip", "Over " + GUIDE_LENGTH + " characters. That is a guideline for comfortable listening, not a rule, and a complex image can need more.");
    if (type === "complex" && m.chars > 150) add("complex-long", "tip", "For a chart or diagram, name the kind of image and its main point, and put the data in a table or text next to it.");
    if (m.chars < 4 && type === "informative") add("short", "tip", "Very short. Does it say what the image shows?");
    if (m.words >= 4 && type !== "functional" && !/[.!?…:"')\]]$/.test(a)) add("period", "tip", "No full stop at the end. Optional, but it gives a screen reader a natural pause.");
    return out;
  }

  function escapeHtml(s) {
    return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function mdAlt(s) { return s.replace(/\\/g, "\\\\").replace(/\[/g, "\\[").replace(/\]/g, "\\]"); }
  function mdSrc(s) { return s.replace(/\s/g, "%20").replace(/\(/g, "%28").replace(/\)/g, "%29").replace(/</g, "%3C").replace(/>/g, "%3E"); }

  // LaTeX: the value of alt={...} on \includegraphics. \textbackslash and \textasciitilde would be stored as their names.
  function latexAlt(s) {
    return s.replace(/\\( ?)|[~^]|[%#&$_{}]/g, function (m, sp) {
      if (m === "~" || m === "^") return "\\string" + m;
      if (m.charAt(0) === "\\") return "\\csname @backslashchar\\endcsname" + (sp ? "\\space " : " ");
      return "\\" + m;
    });
  }
  // Only names LaTeX can include as they are; anything else (spaces, .webp, .heic) becomes a placeholder.
  function latexSrc(s) { return /^[A-Za-z0-9][A-Za-z0-9._-]*\.(png|jpe?g|pdf)$/i.test(s) ? s : "your-image"; }
  function latexSnippet(a, src, decorative) {
    return "\\includegraphics[" + (decorative ? "artifact" : "alt={" + latexAlt(a) + "}") + "]{" + latexSrc(src) + "}";
  }

  /* opts: { decorative, src }. A decorative image always gets alt="" and never the text. */
  function outputs(alt, opts) {
    opts = opts || {};
    var a = opts.decorative ? "" : normalize(alt), src = normalize(opts.src) || "your-image.jpg";
    return {
      alt: a,
      html: '<img src="' + escapeHtml(src) + '" alt="' + escapeHtml(a) + '">',
      markdown: "![" + mdAlt(a) + "](" + mdSrc(src) + ")",
      latex: latexSnippet(a, src, opts.decorative),
      plain: a
    };
  }

  return { TYPES: TYPES, GUIDE_LENGTH: GUIDE_LENGTH, LONG_LENGTH: LONG_LENGTH, typeById: typeById, normalize: normalize,
    measure: measure, check: check, outputs: outputs, escapeHtml: escapeHtml, looksLikeFileName: looksLikeFileName,
    isAllCaps: isAllCaps, looksStuffed: looksStuffed };
});
