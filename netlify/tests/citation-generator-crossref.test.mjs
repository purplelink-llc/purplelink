// cite-core on Crossref records the 2026-12-09 audit found mishandled: a book chapter was cited as a whole book (its
// title in italics, the book and editors left out), a subtitle was dropped, and an article with only an article number
// had no location. Records are trimmed copies of real Crossref responses (DOIs below); fetch is stubbed.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const SITE = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "site");
const mod = { exports: {} };
new Function("module", "exports", readFileSync(join(SITE, "tools/citation-generator/cite-core.js"), "utf8")).call(mod.exports, mod, mod.exports);
const C = mod.exports;

async function lookup(message) {
  const real = globalThis.fetch;
  globalThis.fetch = async () => ({ ok: true, status: 200, json: async () => ({ message }) });
  try { return await C.fetchDOI(message.DOI); } finally { globalThis.fetch = real; }
}

const CHAPTER = { type: "book-chapter", DOI: "10.1093/med/9780198849346.003.0039", page: "479-493",
  title: ["ST-segment elevation myocardial infarction"], author: [{ given: "Borja", family: "Ibanez" }, { given: "Stefan", family: "James" }],
  "container-title": ["The ESC Textbook of Intensive and Acute Cardiovascular Care"],
  editor: [{ given: "Marco", family: "Tubaro" }, { given: "Pascal", family: "Vranckx" }],
  publisher: "Oxford University Press", issued: { "date-parts": [[2021]] } };
const BOOK = "<em>The ESC Textbook of Intensive and Acute Cardiovascular Care</em>";
const DOI = "10.1093/med/9780198849346.003.0039";

test("a book chapter is cited as a chapter in an edited book, in all five styles", async () => {
  const d = await lookup(CHAPTER);
  assert.equal(d.type, "chapter");
  assert.equal(C.formatAPA(d), `Ibanez, B., & James, S. (2021). ST-segment elevation myocardial infarction. In M. Tubaro & P. Vranckx (Eds.), ${BOOK} (pp. 479–493). Oxford University Press. https://doi.org/${DOI}`);
  assert.equal(C.formatMLA(d), `Ibanez, Borja, and Stefan James. “ST-Segment Elevation Myocardial Infarction.” ${BOOK}, edited by Marco Tubaro and Pascal Vranckx, Oxford University Press, 2021, pp. 479-493. https://doi.org/${DOI}.`);
  assert.equal(C.formatChicago(d), `Ibanez, Borja, and Stefan James. 2021. “ST-Segment Elevation Myocardial Infarction.” In ${BOOK}, edited by Marco Tubaro and Pascal Vranckx, 479–493. Oxford University Press. https://doi.org/${DOI}.`);
  assert.equal(C.formatIEEE(d), `B. Ibanez and S. James, “ST-segment elevation myocardial infarction,” in ${BOOK}, M. Tubaro and P. Vranckx, Eds. Oxford University Press, 2021, pp. 479–493, doi: ${DOI}.`);
  assert.equal(C.formatACM(d), `Borja Ibanez and Stefan James. 2021. ST-segment elevation myocardial infarction. In ${BOOK}, Marco Tubaro and Pascal Vranckx (Eds.). Oxford University Press, 479–493. https://doi.org/${DOI}`);
});

test("one editor is Ed., three or more are listed (MLA: et al.), no editors leaves the clause out", async () => {
  const one = await lookup(Object.assign({}, CHAPTER, { editor: [{ given: "Marco", family: "Tubaro" }] }));
  assert.match(C.formatAPA(one), /In M\. Tubaro \(Ed\.\), /);
  assert.match(C.formatIEEE(one), /M\. Tubaro, Ed\. Oxford/);
  const three = await lookup(Object.assign({}, CHAPTER, { editor: [{ given: "Marco", family: "Tubaro" }, { given: "Pascal", family: "Vranckx" }, { given: "Eric", family: "Bonnefoy" }] }));
  assert.match(C.formatAPA(three), /In M\. Tubaro, P\. Vranckx, & E\. Bonnefoy \(Eds\.\), /);
  assert.match(C.formatMLA(three), /edited by Marco Tubaro et al\., Oxford/);
  const none = await lookup(Object.assign({}, CHAPTER, { editor: undefined }));
  assert.match(C.formatAPA(none), /\(2021\)\. ST-segment elevation myocardial infarction\. In <em>The ESC/);
});

test("whole books stay books, and journal articles stay articles", async () => {
  for (const type of ["book", "edited-book", "monograph", "reference-book"]) assert.equal((await lookup({ type, DOI: "10.1/b", title: ["B"] })).type, "book");
  for (const type of ["journal-article", "proceedings-article", "posted-content"]) assert.equal((await lookup({ type, DOI: "10.1/a", title: ["A"] })).type, "article");
});

test("a Crossref subtitle is joined to the title, once", async () => {
  const d = await lookup({ type: "journal-article", DOI: "10.1080/00325481.1989.11704454", title: ["Acute intermittent porphyria"],
    subtitle: ["More than just abdominal pain"], "container-title": ["Postgraduate Medicine"], volume: "85", issue: "3", page: "295-298",
    issued: { "date-parts": [[1989]] } });
  assert.equal(d.title, "Acute intermittent porphyria: More than just abdominal pain");
  const dup = await lookup({ type: "journal-article", DOI: "10.1/x", title: ["Design science: A primer"], subtitle: ["A primer"] });
  assert.equal(dup.title, "Design science: A primer");
  const q = await lookup({ type: "journal-article", DOI: "10.1/y", title: ["Why now?"], subtitle: ["Phishing at scale"] });
  assert.equal(q.title, "Why now? Phishing at scale");
});

test("an article number stands in for pages when there are none", async () => {
  const d = await lookup({ type: "journal-article", DOI: "10.1186/s12877-026-08035-z", title: ["Sarcopenia and urinary incontinence"],
    author: [{ given: "Ana", family: "Lee" }], "container-title": ["BMC Geriatrics"], volume: "26", "article-number": "412",
    issued: { "date-parts": [[2026]] } });
  assert.match(C.formatAPA(d), /<em>BMC Geriatrics<\/em>, <em>26<\/em>, Article 412\. https/);
  assert.match(C.formatMLA(d), /vol\. 26, 2026, article 412\./);
  assert.match(C.formatChicago(d), /<em>BMC Geriatrics<\/em> 26: 412\./);
  assert.match(C.formatIEEE(d), /vol\. 26, Art\. no\. 412, 2026\./);
  assert.match(C.formatACM(d), /26 \(2026\), Article 412\./);
  const paged = await lookup({ type: "journal-article", DOI: "10.1/p", title: ["P"], page: "1-9", "article-number": "5" });
  assert.equal(paged.articleNumber, "");
});
