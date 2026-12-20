// Content for the "fix this LaTeX error" shorts. Every string is copied from the matching page under
// site/latex-errors/<slug>/ (minimal example, log excerpt, fix); check-latexfix.mjs asserts that against the HTML.
// log: the first lines of the page's log excerpt. mark: what to highlight in the log once it has been typed.
// stages: what the second panel shows over time (source file, then the corrected source or the build commands).
//   at: beat index whose narration start anchors the stage, plus `cue` (spoken word prefix) or `dt` seconds.
//   lines: "file" means the minimal example (`file`); `start` is the first line number shown.
// cps: typing speed for long excerpts. size16: code px in 16:9 when the panels would not fit at 36.
// derived: lines not quoted verbatim on the page (the example with the page's stated fix applied).
const SRC = "main.tex";

export const ERRORS = {
  "undefined-control-sequence": {
    name: "Undefined control sequence",
    log: [
      "! Undefined control sequence.",
      "l.3 The effect is \\textbf{large} and \\emhp",
      "                                          {robust} across samples.",
    ],
    mark: { line: 1, token: "\\emhp", beat: 1, cue: "command" },
    stages: [
      {
        title: SRC, gutter: true, beat: 1, dt: 0,
        lines: ["\\documentclass{article}", "\\begin{document}", "The effect is \\textbf{large} and \\emhp{robust} across samples.", "\\end{document}"],
        hi: { line: 2, token: "\\emhp", kind: "bad", beat: 1, cue: "command" },
      },
      {
        title: SRC, gutter: true, beat: 2, cue: "emph",
        lines: ["\\documentclass{article}", "\\begin{document}", "The effect is \\textbf{large} and \\emph{robust} across samples.", "\\end{document}"],
        hi: { line: 2, token: "\\emph", kind: "good" },
      },
    ],
    // The page states the fix in prose ("\\emhp, a typo for \\emph"); the corrected line is the example with that one change.
    derived: ["The effect is \\textbf{large} and \\emph{robust} across samples."],
    ok: { head: "Compiles", sub: "No errors in the log." },
  },
  "missing-dollar-inserted": {
    name: "Missing $ inserted",
    log: [
      "! Missing $ inserted.",
      "<inserted text>",
      "                $",
      "l.3 The results are saved in output_",
      "                                    final.csv for each run.",
    ],
    mark: { line: 3, token: "_", last: true, beat: 1, cue: "underscore" },
    stages: [
      {
        title: SRC, gutter: true, beat: 1, dt: 0,
        lines: ["\\documentclass{article}", "\\begin{document}", "The results are saved in output_final.csv for each run.", "\\end{document}"],
        hi: { line: 2, token: "output_final.csv", kind: "bad", beat: 1, cue: "underscore" },
      },
      {
        title: SRC, gutter: true, beat: 2, cue: "backslash",
        lines: ["\\documentclass{article}", "\\begin{document}", "The results are saved in output\\_final.csv for each run.", "\\end{document}"],
        hi: { line: 2, token: "output\\_final.csv", kind: "good" },
      },
    ],
    ok: { head: "Compiles", sub: "No errors in the log." },
  },
  "citation-undefined": {
    name: "Citation undefined",
    warning: true,
    log: ["LaTeX Warning: Citation `smith2024' on page 1 undefined on input line 3.", "No file main.bbl."],
    mark: { line: 1, token: "No file main.bbl.", beat: 1, cue: "clue" },
    stages: [
      {
        title: SRC, gutter: true, beat: 1, dt: 0,
        lines: ["\\documentclass{article}", "\\begin{document}", "Earlier work \\cite{smith2024} found the same pattern.", "\\bibliographystyle{plain}", "\\bibliography{refs}", "\\end{document}"],
        hi: { line: 2, token: "\\cite{smith2024}", kind: "note", beat: 1, dt: 0.5 },
      },
      {
        title: "Terminal", gutter: false, beat: 1, cue: "bibtex", lead: 0.5,
        label: "Before",
        lines: ["pdflatex main"],
        hi: { line: 0, token: "pdflatex main", kind: "bad" },
      },
      {
        title: "Terminal", gutter: false, beat: 2, dt: 0.3,
        label: "After",
        lines: ["pdflatex main && bibtex main", "pdflatex main && pdflatex main"],
        hi: { line: 0, token: "bibtex main", kind: "good", alsoLine: 1 },
      },
    ],
    ok: { head: "Compiles", sub: "No undefined references." },
  },
  "environment-undefined": {
    name: "Environment theorem undefined",
    cps: 60,
    size16: 34,
    file: ["\\documentclass{article}", "\\begin{document}", "\\begin{theorem}", "Every bounded sequence has a convergent subsequence.", "\\end{theorem}", "\\end{document}"],
    log: [
      "! LaTeX Error: Environment theorem undefined.",
      "See the LaTeX manual or LaTeX Companion for explanation.",
      "Type  H <return>  for immediate help.",
      " ...",
      "l.3 \\begin{theorem}",
    ],
    mark: { line: 4, token: "\\begin{theorem}", beat: 1, cue: "line" },
    stages: [
      { title: SRC, gutter: true, beat: 1, dt: 0, lines: "file", hi: { line: 2, token: "\\begin{theorem}", kind: "bad", beat: 1, cue: "begin" } },
      { title: SRC, gutter: false, beat: 2, cue: "declare", label: "After", lines: ["\\newtheorem{theorem}{Theorem} % in the preamble", "\\begin{theorem}"], hi: { line: 0, token: "\\newtheorem{theorem}{Theorem}", kind: "good" } },
    ],
    // The page gives the fix in prose ("declared with \\newtheorem in the preamble") and shows the lemma case in code.
    derived: ["\\newtheorem{theorem}{Theorem} % in the preamble"],
    ok: { head: "Compiles", sub: "No errors in the log." },
  },
  "extra-alignment-tab": {
    name: "Extra alignment tab has been changed to \\cr",
    size16: 34,
    file: ["\\documentclass{article}", "\\begin{document}", "\\begin{tabular}{ll}", "Model & Accuracy & F1 \\\\", "Baseline & 0.81 & 0.77 \\\\", "\\end{tabular}", "\\end{document}"],
    log: ["! Extra alignment tab has been changed to \\cr.", "<recently read> \\endtemplate", "l.4 Model & Accuracy &", "                       F1 \\\\"],
    mark: { line: 2, token: "&", last: true, beat: 1, cue: "ampersand" },
    stages: [
      { title: SRC, gutter: true, beat: 1, dt: 0, lines: "file", hi: { line: 3, token: "&", last: true, kind: "bad", beat: 1, cue: "three" } },
      { title: SRC, gutter: true, beat: 2, cue: "add", lines: ["\\documentclass{article}", "\\begin{document}", "\\begin{tabular}{lll}", "Model & Accuracy & F1 \\\\", "Baseline & 0.81 & 0.77 \\\\", "\\end{tabular}", "\\end{document}"], hi: { line: 2, token: "{lll}", kind: "good" } },
    ],
    ok: { head: "Compiles", sub: "No errors in the log." },
  },
  "file-not-found": {
    name: "File `graphicsx.sty' not found",
    file: ["\\documentclass{article}", "\\usepackage{graphicsx}", "\\begin{document}", "A figure goes here.", "\\end{document}"],
    log: ["! LaTeX Error: File `graphicsx.sty' not found.", "Type X to quit or <RETURN> to proceed,", "or enter new name. (Default extension: sty)", "Enter file name:", "! Emergency stop."],
    mark: { line: 0, token: "graphicsx.sty", beat: 1, cue: "names" },
    stages: [
      { title: SRC, gutter: true, beat: 1, dt: 0, lines: "file", hi: { line: 1, token: "graphicsx", kind: "bad", beat: 1, cue: "typo" } },
      { title: SRC, gutter: true, beat: 2, cue: "fix", lines: ["\\documentclass{article}", "\\usepackage{graphicx}", "\\begin{document}", "A figure goes here.", "\\end{document}"], hi: { line: 1, token: "graphicx", kind: "good" } },
    ],
    ok: { head: "Compiles", sub: "No errors in the log." },
  },
  "misplaced-alignment-tab": {
    name: "Misplaced alignment tab character &",
    file: ["\\documentclass{article}", "\\begin{document}", "This follows Smith & Jones (2024).", "\\end{document}"],
    log: ["! Misplaced alignment tab character &.", "l.3 This follows Smith &", "                         Jones (2024)."],
    mark: { line: 1, token: "&", last: true, beat: 1, cue: "ampersand" },
    stages: [
      { title: SRC, gutter: true, beat: 1, dt: 0, lines: "file", hi: { line: 2, token: "&", kind: "bad", beat: 1, cue: "outside" } },
      { title: SRC, gutter: true, beat: 2, cue: "type", lines: ["\\documentclass{article}", "\\begin{document}", "This follows Smith \\& Jones (2024).", "\\end{document}"], hi: { line: 2, token: "\\&", kind: "good" } },
    ],
    // The page states the fix as "type \\&"; the corrected line is the example with that one change.
    derived: ["This follows Smith \\& Jones (2024)."],
    ok: { head: "Compiles", sub: "No errors in the log." },
  },
  "missing-begin-document": {
    name: "Missing \\begin{document}",
    file: ["\\documentclass{article}", "\\usepackage{amsmath}", "Draft of the introduction.", "\\begin{document}", "Body text.", "\\end{document}"],
    log: ["! LaTeX Error: Missing \\begin{document}.", " ...", "l.3 D", "     raft of the introduction."],
    mark: { line: 2, token: "D", last: true, beat: 1, cue: "d" },
    stages: [
      { title: SRC, gutter: true, beat: 1, dt: 0, lines: "file", hi: { line: 2, token: "Draft of the introduction.", kind: "bad", beat: 1, cue: "text" } },
      { title: SRC, gutter: true, beat: 2, cue: "comment", lines: ["\\documentclass{article}", "\\usepackage{amsmath}", "% Draft of the introduction.", "\\begin{document}", "Body text.", "\\end{document}"], hi: { line: 2, token: "% Draft of the introduction.", kind: "good" } },
    ],
    ok: { head: "Compiles", sub: "No errors in the log." },
  },
  "overfull-hbox": {
    name: "Overfull \\hbox",
    warning: true,
    cps: 95,
    file: ["\\documentclass{article}", "\\begin{document}", "The replication files are available from the project repository at", "\\texttt{https://example.org/research/replication-archive/2026/final-dataset-v2.tar.gz}", "for anyone who wants to rerun the analysis.", "\\end{document}"],
    log: [
      "Overfull \\hbox (345.63582pt too wide) in paragraph at lines 3--6",
      "[]\\OT1/cmr/m/n/10 The repli-ca-tion files are avail-able from the project repos-i-tory at \\OT1/cmtt/m/n/10 https://example.org/research/replication-archive/2026/final-dataset-v2.tar.gz",
      " []",
    ],
    mark: { line: 0, token: "345.63582pt too wide", beat: 1, cue: "345" },
    stages: [
      { title: SRC, gutter: true, start: 3, beat: 1, dt: 0, lines: ["The replication files are available from the project repository at", "\\texttt{https://example.org/research/replication-archive/2026/final-dataset-v2.tar.gz}", "for anyone who wants to rerun the analysis."], hi: { line: 1, token: "\\texttt{https://example.org/research/replication-archive/2026/final-dataset-v2.tar.gz}", kind: "note", beat: 1, cue: "text" } },
      { title: SRC, gutter: false, beat: 2, cue: "load", label: "After", lines: ["\\usepackage{xurl} % in the preamble", "\\url{https://example.org/research/replication-archive/2026/final-dataset-v2.tar.gz}"], hi: { line: 0, token: "\\usepackage{xurl}", kind: "good", alsoLine: 1 } },
    ],
    ok: { head: "Compiles", sub: "No overfull boxes." },
  },
  "paragraph-ended-before-complete": {
    name: "Paragraph ended before \\label was complete",
    size16: 32,
    file: ["\\documentclass{article}", "\\begin{document}", "\\section{Methods}\\label{sec:methods", "", "We use two samples.", "\\end{document}"],
    log: ["Runaway argument?", "{sec:methods", "! Paragraph ended before \\label was complete.", "<to be read again>", "                   \\par", "l.4"],
    mark: { line: 1, token: "{sec:methods", beat: 1, cue: "collected" },
    stages: [
      { title: SRC, gutter: true, beat: 1, dt: 0, lines: "file", hi: { line: 2, token: "\\label{sec:methods", kind: "bad", beat: 1, cue: "brace" } },
      { title: SRC, gutter: true, beat: 2, cue: "close", lines: ["\\documentclass{article}", "\\begin{document}", "\\section{Methods}\\label{sec:methods}", "", "We use two samples.", "\\end{document}"], hi: { line: 2, token: "\\label{sec:methods}", kind: "good" } },
    ],
    ok: { head: "Compiles", sub: "No errors in the log." },
  },
  "runaway-argument": {
    name: "Runaway argument",
    cps: 70,
    size16: 32,
    file: ["\\documentclass{article}", "\\begin{document}", "\\section{Related work", "", "Prior studies report mixed results.", "\\end{document}"],
    log: ["Runaway argument?", "{Related work \\par Prior studies report mixed results. \\end {document\\ETC.", "! File ended while scanning use of \\@xdblarg.", "<inserted text>", "                \\par", "<*> main.tex"],
    mark: { line: 1, token: "{Related work", beat: 1, cue: "swallowed" },
    stages: [
      { title: SRC, gutter: true, beat: 1, dt: 0, lines: "file", hi: { line: 2, token: "\\section{Related work", kind: "bad", beat: 1, cue: "never" } },
      { title: SRC, gutter: true, beat: 2, cue: "close", lines: ["\\documentclass{article}", "\\begin{document}", "\\section{Related work}", "", "Prior studies report mixed results.", "\\end{document}"], hi: { line: 2, token: "\\section{Related work}", kind: "good" } },
    ],
    // The page states the fix in prose ("a closing brace is missing"); the corrected line is the example with the brace added.
    derived: ["\\section{Related work}"],
    ok: { head: "Compiles", sub: "No errors in the log." },
  },
  "too-many-closing-braces": {
    name: "Too many }'s",
    file: ["\\documentclass{article}", "\\begin{document}", "The term \\emph{endogeneity}} is defined in Section 2.", "\\end{document}"],
    log: ["! Too many }'s.", "<recently read> }", "l.3 The term \\emph{endogeneity}}", "                                 is defined in Section 2.", "You've closed more groups than you opened."],
    mark: { line: 2, token: "}", last: true, beat: 1, cue: "second" },
    stages: [
      { title: SRC, gutter: true, beat: 1, dt: 0, lines: "file", hi: { line: 2, token: "\\emph{endogeneity}}", kind: "bad", beat: 1, cue: "partner" } },
      { title: SRC, gutter: true, beat: 2, cue: "delete", lines: ["\\documentclass{article}", "\\begin{document}", "The term \\emph{endogeneity} is defined in Section 2.", "\\end{document}"], hi: { line: 2, token: "\\emph{endogeneity}", kind: "good" } },
    ],
    // The page's fix removes the extra brace; the corrected line is the example with that one change.
    derived: ["The term \\emph{endogeneity} is defined in Section 2."],
    ok: { head: "Compiles", sub: "No errors in the log." },
  },

  // ---- The five causes on /latex-errors/file-not-found/, for the long tutorial (src/LatexLong.jsx). `page` names the
  // page every line is checked against. The first cause cannot be reproduced locally (the full TeX Live installed
  // here ships cleveref), so verify-latexfix.mjs skips it and says why.
  "file-not-found-package": {
    page: "file-not-found",
    noVerify: "cleveref ships with the full TeX Live installed here; the message needs a small distribution such as TinyTeX or BasicTeX",
    name: "File `cleveref.sty' not found",
    file: ["\\documentclass{article}", "\\usepackage{cleveref}", "\\begin{document}", "A figure goes here.", "\\end{document}"],
    log: ["! LaTeX Error: File `cleveref.sty' not found.", "Type X to quit or <RETURN> to proceed,", "or enter new name. (Default extension: sty)", "Enter file name:", "! Emergency stop."],
    mark: { line: 0, token: "cleveref.sty", beat: 1, cue: "names" },
    stages: [
      { title: SRC, gutter: true, beat: 1, dt: 0, lines: "file", hi: { line: 1, token: "cleveref", kind: "bad", beat: 1, cue: "cleveref" } },
      { title: "terminal", gutter: false, beat: 2, cue: "install", lines: ["tlmgr install cleveref", "pdflatex main.tex"], hi: { line: 0, token: "tlmgr install cleveref", kind: "good" } },
    ],
    // The page's log shows this line as a comment ("% ! LaTeX Error: ..."); the real log line is the same text.
    derived: ["! LaTeX Error: File `cleveref.sty' not found."],
    ok: { head: "Compiles", sub: "No errors in the log." },
  },
  "file-not-found-template": {
    page: "file-not-found",
    name: "File `neurips_2026.sty' not found",
    file: ["\\documentclass{article}", "\\usepackage{neurips_2026}", "\\begin{document}", "A figure goes here.", "\\end{document}"],
    log: ["! LaTeX Error: File `neurips_2026.sty' not found.", "Type X to quit or <RETURN> to proceed,", "or enter new name. (Default extension: sty)", "Enter file name:", "! Emergency stop."],
    mark: { line: 0, token: "neurips_2026.sty", beat: 1, cue: "names" },
    stages: [
      { title: SRC, gutter: true, beat: 1, dt: 0, lines: "file", hi: { line: 1, token: "neurips_2026", kind: "bad", beat: 1, cue: "neurips" } },
      { title: SRC, gutter: true, beat: 2, cue: "copy", lines: ["% neurips_2026.sty copied next to main.tex", "\\usepackage{neurips_2026}"], hi: { line: 0, token: "copied next to main.tex", kind: "good" } },
    ],
    derived: ["! LaTeX Error: File `neurips_2026.sty' not found."],
    ok: { head: "Compiles", sub: "No errors in the log." },
  },
  "file-not-found-class": {
    page: "file-not-found",
    name: "File `artcle.cls' not found",
    file: ["\\documentclass{artcle}", "\\begin{document}", "A figure goes here.", "\\end{document}"],
    log: ["! LaTeX Error: File `artcle.cls' not found.", "Type X to quit or <RETURN> to proceed,", "or enter new name. (Default extension: cls)", "Enter file name:", "! Emergency stop."],
    mark: { line: 0, token: "artcle.cls", beat: 1, cue: "same" },
    stages: [
      { title: SRC, gutter: true, beat: 1, dt: 0, lines: "file", hi: { line: 0, token: "artcle", kind: "bad", beat: 1, cue: "misspelled" } },
      { title: SRC, gutter: true, beat: 2, cue: "fix", lines: ["\\documentclass{article}", "\\begin{document}", "A figure goes here.", "\\end{document}"], hi: { line: 0, token: "article", kind: "good" } },
    ],
    // Same message as the .sty case with the extension swapped; the page states "the same message with a .cls extension".
    derived: ["! LaTeX Error: File `artcle.cls' not found.", "or enter new name. (Default extension: cls)"],
    ok: { head: "Compiles", sub: "No errors in the log." },
  },
  "file-not-found-input": {
    page: "file-not-found",
    name: "File `sections/introduction.tex' not found",
    file: ["\\documentclass{article}", "\\begin{document}", "\\input{sections/introduction}", "\\end{document}"],
    log: ["! LaTeX Error: File `sections/introduction.tex' not found.", "Type X to quit or <RETURN> to proceed,", "or enter new name. (Default extension: tex)", "Enter file name:", "! Emergency stop."],
    mark: { line: 0, token: "sections/introduction.tex", beat: 1, cue: "extension" },
    stages: [
      { title: SRC, gutter: true, beat: 1, dt: 0, lines: ["\\input{sections/introduction}", "% the file on disk is sections/intro.tex"], hi: { line: 0, token: "introduction", kind: "bad", beat: 1, cue: "path" } },
      { title: SRC, gutter: true, beat: 2, cue: "name", lines: ["\\input{sections/intro}"], hi: { line: 0, token: "intro", kind: "good" } },
    ],
    derived: ["! LaTeX Error: File `sections/introduction.tex' not found.", "or enter new name. (Default extension: tex)"],
    ok: { head: "Compiles", sub: "No errors in the log." },
  },

  // ---- The five causes on /latex-errors/missing-dollar-inserted/, for a long tutorial. Cause 1 is the entry above
  // (the 24-second Short). Causes 2 to 5 use the page's Before/After lines; their log lines are not quoted on the page,
  // so they sit in `derived`, copied from real pdfLaTeX runs (TeX Live 2026, 2026-12-13, video/latexfix-long/missing-dollar/).
  // The Before file gives "! Missing $ inserted." and the After file compiles clean in every case.
  "missing-dollar-math-command": {
    page: "missing-dollar-inserted",
    name: "Missing $ inserted (math command)",
    file: ["\\documentclass{article}", "\\begin{document}", "The coefficient \\beta is positive.", "\\end{document}"],
    log: ["! Missing $ inserted.", "<inserted text>", "                $", "l.3 The coefficient \\beta", "                          is positive."],
    mark: { line: 3, token: "\\beta", last: true, beat: 1, cue: "beta" },
    stages: [
      { title: SRC, gutter: true, beat: 1, dt: 0, lines: "file", hi: { line: 2, token: "\\beta", kind: "bad", beat: 1, cue: "beta" } },
      { title: SRC, gutter: true, beat: 2, cue: "wrap", lines: ["\\documentclass{article}", "\\begin{document}", "The coefficient $\\beta$ is positive.", "\\end{document}"], hi: { line: 2, token: "$\\beta$", kind: "good" } },
    ],
    derived: ["The coefficient $\\beta$ is positive.", "l.3 The coefficient \\beta", "                          is positive."],
    ok: { head: "Compiles", sub: "No errors in the log." },
  },
  "missing-dollar-caret": {
    page: "missing-dollar-inserted",
    name: "Missing $ inserted (caret)",
    file: ["\\documentclass{article}", "\\begin{document}", "The plot covers 20 m^2 of floor area.", "\\end{document}"],
    log: ["! Missing $ inserted.", "<inserted text>", "                $", "l.3 The plot covers 20 m^", "                         2 of floor area."],
    mark: { line: 3, token: "^", last: true, beat: 1, cue: "caret" },
    stages: [
      { title: SRC, gutter: true, beat: 1, dt: 0, lines: "file", hi: { line: 2, token: "m^2", kind: "bad", beat: 1, cue: "caret" } },
      { title: SRC, gutter: true, beat: 2, cue: "exponent", lines: ["\\documentclass{article}", "\\begin{document}", "The plot covers 20 m$^2$ of floor area.", "\\end{document}"], hi: { line: 2, token: "m$^2$", kind: "good" } },
    ],
    derived: ["The plot covers 20 m$^2$ of floor area.", "l.3 The plot covers 20 m^", "                         2 of floor area."],
    ok: { head: "Compiles", sub: "No errors in the log." },
  },
  "missing-dollar-currency": {
    page: "missing-dollar-inserted",
    name: "Missing $ inserted (currency dollar)",
    file: ["\\documentclass{article}", "\\begin{document}", "The fee is $20 per submission.", "\\end{document}"],
    log: ["! Missing $ inserted.", "<inserted text>", "                $", "l.4 \\end{document}"],
    mark: { line: 3, token: "\\end{document}", beat: 1, cue: "document" },
    stages: [
      { title: SRC, gutter: true, beat: 1, dt: 0, lines: "file", hi: { line: 2, token: "$20", kind: "bad", beat: 1, cue: "lone" } },
      { title: SRC, gutter: true, beat: 2, cue: "backslash", lines: ["\\documentclass{article}", "\\begin{document}", "The fee is \\$20 per submission.", "\\end{document}"], hi: { line: 2, token: "\\$20", kind: "good" } },
    ],
    derived: ["The fee is \\$20 per submission.", "l.4 \\end{document}"],
    ok: { head: "Compiles", sub: "No errors in the log." },
  },
  "missing-dollar-blank-line": {
    page: "missing-dollar-inserted",
    name: "Missing $ inserted (blank line in a formula)",
    file: ["\\documentclass{article}", "\\begin{document}", "\\[ y = \\alpha + \\beta x", "", "+ \\varepsilon \\]", "\\end{document}"],
    log: ["! Missing $ inserted.", "<inserted text>", "                $", "l.4"],
    mark: { line: 3, token: "l.4", beat: 1, cue: "blank" },
    stages: [
      { title: SRC, gutter: true, beat: 1, dt: 0, lines: "file", hi: { line: 2, token: "\\[", kind: "bad", beat: 1, cue: "blank" } },
      { title: SRC, gutter: true, beat: 2, cue: "remove", lines: ["\\[ y = \\alpha + \\beta x", "+ \\varepsilon \\]"], hi: { line: 0, token: "\\[ y = \\alpha + \\beta x", kind: "good" } },
    ],
    // The page states the fix as removing the blank line; the real log shows the break on the empty source line.
    derived: ["l.4"],
    ok: { head: "Compiles", sub: "No errors in the log." },
  },

  // ---- The five causes on /latex-errors/tex-capacity-exceeded/, for a long tutorial. Each log excerpt was recorded from
  // a real pdfLaTeX run (TeX Live 2026, 2026-12-14, video/latexfix-long/tex-capacity/): the Before file gives the capacity
  // error shown, the After file compiles clean. The log lines the page does not quote sit in `derived`.
  "tex-capacity-self-redefinition": {
    page: "tex-capacity-exceeded",
    name: "TeX capacity exceeded (input stack)",
    file: ["\\documentclass{article}", "\\newcommand{\\term}{effect size}", "\\renewcommand{\\term}{\\term\\ (ES)}", "\\begin{document}", "The \\term{} is large.", "\\end{document}"],
    log: ["! TeX capacity exceeded, sorry [input stack size=10000].", "\\term ->\\term", "              \\ (ES)", "l.5 The \\term", "             {} is large."],
    mark: { line: 0, token: "input stack size=10000", beat: 1, cue: "stack" },
    stages: [
      { title: SRC, gutter: true, beat: 1, dt: 0, lines: "file", hi: { line: 2, token: "{\\term\\ (ES)}", kind: "bad", beat: 1, cue: "itself" } },
      { title: SRC, gutter: true, beat: 2, cue: "copy", lines: ["\\newcommand{\\term}{effect size}", "\\NewCommandCopy{\\oldterm}{\\term}", "\\renewcommand{\\term}{\\oldterm\\ (ES)}"], hi: { line: 2, token: "\\oldterm", kind: "good" } },
    ],
    derived: ["\\term ->\\term", "l.5 The \\term"],
    ok: { head: "Compiles", sub: "No errors in the log." },
  },
  "tex-capacity-group-levels": {
    page: "tex-capacity-exceeded",
    name: "TeX capacity exceeded (grouping levels)",
    size16: 30, // the internal command's log line is long and wraps at the default size, which clips the panels
    file: ["\\documentclass{article}", "\\newcommand{\\term}{effect size}", "\\renewcommand{\\term}{\\textit{\\term}}", "\\begin{document}", "The \\term{} is large.", "\\end{document}"],
    log: ["! TeX capacity exceeded, sorry [grouping levels=255].", "\\maybe@load@fontshape ->\\begingroup", "                                    \\let \\typeout \\@font@info \\try@load@font...", "l.5 The \\term", "             {} is large."],
    mark: { line: 1, token: "\\maybe@load@fontshape", beat: 1, cue: "internal" },
    stages: [
      { title: SRC, gutter: true, beat: 1, dt: 0, lines: "file", hi: { line: 2, token: "\\textit{\\term}", kind: "bad", beat: 1, cue: "group" } },
      { title: SRC, gutter: true, beat: 2, cue: "copy", lines: ["\\NewCommandCopy{\\oldterm}{\\term}", "\\renewcommand{\\term}{\\textit{\\oldterm}}"], hi: { line: 1, token: "\\oldterm", kind: "good" } },
    ],
    derived: ["! TeX capacity exceeded, sorry [grouping levels=255].", "\\maybe@load@fontshape ->\\begingroup", "                                    \\let \\typeout \\@font@info \\try@load@font...", "l.5 The \\term", "             {} is large."],
    ok: { head: "Compiles", sub: "No errors in the log." },
  },
  "tex-capacity-loop": {
    page: "tex-capacity-exceeded",
    name: "TeX capacity exceeded (number of strings)",
    // the page's loop line needs plain TeX's \loop, \repeat and a counter; the full file defines them, the screen shows the loop line
    file: ["\\documentclass{article}", "\\newcount\\n", "\\def\\loop#1\\repeat{\\def\\body{#1}\\iterate}", "\\def\\iterate{\\body\\let\\next\\iterate\\else\\let\\next\\relax\\fi\\next}", "\\let\\repeat=\\fi", "\\begin{document}", "\\loop\\advance\\n by 1 \\expandafter\\def\\csname item\\the\\n\\endcsname{x}\\ifnum\\n<2000000 \\repeat", "Done.", "\\end{document}"],
    log: ["! TeX capacity exceeded, sorry [number of strings=468979].", "\\body ...fter \\def \\csname item\\the \\n \\endcsname", "                                                  {x}\\ifnum \\n <2000000", "l.7 ...\\the\\n\\endcsname{x}\\ifnum\\n<2000000 \\repeat"],
    mark: { line: 0, token: "number of strings", beat: 1, cue: "strings" },
    stages: [
      { title: SRC, gutter: true, beat: 1, dt: 0, lines: ["\\loop\\advance\\n by 1 \\expandafter\\def\\csname item\\the\\n\\endcsname{x}\\ifnum\\n<2000000 \\repeat"], hi: { line: 0, token: "\\ifnum\\n<2000000", kind: "bad", beat: 1, cue: "name" } },
      { title: SRC, gutter: true, beat: 2, cue: "stop", lines: ["\\loop\\advance\\n by 1 \\expandafter\\def\\csname item\\the\\n\\endcsname{x}\\ifnum\\n<200 \\repeat"], hi: { line: 0, token: "\\ifnum\\n<200", kind: "good" } },
    ],
    derived: ["! TeX capacity exceeded, sorry [number of strings=468979].", "\\body ...fter \\def \\csname item\\the \\n \\endcsname", "                                                  {x}\\ifnum \\n <2000000", "l.7 ...\\the\\n\\endcsname{x}\\ifnum\\n<2000000 \\repeat"],
    ok: { head: "Compiles", sub: "No errors in the log." },
  },
  "tex-capacity-growing-macro": {
    page: "tex-capacity-exceeded",
    name: "TeX capacity exceeded (main memory)",
    file: ["\\documentclass{article}", "\\def\\a{x\\a}", "\\edef\\b{\\a}", "\\begin{document}", "Done.", "\\end{document}"],
    log: ["! TeX capacity exceeded, sorry [main memory size=5000000].", "\\a ->x", "      \\a", "l.3 \\edef\\b{\\a", "              }"],
    mark: { line: 0, token: "main memory size", beat: 1, cue: "memory" },
    stages: [
      { title: SRC, gutter: true, beat: 1, dt: 0, lines: "file", hi: { line: 1, token: "x\\a", kind: "bad", beat: 1, cue: "adds" } },
      { title: SRC, gutter: true, beat: 2, cue: "stop", lines: ["\\def\\a{x}", "\\edef\\b{\\a}"], hi: { line: 0, token: "\\def\\a{x}", kind: "good" } },
    ],
    derived: ["! TeX capacity exceeded, sorry [main memory size=5000000].", "Done.", "\\a ->x", "      \\a", "l.3 \\edef\\b{\\a", "              }"],
    ok: { head: "Compiles", sub: "No errors in the log." },
  },
  "tex-capacity-big-plot": {
    page: "tex-capacity-exceeded",
    name: "TeX capacity exceeded (a very large plot)",
    file: ["\\documentclass{article}", "\\usepackage{pgfplots}", "\\pgfplotsset{compat=1.18}", "\\begin{document}", "\\begin{tikzpicture}", "\\begin{axis}", "\\addplot[samples=200000, domain=0:100] {sin(deg(x))};", "\\end{axis}", "\\end{tikzpicture}", "\\end{document}"],
    log: ["! TeX capacity exceeded, sorry [main memory size=5000000].", "\\pgfplotsapplistXXpushback@smallbufoverfl ...toka", "l.7 ...amples=200000, domain=0:100] {sin(deg(x))};"],
    mark: { line: 0, token: "main memory size", beat: 1, cue: "memory" },
    stages: [
      { title: SRC, gutter: true, beat: 1, dt: 0, lines: ["\\addplot[samples=200000, domain=0:100] {sin(deg(x))};"], hi: { line: 0, token: "samples=200000", kind: "bad", beat: 1, cue: "points" } },
      { title: SRC, gutter: true, beat: 2, cue: "fewer", lines: ["\\addplot[samples=2000, domain=0:100] {sin(deg(x))};"], hi: { line: 0, token: "samples=2000", kind: "good" } },
    ],
    derived: ["! TeX capacity exceeded, sorry [main memory size=5000000].", "\\pgfplotsapplistXXpushback@smallbufoverfl ...toka", "l.7 ...amples=200000, domain=0:100] {sin(deg(x))};"],
    ok: { head: "Compiles", sub: "No errors in the log." },
  },

  // ---- The four causes on /latex-errors/overfull-hbox/, for a long tutorial. Cause 1 is the Short's entry above (aliased
  // below). Causes 2 to 4 were recorded from real pdfLaTeX runs (TeX Live 2026, 2026-12-14, video/latexfix-long/overfull-hbox/):
  // each Before file gives the warning shown, each After file is clean of overfull boxes (a mild Underfull can remain).
  "overfull-hbox-table": {
    page: "overfull-hbox",
    name: "Overfull \\hbox (a wide table)",
    warning: true,
    cps: 95,
    file: ["\\documentclass{article}", "\\begin{document}", "\\begin{tabular}{lll}", "Baseline & Wikipedia and newswire articles collected before 2020 & Reported by the original authors on the public test split \\\\", "\\end{tabular}", "\\end{document}"],
    log: ["Overfull \\hbox (224.8343pt too wide) in paragraph at lines 3--6", "[][]", " []"],
    mark: { line: 0, token: "224.8343pt too wide", beat: 1, cue: "224" },
    stages: [
      { title: SRC, gutter: true, start: 3, beat: 1, dt: 0, lines: ["\\begin{tabular}{lll}", "Baseline & Wikipedia and newswire articles collected before 2020 & Reported by the original authors on the public test split \\\\"], hi: { line: 0, token: "{lll}", kind: "note", beat: 1, cue: "columns" } },
      { title: SRC, gutter: false, beat: 2, cue: "fixed", label: "After", lines: ["\\begin{tabular}{lp{4cm}p{4.5cm}}", "Baseline & Wikipedia and newswire articles collected before 2020 & Reported by the original authors on the public test split \\\\"], hi: { line: 0, token: "p{4cm}p{4.5cm}", kind: "good" } },
    ],
    derived: ["Overfull \\hbox (224.8343pt too wide) in paragraph at lines 3--6", "[][]", " []"],
    ok: { head: "Compiles", sub: "No overfull boxes." },
  },
  "overfull-hbox-figure": {
    page: "overfull-hbox",
    noVerify: "the example includes wide-chart.pdf, an image file the verifier does not write; the run was recorded by hand with that file beside the source",
    name: "Overfull \\hbox (a wide figure)",
    warning: true,
    cps: 95,
    file: ["\\documentclass{article}", "\\usepackage{graphicx}", "\\begin{document}", "\\begin{figure}", "\\centering", "\\includegraphics{wide-chart.pdf}", "\\end{figure}", "\\end{document}"],
    log: ["Overfull \\hbox (394.76996pt too wide) in paragraph at lines 6--7", "[][]", " []"],
    mark: { line: 0, token: "394.76996pt too wide", beat: 1, cue: "394" },
    stages: [
      { title: SRC, gutter: true, start: 4, beat: 1, dt: 0, lines: ["\\begin{figure}", "\\centering", "\\includegraphics{wide-chart.pdf}", "\\end{figure}"], hi: { line: 2, token: "\\includegraphics{wide-chart.pdf}", kind: "note", beat: 1, cue: "natural" } },
      { title: SRC, gutter: false, beat: 2, cue: "scale", label: "After", lines: ["\\begin{figure}", "\\centering", "\\includegraphics[width=\\linewidth]{wide-chart.pdf}", "\\end{figure}"], hi: { line: 2, token: "[width=\\linewidth]", kind: "good" } },
    ],
    derived: ["Overfull \\hbox (394.76996pt too wide) in paragraph at lines 6--7", "[][]", " []"],
    ok: { head: "Compiles", sub: "No overfull boxes." },
  },
  "overfull-hbox-word": {
    page: "overfull-hbox",
    name: "Overfull \\hbox (a word that cannot be hyphenated)",
    warning: true,
    cps: 95,
    size16: 30,
    file: ["\\documentclass{article}", "\\begin{document}", "We split the sample by firm and pass each fold to the function", "\\texttt{StratifiedGroupKFoldCrossValidator} before fitting the model.", "\\end{document}"],
    log: ["Overfull \\hbox (111.24887pt too wide) in paragraph at lines 3--5", "[]\\OT1/cmr/m/n/10 We split the sam-ple by firm and pass each fold to the func-tion \\OT1/cmtt/m/n/10 StratifiedGroupKFoldCrossValidator", " []"],
    mark: { line: 0, token: "111.24887pt too wide", beat: 1, cue: "111" },
    stages: [
      { title: SRC, gutter: true, start: 3, beat: 1, dt: 0, lines: "file", hi: { line: 3, token: "\\texttt{StratifiedGroupKFoldCrossValidator}", kind: "note", beat: 1, cue: "texttt" } },
      { title: SRC, gutter: false, beat: 2, cue: "emergency", label: "After", lines: ["\\emergencystretch=3em % in the preamble", "\\texttt{StratifiedGroupKFoldCrossValidator} before fitting the model."], hi: { line: 0, token: "\\emergencystretch=3em", kind: "good" } },
    ],
    derived: ["Overfull \\hbox (111.24887pt too wide) in paragraph at lines 3--5", "[]\\OT1/cmr/m/n/10 We split the sam-ple by firm and pass each fold to the func-tion \\OT1/cmtt/m/n/10 StratifiedGroupKFoldCrossValidator", " []"],
    ok: { head: "Compiles", sub: "No overfull boxes." },
  },
  "unicode-character-symbol": {
    page: "unicode-character",
    name: "Unicode character not set up (a symbol)",
    file: ["\\documentclass{article}", "\\begin{document}", "The effect was strong (β = 0.42, p < 0.01).", "\\end{document}"],
    log: ["! LaTeX Error: Unicode character β (U+03B2)", "               not set up for use with LaTeX.", "l.3 The effect was strong (β", "                              = 0.42, p < 0.01)."],
    mark: { line: 0, token: "U+03B2", beat: 1, cue: "code" },
    stages: [
      { title: SRC, gutter: true, beat: 1, dt: 0, lines: "file", hi: { line: 2, token: "β", kind: "bad", beat: 1, cue: "beta" } },
      { title: SRC, gutter: true, beat: 2, cue: "replace", lines: ["\\documentclass{article}", "\\begin{document}", "The effect was strong ($\\beta = 0.42$, $p < 0.01$).", "\\end{document}"], hi: { line: 2, token: "$\\beta = 0.42$", kind: "good" } },
    ],
    derived: [],
    ok: { head: "Compiles", sub: "No errors in the log." },
  },
  "unicode-character-minus": {
    page: "unicode-character",
    name: "Unicode character not set up (a pasted minus sign)",
    file: ["\\documentclass{article}", "\\begin{document}", "The score changed by −3 points.", "\\end{document}"],
    log: ["! LaTeX Error: Unicode character − (U+2212)", "               not set up for use with LaTeX.", "l.3 The score changed by −", "                            3 points."],
    mark: { line: 0, token: "U+2212", beat: 1, cue: "plus" },
    stages: [
      { title: SRC, gutter: true, beat: 1, dt: 0, lines: "file", hi: { line: 2, token: "−3", kind: "bad", beat: 1, cue: "hyphen" } },
      { title: SRC, gutter: true, beat: 2, cue: "hyphen", lines: ["\\documentclass{article}", "\\begin{document}", "The score changed by $-3$ points.", "\\end{document}"], hi: { line: 2, token: "$-3$", kind: "good" } },
    ],
    derived: ["! LaTeX Error: Unicode character − (U+2212)", "               not set up for use with LaTeX.", "l.3 The score changed by −", "                            3 points."],
    ok: { head: "Compiles", sub: "No errors in the log." },
  },
  "unicode-character-narrow-space": {
    page: "unicode-character",
    name: "Unicode character not set up (narrow spaces)",
    file: ["\\documentclass{article}", "\\begin{document}", "The sample weighed 12 kg and the control 14 kg.", "\\end{document}"],
    log: ["! LaTeX Error: Unicode character   (U+202F)", "               not set up for use with LaTeX.", "l.3 The sample weighed 12 ", "                            kg and the control 14 kg."],
    mark: { line: 0, token: "(U+202F)", beat: 1, cue: "blank" },
    stages: [
      { title: SRC, gutter: true, beat: 1, dt: 0, lines: "file", hi: { line: 2, token: "12 kg", kind: "bad", beat: 1, cue: "narrow" } },
      { title: SRC, gutter: true, beat: 2, cue: "thin", lines: ["\\documentclass{article}", "\\begin{document}", "The sample weighed 12\\,kg and the control 14\\,kg.", "\\end{document}"], hi: { line: 2, token: "12\\,kg", kind: "good" } },
    ],
    derived: ["! LaTeX Error: Unicode character   (U+202F)", "               not set up for use with LaTeX.", "l.3 The sample weighed 12 ", "                            kg and the control 14 kg."],
    ok: { head: "Compiles", sub: "No errors in the log." },
  },
};
// cause 1 of the long Overfull hbox video is the Short's example (a long URL)
ERRORS["overfull-hbox-url"] = { ...ERRORS["overfull-hbox"], page: "overfull-hbox" };
// cause 1 of the long Missing $ video is the existing underscore example
ERRORS["missing-dollar-underscore"] = { ...ERRORS["missing-dollar-inserted"], page: "missing-dollar-inserted" };
// cause 2 is the existing graphicsx example
ERRORS["file-not-found-name"] = { ...ERRORS["file-not-found"], page: "file-not-found" };

for (const E of Object.values(ERRORS)) for (const st of E.stages) if (st.lines === "file") st.lines = E.file;
