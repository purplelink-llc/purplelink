// The arXiv LaTeX Cleaner: the core (comment removal that never changes what TeX typesets, \iffalse and command
// removal, the project plan) and the page as files (structured data that matches the visible text, self-hosted
// scripts, the listings).
//
// Run with: node --test netlify/tests/arxiv-latex-cleaner.test.mjs

import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const SITE = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "site");
const read = (p) => readFileSync(join(SITE, p), "utf8");
const DIR = "tools/arxiv-latex-cleaner/";
const html = read(DIR + "index.html");

const mod = { exports: {} };
new Function("module", "exports", read(DIR + "arxiv-cleaner-core.js")).call(mod.exports, mod, mod.exports);
const AC = mod.exports;
const clean = (s, o) => AC.cleanTex(s, o).text;

const decode = (s) =>
  s.replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#x27;|&#39;/g, "'").replace(/&amp;/g, "&");
const stripTags = (s) => {
  let prev;
  do { prev = s; s = s.replace(/<[^>]*>/g, ""); } while (s !== prev);
  return decode(s);
};

// ---------- comments ----------

test("a whole-line comment goes, line and all; a trailing comment keeps its % so no space is added", () => {
  assert.equal(clean("a\n% private note\nb"), "a\nb");
  assert.equal(clean("  % indented note\nb"), "b");
  assert.equal(clean("word% glue\nnext"), "word%\nnext");
  assert.equal(clean("text % note"), "text %");
});

test("\\% is text, \\\\% is a line break followed by a comment", () => {
  assert.equal(clean("50\\% done. % note"), "50\\% done. %");
  assert.equal(clean("a line\\\\% after a break"), "a line\\\\%");
  assert.equal(clean("\\\\\\% odd"), "\\\\\\% odd");
});

test("verbatim-type environments are never touched, even across lines", () => {
  const src = "\\begin{verbatim}\n100% literal % kept\n\\end{verbatim}\n% gone";
  assert.equal(clean(src), "\\begin{verbatim}\n100% literal % kept\n\\end{verbatim}");
  const lst = "x\n\\begin{lstlisting}\na = 1 % kept\n\n\n\nb % kept\n\\end{lstlisting} % note";
  assert.equal(clean(lst), "x\n\\begin{lstlisting}\na = 1 % kept\n\n\n\nb % kept\n\\end{lstlisting} %");
  assert.equal(clean("\\begin{minted}{python}x % kept\\end{minted} % c"), "\\begin{minted}{python}x % kept\\end{minted} %");
});

test("\\verb, \\url, \\href and \\lstinline keep their % signs, in any order on the line", () => {
  assert.equal(clean("\\url{http://e.org/a%20b} and \\verb|50%| ok. % c"), "\\url{http://e.org/a%20b} and \\verb|50%| ok. %");
  assert.equal(clean("\\href{http://a%b}{50\\% text} % c"), "\\href{http://a%b}{50\\% text} %");
  assert.equal(clean("\\lstinline{a%b} % c"), "\\lstinline{a%b} %");
  assert.equal(clean("\\verb*|%|% c"), "\\verb*|%|%");
  assert.equal(clean("% \\url{x}\nkeep"), "keep");
});

test("\\lstinline and \\mintinline with options keep their % signs", () => {
  assert.equal(clean("\\lstinline[language=C]|a%b| % c"), "\\lstinline[language=C]|a%b| %");
  assert.equal(clean("\\mintinline[fontsize=\\small]{c}{a%b} % c"), "\\mintinline[fontsize=\\small]{c}{a%b} %");
  assert.equal(clean("\\mintinline{python}|x%y| % c"), "\\mintinline{python}|x%y| %");
});

test("environments a project defines as verbatim are found and left alone", () => {
  const pre = "\\lstnewenvironment{code}{}{}\\DefineVerbatimEnvironment{Shell}{Verbatim}{}\\newminted{python}{}\\newminted[rcode]{r}{}\\newtcblisting{box}{}\\newenvironment{myverb}{\\verbatim}{\\endverbatim}";
  assert.deepEqual(AC.detectVerbatim(pre).sort(), ["Shell", "box", "code", "myverb", "pythoncode", "rcode"]);
  const body = "\\begin{code}\na = 1 % kept\n\n\n\nb\n\\end{code}";
  assert.equal(clean(body, { verbatim: ["code"] }), body);
  assert.equal(clean(body), "\\begin{code}\na = 1 %\n\nb\n\\end{code}");
});

test("comment environments go, and an unclosed one is left as it was", () => {
  assert.equal(clean("a\n\\begin{comment}\ngone\n\\end{comment}\nb"), "a\nb");
  assert.equal(clean("a \\begin{comment} x \\end{comment} b"), "a  b");
  const r = AC.cleanTex("a\n\\begin{comment}\nnever closed");
  assert.equal(r.text, "a\n\\begin{comment}\nnever closed");
  assert.equal(r.kept.length, 1);
  assert.equal(clean("a\n\\begin{comment}\ngone\n\\end{comment}\nb", { commentEnv: false }), "a\n\\begin{comment}\ngone\n\\end{comment}\nb");
});

test("options turn each kind of removal off", () => {
  assert.equal(clean("a % c", { comments: false }), "a % c");
  assert.equal(clean("\\iffalse x \\fi", { iffalse: false }), "\\iffalse x \\fi");
  assert.equal(clean("\\todo{x}y", { commands: [] }), "\\todo{x}y");
});

// ---------- \iffalse ----------

test("\\iffalse blocks go; a block that fills its lines takes them with it, so no paragraph break is added", () => {
  assert.equal(clean("a\n\\iffalse\nold\n\\fi\nb"), "a\nb");
  assert.equal(clean("a \\iffalse old\\fi b"), "a b");
  assert.equal(clean("\\iffalse one\\fi x \\iffalse two\\fi"), "x ");
});

test("TeX skips spaces and the line end after \\fi, so the cleaner does too, and a blank line after stays a break", () => {
  assert.equal(clean("word\\iffalse x\\fi next"), "wordnext");
  assert.equal(clean("word\\iffalse x\\fi\nnext"), "word%\nnext");
  assert.equal(clean("word\\iffalse x\\fi\n\nnext"), "word%\n\nnext");
  assert.equal(clean("word \\iffalse x\\fi"), "word ");
});

test("an \\iffalse block holding another \\if or an \\else is left in place and reported", () => {
  const r = AC.cleanTex("\\iffalse nested \\ifx a b c\\fi done \\fi\n\\iffalse A\\else B\\fi");
  assert.equal(r.text, "\\iffalse nested \\ifx a b c\\fi done \\fi\n\\iffalse A\\else B\\fi");
  assert.equal(r.counts.iffalse, 0);
  assert.match(r.kept.join(" "), /2 \\iffalse blocks/);
});

test("\\ifthenelse and \\fill do not count as \\if or \\fi", () => {
  assert.equal(clean("\\iffalse x\\fill y \\fi z"), "z");
});

// ---------- commands ----------

test("\\todo goes with its optional and braced arguments, nested braces included", () => {
  assert.equal(clean("Text \\todo[inline]{x {nested}} more."), "Text  more.");
  assert.equal(clean("a\n\\todo{fix}\nb"), "a\nb");
  assert.equal(clean("\\todo*{x}y"), "y");
  assert.equal(clean("\\todocolor{x}"), "\\todocolor{x}");
});

test("a command's definition is kept, so the preamble still compiles", () => {
  assert.equal(clean("\\newcommand{\\todo}[1]{\\textbf{#1}}"), "\\newcommand{\\todo}[1]{\\textbf{#1}}");
  assert.equal(clean("\\renewcommand\\todo[1]{}"), "\\renewcommand\\todo[1]{}");
  assert.equal(clean("\\providecommand{\\todo}[2][]{}"), "\\providecommand{\\todo}[2][]{}");
});

test("other commands are removed by name, with or without a backslash; bad names are ignored", () => {
  const r = AC.cleanTex("\\note{a}\\fixme{b}\\keep{c}", { commands: ["\\note", "fixme", "x{y", ""] });
  assert.equal(r.text, "\\keep{c}");
  assert.equal(r.counts.commands, 2);
});

test("a \\todo inside verbatim stays", () => {
  assert.equal(clean("\\begin{verbatim}\n\\todo{x}\n\\end{verbatim}"), "\\begin{verbatim}\n\\todo{x}\n\\end{verbatim}");
});

test("runs of blank lines become one blank line; Windows line endings are kept", () => {
  assert.equal(clean("a\n\n\n\nb"), "a\n\nb");
  assert.equal(clean("a\r\n% c\r\nb\r\n"), "a\r\nb\r\n");
});

test("counts add up", () => {
  const r = AC.cleanTex("% a\nx % b\n\\begin{comment}\nc\n\\end{comment}\n\\iffalse d\\fi\n\\todo{e}");
  assert.deepEqual(r.counts, { comments: 2, commentEnvs: 1, iffalse: 1, commands: 1 });
  assert.equal(AC.total(r.counts), 5);
});

// ---------- the project plan ----------

const f = (text) => ({ text, size: text.length });
const bin = () => ({ size: 10 });
const project = {
  "paper/main.tex": f("\\documentclass{article}\\graphicspath{{figs/}}\n\\begin{document}\n\\input{sections/intro}\n% \\input{sections/old}\n\\includegraphics[width=1cm]{plot}\n\\includegraphics{figs/b.png}\n\\bibliography{refs}\n\\end{document}"),
  "paper/sections/intro.tex": f("Intro \\includegraphics{c}"),
  "paper/sections/old.tex": f("old"),
  "paper/figs/plot.pdf": bin(), "paper/figs/b.png": bin(), "paper/c.jpg": bin(), "paper/figs/unused.png": bin(),
  "paper/main.pdf": bin(), "paper/main.aux": bin(), "paper/main.bbl": bin(), "paper/refs.bib": f("@a{}"),
  "paper/.DS_Store": bin(), "__MACOSX/paper/._main.tex": bin(), "paper/main.synctex.gz": bin(), "paper/main.tex~": bin(),
  "paper/referee-letter.docx": bin(), "paper/acm.cls": f("x"),
};

test("plan: one top folder is the project root, and the main file is the one with \\documentclass", () => {
  const p = AC.plan(project);
  assert.equal(p.prefix, "paper/");
  assert.deepEqual(p.roots, ["paper/main.tex"]);
});

test("plan: build, backup, hidden and output files go; .bbl, .bib, styles and used files stay", () => {
  const rows = Object.fromEntries(AC.plan(project).rows.map((r) => [r.path, r.action]));
  assert.deepEqual(rows, {
    "__MACOSX/paper/._main.tex": "remove", "paper/.DS_Store": "remove", "paper/acm.cls": "keep", "paper/c.jpg": "keep",
    "paper/figs/b.png": "keep", "paper/figs/plot.pdf": "keep", "paper/figs/unused.png": "remove",
    "paper/main.aux": "remove", "paper/main.bbl": "keep", "paper/main.pdf": "remove", "paper/main.synctex.gz": "remove",
    "paper/main.tex": "keep", "paper/main.tex~": "remove", "paper/referee-letter.docx": "keep", "paper/refs.bib": "keep",
    "paper/sections/intro.tex": "keep", "paper/sections/old.tex": "remove",
  });
});

test("plan: a commented-out \\input does not count as used, and each .tex row carries its cleaned text", () => {
  const rows = AC.plan(project).rows;
  const old = rows.find((r) => r.path === "paper/sections/old.tex");
  assert.equal(old.reason, "Not reached from the main .tex");
  const main = rows.find((r) => r.path === "paper/main.tex");
  assert.ok(!main.cleaned.text.includes("sections/old"));
});

test("plan: figure or \\input paths built with macros keep every image or .tex file, and say so", () => {
  const p = AC.plan({
    "main.tex": f("\\documentclass{article}\\begin{document}\\includegraphics{\\figdir/a}\\input{\\secdir/b}\\end{document}"),
    "figs/a.pdf": bin(), "spare.png": bin(), "sec/b.tex": f("b"), "other.tex": f("o"),
  });
  assert.ok(p.rows.every((r) => r.action === "keep"), JSON.stringify(p.rows));
  assert.equal(p.notes.length, 2);
});

test("plan: with no \\documentclass, nothing is marked unused", () => {
  const p = AC.plan({ "a.tex": f("text"), "b.png": bin(), "a.log": bin() });
  assert.deepEqual(Object.fromEntries(p.rows.map((r) => [r.path, r.action])), { "a.log": "remove", "a.tex": "keep", "b.png": "keep" });
  assert.equal(p.notes.length, 1);
});

test("plan: \\import, \\subfile and upper-case extensions are followed", () => {
  const p = AC.plan({
    "main.tex": f("\\documentclass{article}\\begin{document}\\import{ch/}{one}\\subfile{two.tex}\\includegraphics{Fig}\\end{document}"),
    "ch/one.tex": f("1"), "two.tex": f("2"), "Fig.PNG": bin(),
  });
  assert.ok(p.rows.every((r) => r.action === "keep"), JSON.stringify(p.rows));
});

// ---------- the page ----------

const ld = JSON.parse(html.match(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/)[1]);
const node = (t) => ld["@graph"].find((n) => n["@type"] === t);

test("page: title, description and canonical", () => {
  assert.match(html, /<title>arXiv LaTeX Cleaner[^<]*<\/title>/);
  assert.match(html, /<link rel="canonical" href="https:\/\/purplelink\.llc\/tools\/arxiv-latex-cleaner\/">/);
  const desc = html.match(/<meta name="description" content="([^"]*)"/)[1];
  assert.ok(desc.length <= 160, desc.length);
  assert.equal(node("WebApplication").description, decode(desc));
});

test("page: every FAQ question and answer in the structured data is on the page, word for word", () => {
  const visible = [...html.matchAll(/<details><summary>([\s\S]*?)<\/summary><div class="faq-body">([\s\S]*?)<\/div><\/details>/g)]
    .map((m) => [stripTags(m[1]), stripTags(m[2])]);
  const data = node("FAQPage").mainEntity.map((q) => [q.name, q.acceptedAnswer.text]);
  assert.deepEqual(data, visible);
});

test("page: every HowTo step in the structured data is on the page", () => {
  const howto = html.match(/<section class="tool-howto">([\s\S]*?)<\/section>/)[1];
  const visible = [...howto.matchAll(/<li><strong>([\s\S]*?)\.<\/strong> ([\s\S]*?)<\/li>/g)].map((m) => [stripTags(m[1]), stripTags(m[2])]);
  assert.deepEqual(node("HowTo").step.map((s) => [s.name, s.text]), visible);
});

test("page: scripts are self-hosted and there are no inline styles or handlers", () => {
  for (const m of html.matchAll(/<script\b[^>]*\bsrc="([^"]+)"/g)) assert.match(m[1], /^\//, m[1]);
  // CI stamps asset URLs with ?v= before the tests run.
  assert.match(html, /<script src="\/assets\/vendor\/jszip\/jszip\.min\.js(\?v=[^"]*)?" defer><\/script>/);
  assert.doesNotMatch(html, /\sstyle="/);
  assert.doesNotMatch(html, /\son[a-z]+="/);
  const js = read(DIR + "arxiv-cleaner.js");
  assert.doesNotMatch(js, /innerHTML|insertAdjacentHTML|eval\(/);
  assert.match(js, /plTrack\("tool_use", "arxiv-latex-cleaner"\)|track\("tool_use", "arxiv-latex-cleaner"\)/);
});

test("page: every control the script looks up exists", () => {
  const js = read(DIR + "arxiv-cleaner.js");
  const ids = new Set([...js.matchAll(/\$\("([a-z0-9-]+)"\)/g)].map((m) => m[1]));
  for (const id of ids) assert.match(html, new RegExp(`id="${id}"`), id);
});

test("listings: sitemap, llms.txt and the tools index link the page", () => {
  assert.match(read("sitemap.xml"), /<loc>https:\/\/purplelink\.llc\/tools\/arxiv-latex-cleaner\/<\/loc>/);
  assert.match(read("llms.txt"), /arXiv LaTeX Cleaner: https:\/\/purplelink\.llc\/tools\/arxiv-latex-cleaner\//);
  assert.match(read("tools/index.html"), /href="\/tools\/arxiv-latex-cleaner\/"/);
});

// ---------- the plan keeps what it cannot trace ----------

const keepAll = (p) => p.rows.filter((r) => r.action === "remove").map((r) => r.path);

test("plan: a standalone figure's PDF is used by the paper, not compiled output", () => {
  const p = AC.plan({
    "main.tex": f("\\documentclass{article}\\begin{document}\\includegraphics{fig1}\\end{document}"),
    "fig1.tex": f("\\documentclass{standalone}\\begin{document}x\\end{document}"), "fig1.pdf": bin(), "main.pdf": bin(),
  });
  assert.deepEqual(keepAll(p), ["main.pdf"]);
});

test("plan: braceless \\input and double-brace figure names resolve", () => {
  const p = AC.plan({
    "main.tex": f("\\documentclass{article}\\begin{document}\n\\input intro\n\\input sections/two.tex\n\\includegraphics[width=\\textwidth]{{plot.v2}.png}\\end{document}"),
    "intro.tex": f("i"), "sections/two.tex": f("t"), "plot.v2.png": bin(), "spare.png": bin(),
  });
  assert.deepEqual(keepAll(p), ["spare.png"]);
});

test("plan: a main file below a README resolves its inputs from its own folder", () => {
  const p = AC.plan({
    "README.md": bin(), "paper/main.tex": f("\\documentclass{article}\\begin{document}\\input{intro}\\includegraphics{figs/a}\\end{document}"),
    "paper/intro.tex": f("i"), "paper/figs/a.pdf": bin(), "paper/figs/b.pdf": bin(),
  });
  assert.deepEqual(keepAll(p), ["paper/figs/b.pdf"]);
});

test("plan: \\graphicspath set in an included preamble applies to figures in the main file", () => {
  const p = AC.plan({
    "main.tex": f("\\documentclass{article}\\input{preamble}\\begin{document}\\includegraphics{a}\\end{document}"),
    "preamble.tex": f("\\graphicspath{{img/}}"), "img/a.png": bin(), "img/z.png": bin(),
  });
  assert.deepEqual(keepAll(p), ["img/z.png"]);
});

test("plan: figures inside a \\subimport resolve against that folder", () => {
  const p = AC.plan({
    "main.tex": f("\\documentclass{article}\\begin{document}\\subimport{ch/}{one}\\end{document}"),
    "ch/one.tex": f("\\includegraphics{pic}"), "ch/pic.png": bin(),
  });
  assert.deepEqual(keepAll(p), []);
});

test("plan: a figure used only by a class file, such as a logo, is kept", () => {
  const p = AC.plan({
    "main.tex": f("\\documentclass{journal}\\begin{document}x\\end{document}"),
    "journal.cls": f("\\newcommand\\logo{\\includegraphics{logo}}"), "logo.pdf": bin(), "old.pdf": bin(),
  });
  assert.deepEqual(keepAll(p), ["old.pdf"]);
});

test("plan: a path that does not resolve while a file of that name exists keeps every file of that kind", () => {
  const p = AC.plan({
    "main.tex": f("\\documentclass{article}\\begin{document}\\input{../elsewhere/intro}\\includegraphics{../x/a}\\end{document}"),
    "sub/intro.tex": f("i"), "sub/a.png": bin(), "other.tex": f("o"),
  });
  assert.deepEqual(keepAll(p), []);
  assert.equal(p.notes.filter((n) => /^Every/.test(n)).length, 2);
});

test("plan: a name from the TeX installation, such as glyphtounicode, does not stop the cleanup", () => {
  const p = AC.plan({
    "main.tex": f("\\documentclass{article}\\input{glyphtounicode}\\begin{document}\\includegraphics{example-image-a}\\end{document}"),
    "unused.tex": f("u"), "unused.png": bin(),
  });
  assert.deepEqual(keepAll(p), ["unused.png", "unused.tex"]);
});

test("plan: a text file that is not UTF-8 keeps every .tex file and figure, and goes in unchanged", () => {
  const p = AC.plan({
    "main.tex": f("\\documentclass{article}\\begin{document}\\input{latin}\\end{document}"),
    "latin.tex": { size: 10, unreadable: true }, "fig.png": bin(), "spare.tex": f("s"),
  });
  assert.deepEqual(keepAll(p), []);
  assert.equal(p.rows.find((r) => r.path === "latin.tex").cleaned, undefined);
  assert.match(p.notes.join(" "), /not UTF-8/);
  assert.equal(p.notes.length, 1, p.notes.join(" | "));
  assert.equal(p.rows.find((r) => r.path === "latin.tex").reason, "Not UTF-8: goes in unchanged");
});

test("plan: the anc folder is ancillary and stays, build files and all", () => {
  const p = AC.plan({
    "main.tex": f("\\documentclass{article}\\begin{document}x\\end{document}"),
    "anc/data.csv": bin(), "anc/plot.png": bin(), "anc/run.log": bin(),
  });
  assert.deepEqual(keepAll(p), []);
});

test("plan: a verbatim environment defined in the preamble is protected in every file", () => {
  const p = AC.plan({
    "main.tex": f("\\documentclass{article}\\lstnewenvironment{code}{}{}\\begin{document}\\input{body}\\end{document}"),
    "body.tex": f("\\begin{code}\nx % kept\n\\end{code}\n% gone"),
  });
  assert.equal(p.rows.find((r) => r.path === "body.tex").cleaned.text, "\\begin{code}\nx % kept\n\\end{code}");
  assert.deepEqual(p.verbatim, ["code"]);
});
