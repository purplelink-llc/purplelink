// Alt Text Generator (site/tools/alt-text-generator/): the pure core (checks, counter, snippet escaping) and the page
// around it. It is a guided writer: the person writes the alt text, so these tests also hold the page to saying so.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const SITE = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "site");
const read = (p) => readFileSync(join(SITE, p), "utf8");
const DIR = "tools/alt-text-generator/";
const html = read(DIR + "index.html");
const A = (() => {
  const mod = { exports: {} };
  new Function("module", "exports", read(DIR + "alt-text-core.js")).call(mod.exports, mod, mod.exports);
  return mod.exports;
})();
const ids = (alt, opts) => A.check(alt, opts).map((c) => c.id);

// ---------- counter ----------

test("measure: counts characters and words after collapsing whitespace, and sets the guideline status", () => {
  assert.deepEqual(A.measure(""), { chars: 0, words: 0, status: "empty", guideline: 125 });
  assert.deepEqual(A.measure("  A  dog\n on a  beach. "), { chars: 17, words: 5, status: "ok", guideline: 125 });
  assert.equal(A.measure("x".repeat(125)).status, "ok");
  assert.equal(A.measure("x".repeat(126)).status, "long");
  assert.equal(A.measure("x".repeat(251)).status, "very-long");
  // An emoji or an accented letter outside the BMP counts as one character, as a person would count it.
  assert.equal(A.measure("café \u{1F415}").chars, 6);
});

// ---------- checks ----------

test("check: a plain description raises nothing but the optional full stop", () => {
  assert.deepEqual(ids("A golden retriever catches a red frisbee on a beach."), []);
  assert.deepEqual(ids("A golden retriever catches a red frisbee on a beach"), ["period"]);
  assert.equal(A.check("A golden retriever catches a red frisbee on a beach", {})[0].level, "tip");
});

test("check: starts with image of / photo of and the like", () => {
  for (const s of ["Image of a dog.", "photo of a dog.", "A picture of a dog.", "Graphic showing a dog.", "Icon of a dog."]) {
    assert.ok(ids(s).includes("prefix"), s);
  }
  assert.ok(!ids("Photographers at a protest. The photo of the year.").includes("prefix"));
  assert.ok(!ids("Imagery of the year winners.").includes("prefix"));
  assert.equal(A.check("Image of a dog.", {}).find((c) => c.id === "prefix").level, "fix");
});

test("check: file-name-looking text", () => {
  for (const s of ["IMG_2041.jpg", "dog.png", "DSC00123", "hero_banner_final", "team-photo-2", "Screenshot 2026-12-09 at 10.12.44"]) {
    assert.ok(ids(s).includes("filename"), s);
  }
  assert.ok(!ids("Team photo from 2026.").includes("filename"));
  assert.ok(!ids("A well-known author at a desk.").includes("filename"));
});

test("check: all capitals", () => {
  assert.ok(ids("SALE ENDS SUNDAY ON ALL SHOES").includes("caps"));
  assert.ok(!ids("NASA logo on a white wall.").includes("caps"));
  assert.ok(!ids("A sign says SALE.").includes("caps"));
});

test("check: keyword stuffing is a repeated word or a long list of short fragments", () => {
  assert.ok(ids("dog beach dog frisbee dog sunset").includes("stuffing"));
  assert.ok(ids("dog, beach, frisbee, sunset, summer, golden retriever, fun").includes("stuffing"));
  assert.ok(!ids("A dog, a boy and a frisbee on a beach at sunset.").includes("stuffing"));
});

test("check: a link or button is described by what it does, not by 'link' or 'icon'", () => {
  assert.ok(ids("Click here: search icon", { type: "functional" }).includes("functional-words"));
  assert.ok(!ids("Search", { type: "functional" }).includes("functional-words"));
  assert.ok(!ids("A link between two ideas.", { type: "informative" }).includes("functional-words"));
  // A one-word action needs no full stop.
  assert.deepEqual(ids("Purplelink home page", { type: "functional" }), []);
});

test("check: text that repeats the caption next to the image", () => {
  const nearby = "Our team at the 2026 retreat in Asheville, North Carolina.";
  assert.ok(ids("Our team at the 2026 retreat in Asheville.", { nearby }).includes("repeats-nearby"));
  assert.ok(!ids("Nine people on a porch holding coffee cups.", { nearby }).includes("repeats-nearby"));
  assert.ok(!ids("Team.", { nearby }).includes("repeats-nearby"));
});

test("check: text in the image has to be carried by the alt", () => {
  assert.ok(ids("A banner.", { type: "text", imageText: "Free shipping over $50" }).includes("text-not-included"));
  assert.ok(!ids("Banner: free shipping over $50.", { type: "text", imageText: "Free shipping over $50" }).includes("text-not-included"));
  assert.ok(ids("A banner.", { type: "text" }).includes("text-missing"));
});

test("check: length is a guideline (a tip) until 250 characters, then worth fixing", () => {
  const at125 = "a ".repeat(0) + "Word ".repeat(24) + "end.";
  assert.ok(!ids(at125).includes("length"));
  const long = A.check("The quick brown fox jumps over the lazy dog near the old stone bridge, and then runs along the river bank past the mill until it reaches the village green.", {}).find((c) => c.id === "length");
  assert.equal(long.level, "tip");
  assert.match(long.text, /guideline[^.]*not a rule/);
  const huge = A.check("The quick brown fox jumps over the lazy dog. ".repeat(7), {}).find((c) => c.id === "length");
  assert.equal(huge.level, "fix");
  assert.ok(ids("x".repeat(160) + " word.", { type: "complex" }).includes("complex-long"));
});

test("check: decorative never complains about the text, and says it is left out", () => {
  assert.deepEqual(ids("", { type: "decorative" }), []);
  assert.deepEqual(ids("IMG_1.jpg", { type: "decorative" }), ["decorative-ignored"]);
  assert.deepEqual(ids("", {}), []);
});

// ---------- snippets ----------

test("outputs: the HTML snippet escapes ampersands, angle brackets and both kinds of quote", () => {
  const o = A.outputs('A "dog" & <cat> in Tom\'s yard.', { src: "my pic.jpg" });
  assert.equal(o.html, '<img src="my pic.jpg" alt="A &quot;dog&quot; &amp; &lt;cat&gt; in Tom&#39;s yard.">');
  assert.doesNotMatch(o.html.replace(/^<img src="[^"]*" alt="|">$/g, ""), /["<>']|&(?!(?:quot|amp|lt|gt|#39);)/);
  // A hostile file name cannot break out of the src attribute either.
  const bad = A.outputs("ok", { src: '"><script>alert(1)</script>.jpg' });
  assert.equal(bad.html, '<img src="&quot;&gt;&lt;script&gt;alert(1)&lt;/script&gt;.jpg" alt="ok">');
  assert.doesNotMatch(bad.html, /<script/);
});

test("outputs: whitespace is collapsed, and the default file name is a placeholder", () => {
  const o = A.outputs("  A dog\n  on a beach.  ", {});
  assert.equal(o.alt, "A dog on a beach.");
  assert.equal(o.html, '<img src="your-image.jpg" alt="A dog on a beach.">');
  assert.equal(o.plain, "A dog on a beach.");
});

test("outputs: Markdown escapes brackets and backslashes in the alt and spaces and parentheses in the path", () => {
  const o = A.outputs("Chart [2026] of a\\b", { src: "my pic (1).png" });
  assert.equal(o.markdown, "![Chart \\[2026\\] of a\\\\b](my%20pic%20%281%29.png)");
});

test("outputs: a decorative image is alt=\"\" whatever was typed", () => {
  const o = A.outputs("A dog on a beach.", { decorative: true, src: "rule.png" });
  assert.equal(o.html, '<img src="rule.png" alt="">');
  assert.equal(o.markdown, "![](rule.png)");
  assert.equal(o.plain, "");
});

// Every expected line below was compiled in pdfLaTeX, LuaLaTeX and XeLaTeX (TeX Live 2026) on 2026-12-31, and the alt text read
// back from the PDF matched the input exactly.
test("outputs: the LaTeX snippet escapes what TeX would act on, and leaves the rest alone", () => {
  const BS = String.raw`\csname @backslashchar\endcsname`;
  for (const [alt, want] of [
    ["Rises to 90% (item #2), R&D cost $5, x_1", String.raw`Rises to 90\% (item \#2), R\&D cost \$5, x\_1`],
    ["set {a, b} then } and {", String.raw`set \{a, b\} then \} and \{`],
    ["about ~5 and ~", String.raw`about \string~5 and \string~`],
    [String.raw`path C:\Users\x`, `path C:${BS} Users${BS} x`],
    ["ends with \\", `ends with ${BS} `],
    [String.raw`a \ b`, `a ${BS}\\space b`],
    [String.raw`a \% b \\ c`, String.raw`a ${BS} \% b ${BS} ${BS}\space c`],
    [`x^2, [b] = c; "yes" – it’s café ≥ 5`, String.raw`x\string^2, [b] = c; "yes" – it’s café ≥ 5`],
    [String.raw`\textbf{no} \input{x}`, String.raw`${BS} textbf\{no\} ${BS} input\{x\}`],
    ["x^^2 and x^2", String.raw`x\string^\string^2 and x\string^2`],
    ["nice ^^ chart", String.raw`nice \string^\string^ chart`],
    ["a^^^^b", String.raw`a\string^\string^\string^\string^b`],
    ["end ^^", String.raw`end \string^\string^`],
    ["A dog on a beach \u{1F415}.", "A dog on a beach \u{1F415}."],
    ["北京的地图", "北京的地图"],
  ]) assert.equal(A.outputs(alt, { src: "fig.png" }).latex, `\\includegraphics[alt={${want}}]{fig.png}`, alt);
  assert.equal(A.outputs("Ignored.", { decorative: true, src: "rule.png" }).latex, "\\includegraphics[artifact]{rule.png}");
});

test("outputs: the LaTeX snippet names only files LaTeX can include", () => {
  const file = (src) => A.outputs("ok", { src }).latex.match(/\{([^{}]*)\}$/)[1];
  for (const s of ["fig-a.png", "photo.JPG", "photo.jpeg", "plot_2.pdf"]) assert.equal(file(s), s);
  for (const s of ["my fig.png", "a.webp", "a.gif", "a.svg", "a.heic", "a}b.png", "../a.png"]) assert.equal(file(s), "your-image", s);
});

// ---------- the page ----------

const ld = JSON.parse(html.match(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/)[1]);
const node = (t) => ld["@graph"].find((n) => n["@type"] === t);
const decode = (s) => s.replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#x27;|&#39;/g, "'").replace(/&amp;/g, "&");
const text = (s) => {
  let prev;
  do { prev = s; s = s.replace(/<[^>]*>/g, ""); } while (s !== prev);
  return decode(s);
};

test("page: title, description and canonical", () => {
  assert.match(html, /<title>Alt Text Generator[^<]*<\/title>/);
  assert.match(html, /<link rel="canonical" href="https:\/\/purplelink\.llc\/tools\/alt-text-generator\/">/);
  const desc = html.match(/<meta name="description" content="([^"]*)"/)[1];
  assert.ok(desc.length <= 160, desc.length);
  assert.equal(node("WebApplication").description, decode(desc));
  assert.ok(A.TYPES.length === 5 && [...html.matchAll(/name="at-type" value="(\w+)"/g)].map((m) => m[1]).join() === A.TYPES.map((t) => t.id).join());
});

test("page: every FAQ question and answer in the structured data is on the page, word for word", () => {
  const visible = [...html.matchAll(/<details><summary>([\s\S]*?)<\/summary><div class="faq-body">([\s\S]*?)<\/div><\/details>/g)].map((m) => [text(m[1]), text(m[2])]);
  assert.deepEqual(node("FAQPage").mainEntity.map((q) => [q.name, q.acceptedAnswer.text]), visible);
});

test("page: every HowTo step in the structured data is on the page", () => {
  const howto = html.match(/<section class="tool-howto">([\s\S]*?)<\/section>/)[1];
  const visible = [...howto.matchAll(/<li><strong>([\s\S]*?)\.<\/strong> ([\s\S]*?)<\/li>/g)].map((m) => [text(m[1]), text(m[2])]);
  assert.deepEqual(node("HowTo").step.map((s) => [s.name, s.text]), visible);
});

test("page: it says it is a guided writer, never claims AI output, and describes Lenscrib's alt text as not released", () => {
  const main = html.match(/<main[\s\S]*<\/main>/)[0];
  assert.ok(!main.includes("<script"));
  const visible = text(main);
  assert.match(visible, /guided writer/);
  assert.match(visible, /Nothing here looks at your picture or writes it for you/);
  assert.match(visible, /Batch alt text is not released yet/);
  assert.doesNotMatch(visible, /\bAI\b|artificial intelligence|machine learning|generates? (?:the )?alt|auto-?generat|automatic(?:ally)? (?:writes|generat)/i);
  assert.doesNotMatch(visible, /WCAG[- ]compliant|guarantee|seamless|supercharge|streamline|world-class|effortless|revolution/i);
  assert.doesNotMatch(visible, /—|&mdash;/);
});

test("page: the preview image has its own alt, and the page keeps the file in the browser", () => {
  assert.match(html, /<img id="at-preview-img" alt="[^"]+"/);
  const js = read(DIR + "alt-text.js");
  assert.match(js, /previewImg\.alt = "The image you chose/);
  assert.match(js, /readAsDataURL/);
  assert.doesNotMatch(js, /createObjectURL|fetch\(|XMLHttpRequest|sendBeacon|innerHTML|insertAdjacentHTML|eval\(|https?:\/\//);
  assert.match(js, /track\("tool_use", "alt-text-generator"\)/);
});

test("page: scripts are self-hosted, there are no inline styles or handlers, and no prefers-color-scheme rules", () => {
  for (const m of html.matchAll(/<script\b[^>]*\bsrc="([^"]+)"/g)) assert.match(m[1], /^\//, m[1]);
  assert.doesNotMatch(html, /\sstyle="/);
  assert.doesNotMatch(html, /\son[a-z]+="/);
  assert.doesNotMatch(read(DIR + "alt-text.css"), /prefers-color-scheme/);
});

test("page: it is registered for counts, the tools index, the sitemap and llms.txt", () => {
  assert.match(read("../netlify/lib/tool-counts.mjs"), /"alt-text-generator"/);
  assert.match(read("../netlify/lib/tool-counts.mjs"), /OFFER_APPS = \[[^\]]*"lenscrib"/);
  assert.match(read("tools/index.html"), /href="\/tools\/alt-text-generator\/"/);
  assert.match(read("sitemap.xml"), /<loc>https:\/\/purplelink\.llc\/tools\/alt-text-generator\/<\/loc>/);
  assert.match(read("llms.txt"), /tools\/alt-text-generator\//);
  assert.match(read("buddy-chat/links.json"), /"\/tools\/alt-text-generator\/"/);
});
