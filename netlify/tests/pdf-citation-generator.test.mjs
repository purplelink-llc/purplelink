// PDF Citation Generator (site/tools/pdf-citation-generator/): finding the identifier a PDF carries, reading its
// metadata, the shared citation formatting (cite-core.js) and the page around it. The page itself was also run in a
// browser on pdfLaTeX test files and real journal PDFs (2026-12-09); pdf.js's browser build does not load in Node.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const SITE = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "site");
const read = (p) => readFileSync(join(SITE, p), "utf8");
const DIR = "tools/pdf-citation-generator/";
const html = read(DIR + "index.html");
const load = (p) => {
  const mod = { exports: {} };
  new Function("module", "exports", read(p)).call(mod.exports, mod, mod.exports);
  return mod.exports;
};
const PC = load(DIR + "pdf-citation-core.js");
const C = load("tools/citation-generator/cite-core.js");
// What the page lists: variants (an unjoined reading of a DOI broken across lines) are kept back as fallbacks.
const ids = (pages, xmp, info) => PC.findIds(pages, xmp, info).filter((c) => !c.variant).map((c) => `${c.type}:${c.value}`);

const decode = (s) =>
  s.replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#x27;|&#39;/g, "'").replace(/&amp;/g, "&");
const stripTags = (s) => {
  let prev;
  do { prev = s; s = s.replace(/<[^>]*>/g, ""); } while (s !== prev);
  return decode(s);
};

// ---------- finding the identifier ----------

test("a DOI in the XMP metadata comes first, and the same DOI on the page counts with it", () => {
  const xmp = "<x:xmpmeta><prism:doi>10.1038/nature14539</prism:doi></x:xmpmeta>";
  const found = PC.findIds(["Nature 521 doi:10.1038/nature14539.\nDeep learning", "Refs 10.1038/323533a0"], xmp, {});
  assert.deepEqual(found.map((c) => c.value), ["10.1038/nature14539", "10.1038/323533a0"]);
  assert.equal(found[0].where, "in the PDF's metadata");
  assert.equal(found[1].where, "on page 2");
});

test("dc:identifier with doi: or a doi.org link, and a DOI in the Info Subject or Custom fields, are read", () => {
  assert.deepEqual(ids([], "<dc:identifier>doi:10.1145/3292500.3330701</dc:identifier>", {}), ["doi:10.1145/3292500.3330701"]);
  assert.deepEqual(ids([], "<rdf:li>https://doi.org/10.1000/abc</rdf:li>", {}), ["doi:10.1000/abc"]);
  assert.deepEqual(ids([], "", { Subject: "Computers & Security, 92 (2020) 101234. doi:10.1016/j.cose.2020.101234" }), ["doi:10.1016/j.cose.2020.101234"]);
  assert.deepEqual(ids([], "", { Custom: { doi: "10.25300/MISQ/2022/15392" } }), ["doi:10.25300/MISQ/2022/15392"]);
  // pdf.js keeps the Info dictionary's standard keys at the top level and others, when it keeps them, under Custom.
  assert.deepEqual(ids([], "", { doi: "10.25300/MISQ/2022/15392" }), []);
});

test("a DOI broken across two lines is joined, but a heading or page number after a DOI is not", () => {
  assert.deepEqual(ids(["https://doi.org/10.1016/j.\ncose.2020.101234\n"]), ["doi:10.1016/j.cose.2020.101234"]);
  assert.deepEqual(ids(["doi:10.1038/nature14539.\nDeep learning"]), ["doi:10.1038/nature14539"]);
  assert.deepEqual(ids(["(see also 10.1145/3292500.3330701).\n1"]), ["doi:10.1145/3292500.3330701"]);
});

test("a join that may have glued a year onto a DOI keeps the unjoined reading as the next candidate", () => {
  const all = (p) => PC.findIds(p).map((c) => `${c.type}:${c.value}${c.variant ? " (variant)" : ""}`);
  assert.deepEqual(all(["doi:10.1000/abc.\n2020 Elsevier Ltd."]), ["doi:10.1000/abc.2020", "doi:10.1000/abc (variant)"]);
  assert.deepEqual(all(["https://doi.org/10.1016/j.\ncose.2020.101234"]), ["doi:10.1016/j.cose.2020.101234", "doi:10.1016/j (variant)"]);
  // A DOI that is not at a line break is read the same both ways and is not a variant.
  assert.deepEqual(all(["See doi:10.1000/xyz for details."]), ["doi:10.1000/xyz"]);
});

test("sentence punctuation after a DOI is dropped; a bracket that belongs to the DOI is kept", () => {
  assert.equal(PC.trimDoi("10.1000/x)."), "10.1000/x");
  assert.equal(PC.trimDoi("10.1002/(SICI)1097-4571(199806)49:8<693::AID-ASI4>3.0.CO;2-0"), "10.1002/(SICI)1097-4571(199806)49:8<693::AID-ASI4>3.0.CO;2-0");
  assert.equal(PC.trimDoi("10.1016/S0140-6736(20)30183-5,"), "10.1016/S0140-6736(20)30183-5");
  assert.equal(PC.trimDoi("10.1000/abc\";"), "10.1000/abc");
});

test("arXiv stamps, old-style IDs and arXiv DOIs are found as arXiv IDs", () => {
  assert.deepEqual(ids(["arXiv:1706.03762v7 [cs.CL] 2 Aug 2023\nAttention Is All You Need"]), ["arxiv:1706.03762v7"]);
  assert.deepEqual(ids(["arXiv:hep-th/9901001"]), ["arxiv:hep-th/9901001"]);
  assert.deepEqual(ids(["https://doi.org/10.48550/arXiv.2303.08774"]), ["arxiv:2303.08774"]);
});

test("an ISBN counts only when its check digit is right", () => {
  assert.deepEqual(ids(["The TeXbook. ISBN 0-201-13447-0. Addison-Wesley"]), ["isbn:0201134470"]);
  assert.deepEqual(ids(["ISBN 0-201-13447-1"]), []);
  assert.deepEqual(ids(["ISBN-13: 978-0-13-468599-1"]), ["isbn:9780134685991"]);
});

test("the first page outranks the second, and no identifier gives an empty list", () => {
  assert.deepEqual(ids(["See 10.1000/first", "doi: 10.1000/second"]), ["doi:10.1000/first", "doi:10.1000/second"]);
  assert.deepEqual(ids(["A preprint with no identifiers."], "", {}), []);
  assert.deepEqual(ids(undefined, undefined, undefined), []);
});

// ---------- the PDF's own fields ----------

test("metadata: XMP title and creators win; a producer title such as Microsoft Word - draft3.docx is left out", () => {
  const xmp = "<dc:title><rdf:Alt><rdf:li xml:lang=\"x-default\">Deep learning</rdf:li></rdf:Alt></dc:title>" +
    "<dc:creator><rdf:Seq><rdf:li>Yann LeCun</rdf:li><rdf:li>Geoffrey Hinton</rdf:li></rdf:Seq></dc:creator>" +
    "<prism:publicationName>Nature</prism:publicationName><prism:coverDate>2015-05-28</prism:coverDate>";
  assert.deepEqual(PC.fromMetadata({ Title: "x" }, xmp), {
    title: "Deep learning", year: "2015", container: "Nature",
    authors: [{ family: "LeCun", given: "Yann" }, { family: "Hinton", given: "Geoffrey" }],
  });
  assert.equal(PC.fromMetadata({ Title: "Microsoft Word - draft3.docx" }, "").title, "");
  assert.equal(PC.fromMetadata({ Title: "untitled" }, "").title, "");
});

test("metadata: a hostile XMP title (encoded or nested tags) comes out as plain text with no < or >", () => {
  const title = (inner) => PC.fromMetadata({}, `<dc:title><rdf:Alt><rdf:li>${inner}</rdf:li></rdf:Alt></dc:title>`).title;
  for (const inner of [
    "Deep &lt;img src=x onerror=alert(1)&gt;learning",
    "Deep <<b>img src=x onerror=alert(1)>learning",
    "Deep &#60;script&#62;alert(1)&#60;/script&#62;learning",
    "Deep &amp;lt;b&amp;gt;learning",
  ]) {
    const t = title(inner);
    assert.doesNotMatch(t, /[<>]/, t);
    assert.match(t, /^Deep /, t);
  }
  assert.equal(title("Q&amp;A: R&amp;D &#8211; a review"), "Q&A: R&D \u2013 a review");
});

test("metadata: the file's creation date is not taken as the publication year", () => {
  assert.equal(PC.fromMetadata({ CreationDate: "D:20261209093000Z" }, "<xmp:CreateDate>2026-12-09</xmp:CreateDate>").year, "");
});

test("metadata: one creator entry holding the whole list is split, with name particles kept", () => {
  const xmp = "<dc:creator><rdf:Seq><rdf:li>Mohneesh Hinduja, Edona Elshan, and Gert-Jan de Vreede</rdf:li></rdf:Seq></dc:creator>";
  assert.deepEqual(PC.fromMetadata({}, xmp).authors, [
    { family: "Hinduja", given: "Mohneesh" }, { family: "Elshan", given: "Edona" }, { family: "de Vreede", given: "Gert-Jan" }]);
  assert.deepEqual(PC.splitAuthors("Jane Doe; John Smith"), [{ family: "Doe", given: "Jane" }, { family: "Smith", given: "John" }]);
  assert.deepEqual(PC.splitAuthors("LeCun, Yann"), [{ family: "LeCun", given: "Yann" }]);
  assert.deepEqual(PC.splitAuthors("Wil van der Aalst and Ada Lovelace"),
    [{ family: "van der Aalst", given: "Wil" }, { family: "Lovelace", given: "Ada" }]);
});

// ---------- shared formatting ----------

test("cite-core: formats the same record the Citation Generator always did", () => {
  const d = { type: "article", authors: [{ family: "LeCun", given: "Yann" }, { family: "Bengio", given: "Yoshua" }, { family: "Hinton", given: "Geoffrey" }],
    title: "Deep learning", container: "Nature", volume: "521", issue: "7553", pages: "436-444", year: "2015", doi: "10.1038/nature14539" };
  assert.equal(C.formatAPA(d), "LeCun, Y., Bengio, Y., & Hinton, G. (2015). Deep learning. <em>Nature</em>, <em>521</em>(7553), 436–444. https://doi.org/10.1038/nature14539");
  assert.equal(C.formatIEEE(d), "Y. LeCun, Y. Bengio, and G. Hinton, “Deep learning,” <em>Nature</em>, vol. 521, no. 7553, pp. 436–444, 2015. doi: 10.1038/nature14539.");
  // Page ranges: en dash in APA, Chicago, IEEE and ACM; MLA keeps the hyphen as entered.
  assert.match(C.formatChicago(d), /: 436–444\./);
  assert.match(C.formatACM(d), /436–444/);
  assert.match(C.formatMLA(d), /pp\. 436-444\./);
  assert.match(C.formatAPA({ ...d, pages: "A12 -- A15" }), /, A12–A15\. /);
  assert.match(C.formatAPA({ ...d, pages: "e0123" }), /, e0123\. /);
  // MLA and Chicago title-case the title; APA and IEEE keep it as given. Only all-lowercase words change.
  assert.match(C.formatMLA(d), /“Deep Learning\.”/);
  assert.match(C.formatChicago(d), /“Deep Learning\.”/);
  assert.match(C.formatAPA(d), /\. Deep learning\. /);
  assert.equal(C.titleCase("the role of DNA in mRNA vaccines: a review"), "The Role of DNA in mRNA Vaccines: A Review");
  assert.equal(C.titleCase("State-of-the-art methods for iPhone apps"), "State-of-the-Art Methods for iPhone Apps");
  assert.equal(C.titleCase("learning to rank with p53 data via e-mail"), "Learning to Rank with p53 Data via E-mail");
  assert.equal(C.titleCase("DEEP LEARNING"), "DEEP LEARNING");
  // Crossref markup and line breaks in titles (10.64898/2026.03.26.714369).
  assert.equal(C.plainTitle("Biofilm initiation in\n                  <i>Escherichia coli</i>"), "Biofilm initiation in Escherichia coli");
  assert.equal(C.plainTitle("CO<sub>2</sub> uptake &amp; <scp>dna</scp>"), "CO2 uptake & dna");
  assert.equal(C.plainTitle("x < y and a<b"), "x < y and a<b");
  assert.equal(C.titleCase("what is it good for?"), "What Is It Good For?");
  assert.match(C.formatMLA({ type: "book", authors: [], title: "war & peace" }), /<em>War &amp; Peace<\/em>/);
  assert.equal(C.formatAPA({ type: "article", authors: [{ family: "O'Neil", given: "<b>" }], title: "A <i>", year: "" }), "O'Neil, B. (n.d.). A &lt;i&gt;.");
  assert.deepEqual(C.detectType("https://doi.org/10.1000/abc"), { type: "doi", value: "10.1000/abc" });
  assert.equal(C.decodeEntities("A &amp; B &#8211; C"), "A & B – C");
});

test("cite-core: the Citation Generator loads it before its own script and no longer defines the formatters", () => {
  const cg = read("tools/citation-generator/index.html");
  const at = cg.search(/<script src="\/tools\/citation-generator\/cite-core\.js(\?v=[^"]*)?"><\/script>/);
  assert.ok(at > 0 && at < cg.indexOf("var C = window.CiteCore"));
  assert.doesNotMatch(cg, /function formatAPA|function fetchDOI/);
});

// ---------- the page ----------

const ld = JSON.parse(html.match(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/)[1]);
const node = (t) => ld["@graph"].find((n) => n["@type"] === t);

test("page: title, description and canonical", () => {
  assert.match(html, /<title>PDF Citation Generator[^<]*<\/title>/);
  assert.match(html, /<link rel="canonical" href="https:\/\/purplelink\.llc\/tools\/pdf-citation-generator\/">/);
  const desc = html.match(/<meta name="description" content="([^"]*)"/)[1];
  assert.ok(desc.length <= 160, desc.length);
  assert.equal(node("WebApplication").description, decode(desc));
});

test("page: every FAQ question and answer in the structured data is on the page, word for word", () => {
  const visible = [...html.matchAll(/<details><summary>([\s\S]*?)<\/summary><div class="faq-body">([\s\S]*?)<\/div><\/details>/g)]
    .map((m) => [stripTags(m[1]), stripTags(m[2])]);
  assert.deepEqual(node("FAQPage").mainEntity.map((q) => [q.name, q.acceptedAnswer.text]), visible);
});

test("page: every HowTo step in the structured data is on the page", () => {
  const howto = html.match(/<section class="tool-howto">([\s\S]*?)<\/section>/)[1];
  const visible = [...howto.matchAll(/<li><strong>([\s\S]*?)\.<\/strong> ([\s\S]*?)<\/li>/g)].map((m) => [stripTags(m[1]), stripTags(m[2])]);
  assert.deepEqual(node("HowTo").step.map((s) => [s.name, s.text]), visible);
});

test("page: scripts are self-hosted, pdf.js is the vendored copy, and there are no inline styles or handlers", () => {
  for (const m of html.matchAll(/<script\b[^>]*\bsrc="([^"]+)"/g)) assert.match(m[1], /^\//, m[1]);
  assert.doesNotMatch(html, /\sstyle="/);
  assert.doesNotMatch(html, /\son[a-z]+="/);
  const js = read(DIR + "pdf-citation.js");
  assert.match(js, /"\/assets\/vendor\/pdfjs-6\.4\.299\/pdf\.min\.mjs"/);
  assert.doesNotMatch(js, /https?:\/\//);
  assert.doesNotMatch(js, /innerHTML|insertAdjacentHTML|eval\(/);
  assert.match(js, /track\("tool_use", "pdf-citation-generator"\)/);
});

test("page: every control the script looks up exists", () => {
  const js = read(DIR + "pdf-citation.js");
  const used = new Set([...js.matchAll(/\$\("([a-z0-9-]+)"\)/g)].map((m) => m[1]));
  assert.ok(used.size >= 10);
  for (const id of used) assert.match(html, new RegExp(`id="${id}"`), id);
});

test("listings: sitemap, llms.txt and the tools index link the page", () => {
  assert.match(read("sitemap.xml"), /<loc>https:\/\/purplelink\.llc\/tools\/pdf-citation-generator\/<\/loc>/);
  assert.match(read("llms.txt"), /PDF Citation Generator.*https:\/\/purplelink\.llc\/tools\/pdf-citation-generator\//);
  assert.match(read("tools/index.html"), /href="\/tools\/pdf-citation-generator\/"/);
});

test("counts: the tool is counted, and views and clicks on its ModernPaper offer are kept", async () => {
  const tc = await import("../lib/tool-counts.mjs");
  assert.ok(tc.TOOL_SLUGS.includes("pdf-citation-generator"));
  assert.ok(tc.OFFER_APPS.includes("modernpaper"));
  assert.match(html, /data-offer="modernpaper"/);
});

test("ISBN lookup: name particles stay with the surname, and Open Library's catalogue URL is not printed", async () => {
  const realFetch = globalThis.fetch;
  globalThis.fetch = async () => ({ ok: true, json: async () => ({ "ISBN:9780143127741": { title: "The Body Keeps the Score",
    authors: [{ name: "Bessel van der Kolk" }, { name: "Smith, Jane" }], publishers: [{ name: "Penguin" }], publish_date: "2015",
    url: "http://openlibrary.org/books/OL26631800M/The_Body_Keeps_the_Score" } }) });
  try {
    const b = await C.fetchISBN("9780143127741");
    assert.deepEqual(b.authors, [{ family: "van der Kolk", given: "Bessel", suffix: "" }, { family: "Smith", given: "Jane", suffix: "" }]);
    assert.equal(b.url, "");
    assert.equal(C.formatAPA(b), "van der Kolk, B., & Smith, J. (2015). <em>The Body Keeps the Score</em>. Penguin.");
  } finally { globalThis.fetch = realFetch; }
});

test("names with a suffix (Jr., III) are not read as family, given, and each style places the suffix", async () => {
  const realFetch = globalThis.fetch;
  globalThis.fetch = async () => ({ ok: true, json: async () => ({ "ISBN:1": { title: "Why We Can't Wait",
    authors: [{ name: "Martin Luther King, Jr." }, { name: "John Smith III" }], publishers: [{ name: "Harper" }], publish_date: "1964" } }) });
  try {
    const d = await C.fetchISBN("1");
    assert.deepEqual(d.authors, [{ family: "King", given: "Martin Luther", suffix: "Jr." }, { family: "Smith", given: "John", suffix: "III" }]);
    assert.match(C.formatAPA(d), /^King, M\. L\., Jr\., & Smith, J\., III\. \(1964\)\./);
    assert.match(C.formatMLA(d), /^King, Martin Luther, Jr\., and John Smith III\. /);
    assert.match(C.formatIEEE(d), /^M\. L\. King Jr\. and J\. Smith III, /);
    assert.match(C.formatMLA({ ...d, authors: [d.authors[0]] }), /^King, Martin Luther, Jr\. <em>/);
    assert.match(C.formatAPA({ ...d, authors: [{ family: "World Health Organization", given: "" }] }), /^World Health Organization\. \(1964\)/);
  } finally { globalThis.fetch = realFetch; }
});
