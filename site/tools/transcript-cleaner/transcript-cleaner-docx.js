/* Writes a Word (.docx) file in the browser for the Transcript Cleaner. A .docx is a zip of three
   small XML parts plus a style sheet; this file writes that zip with no compression, so no library
   and no network request is needed. Text from the transcript is untrusted: it is XML-escaped and
   control characters are dropped. */
(function (root, factory) {
  var api = factory();
  if (typeof module === "object" && module && module.exports) module.exports = api;
  else root.TranscriptDocx = api;
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  var NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main";
  var REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships";
  var PKG = "http://schemas.openxmlformats.org/package/2006/relationships";
  var HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n';

  var table = null;
  function crc32(bytes) {
    if (!table) {
      table = new Uint32Array(256);
      for (var n = 0; n < 256; n++) {
        var c = n;
        for (var k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
        table[n] = c >>> 0;
      }
    }
    var crc = 0xffffffff;
    for (var i = 0; i < bytes.length; i++) crc = table[(crc ^ bytes[i]) & 255] ^ (crc >>> 8);
    return (crc ^ 0xffffffff) >>> 0;
  }

  function utf8(s) { return new TextEncoder().encode(s); }

  // Characters XML 1.0 does not allow are removed; the five markup characters are escaped.
  var BAD = /[\u0000-\u0008\u000B\u000C\u000E-\u001F\uFFFE\uFFFF]/g;
  function esc(s) {
    return s.replace(BAD, "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function run(text, bold) {
    if (text === "") return "";
    var parts = text.split("\n"), out = "";
    for (var i = 0; i < parts.length; i++) {
      if (i > 0) out += "<w:r><w:br/></w:r>";
      if (parts[i] !== "") out += "<w:r>" + (bold ? "<w:rPr><w:b/></w:rPr>" : "") + '<w:t xml:space="preserve">' + esc(parts[i]) + "</w:t></w:r>";
    }
    return out;
  }

  // paras: [{ time, name, body }]. The time is plain, the name is bold, the body follows.
  function documentXml(paras) {
    var body = "";
    for (var i = 0; i < paras.length; i++) {
      var p = paras[i], lead = "";
      if (p.time) lead += run(p.time, false);
      if (p.name) lead += run((p.time ? " " : "") + p.name, true);
      if (lead) lead += run(" ", false);
      body += "<w:p>" + lead + run(p.body, false) + "</w:p>";
    }
    if (body === "") body = "<w:p/>";
    return HEAD + '<w:document xmlns:w="' + NS + '"><w:body>' + body +
      '<w:sectPr><w:pgSz w:w="12240" w:h="15840"/><w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" w:header="720" w:footer="720" w:gutter="0"/></w:sectPr></w:body></w:document>';
  }

  var CONTENT_TYPES = HEAD + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">' +
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>' +
    '<Default Extension="xml" ContentType="application/xml"/>' +
    '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>' +
    '<Override PartName="/word/settings.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"/>' +
    '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>';
  var ROOT_RELS = HEAD + '<Relationships xmlns="' + PKG + '"><Relationship Id="rId1" Type="' + REL + '/officeDocument" Target="word/document.xml"/></Relationships>';
  var DOC_RELS = HEAD + '<Relationships xmlns="' + PKG + '"><Relationship Id="rId1" Type="' + REL + '/styles" Target="styles.xml"/><Relationship Id="rId2" Type="' + REL + '/settings" Target="settings.xml"/></Relationships>';
  var SETTINGS = HEAD + '<w:settings xmlns:w="' + NS + '"><w:compat><w:compatSetting w:name="compatibilityMode" w:uri="http://schemas.microsoft.com/office/word" w:val="15"/></w:compat></w:settings>';
  var STYLES = HEAD + '<w:styles xmlns:w="' + NS + '"><w:docDefaults><w:rPrDefault><w:rPr>' +
    '<w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="Calibri" w:cs="Calibri"/><w:sz w:val="22"/><w:szCs w:val="22"/><w:lang w:val="en-US"/></w:rPr></w:rPrDefault>' +
    '<w:pPrDefault><w:pPr><w:spacing w:after="160" w:line="264" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>' +
    '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style></w:styles>';

  // Stored (uncompressed) zip. Names are ASCII, so flag bit 11 is not needed.
  function zip(files) {
    var entries = [], size = 0, i;
    for (i = 0; i < files.length; i++) {
      var data = utf8(files[i].text), name = utf8(files[i].name);
      entries.push({ name: name, data: data, crc: crc32(data), offset: size });
      size += 30 + name.length + data.length;
    }
    var cdStart = size;
    for (i = 0; i < entries.length; i++) size += 46 + entries[i].name.length;
    size += 22;
    var buf = new Uint8Array(size), dv = new DataView(buf.buffer), o = 0;
    function w16(v) { dv.setUint16(o, v, true); o += 2; }
    function w32(v) { dv.setUint32(o, v, true); o += 4; }
    function wb(b) { buf.set(b, o); o += b.length; }
    for (i = 0; i < entries.length; i++) {
      var e = entries[i];
      w32(0x04034b50); w16(20); w16(0); w16(0); w16(0); w16(0x21);
      w32(e.crc); w32(e.data.length); w32(e.data.length); w16(e.name.length); w16(0);
      wb(e.name); wb(e.data);
    }
    for (i = 0; i < entries.length; i++) {
      var f = entries[i];
      w32(0x02014b50); w16(20); w16(20); w16(0); w16(0); w16(0); w16(0x21);
      w32(f.crc); w32(f.data.length); w32(f.data.length); w16(f.name.length);
      w16(0); w16(0); w16(0); w16(0); w32(0); w32(f.offset);
      wb(f.name);
    }
    w32(0x06054b50); w16(0); w16(0); w16(entries.length); w16(entries.length); w32(size - 22 - cdStart); w32(cdStart); w16(0);
    return buf;
  }

  function build(paras) {
    return zip([
      { name: "[Content_Types].xml", text: CONTENT_TYPES },
      { name: "_rels/.rels", text: ROOT_RELS },
      { name: "word/document.xml", text: documentXml(paras || []) },
      { name: "word/_rels/document.xml.rels", text: DOC_RELS },
      { name: "word/styles.xml", text: STYLES },
      { name: "word/settings.xml", text: SETTINGS }
    ]);
  }

  return { build: build, documentXml: documentXml, crc32: crc32, MIME: "application/vnd.openxmlformats-officedocument.wordprocessingml.document" };
});
