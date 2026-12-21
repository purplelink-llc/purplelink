// Highlights check for the Abstract Checker. Counts each highlight's characters,
// spaces included, against Elsevier's limit of 85, and the number of highlights
// against 3 to 5 (3 to 4 for Cell Press). Runs in the browser; nothing is sent.
// The counting functions have no DOM dependency, so a test can load this file in Node.
(function () {
  const MAX_CHARS = 85;
  const RANGES = { elsevier: { min: 3, max: 5 }, cell: { min: 3, max: 4 } };

  // What a reader sees: comments, citation commands and other backslash
  // commands are dropped, the text inside braces is kept, inline math keeps
  // its contents without the dollar signs, and runs of spaces become one.
  function visibleText(raw) {
    return String(raw)
      .replace(/(^|[^\\])%.*$/gm, "$1")
      .replace(/\\(cite[a-z]*|ref|eqref|label)\*?(\[[^\]]*\])?\{[^}]*\}/g, " ")
      .replace(/\$([^$]*)\$/g, "$1")
      .replace(/\\[a-zA-Z]+\*?(\[[^\]]*\])?/g, " ")
      .replace(/[{}~]/g, " ")
      .replace(/\s+/g, " ")
      .trim()
      .normalize("NFC");
  }

  // Characters as people count them: one per code point, so an accented
  // letter or a symbol outside the basic range is one, not two.
  function countChars(raw) {
    return Array.from(visibleText(raw)).length;
  }

  function analyse(rawText, mode) {
    const range = RANGES[mode] || RANGES.elsevier;
    const lines = String(rawText).split(/\r\n|\r|\n/).filter((l) => l.trim() !== "");
    const items = lines.map((line) => {
      const chars = countChars(line);
      const notes = [];
      if (/^\s*[-*•–—●▪]\s/.test(line)) {
        notes.push("Starts with a bullet character, which is included in this count. Remove it if it is not part of the highlight.");
      }
      if (/\b[A-Z]{2,6}\b/.test(visibleText(line))) {
        notes.push("Possible acronym. Elsevier asks for none in highlights.");
      }
      return { chars, over: Math.max(0, chars - MAX_CHARS), notes };
    });
    return {
      items,
      count: items.length,
      min: range.min,
      max: range.max,
      countOk: items.length >= range.min && items.length <= range.max,
      allWithin: items.every((i) => i.over === 0),
    };
  }

  const api = { MAX_CHARS, RANGES, visibleText, countChars, analyse };
  if (typeof module === "object" && module.exports) module.exports = api;
  if (typeof document === "undefined") return;

  const box = document.getElementById("hl-text");
  const cell = document.getElementById("hl-cell");
  const out = document.getElementById("hl-result");
  if (!box || !cell || !out) return;

  function render() {
    const mode = cell.checked ? "cell" : "elsevier";
    const a = analyse(box.value, mode);
    out.textContent = "";
    if (!a.count) return;
    const summary = document.createElement("p");
    summary.className = "ac-count";
    const strong = document.createElement("strong");
    strong.textContent = a.count + (a.count === 1 ? " highlight" : " highlights");
    summary.append(strong);
    const verdict = document.createElement("span");
    verdict.className = a.countOk ? "ac-under" : "ac-over";
    verdict.textContent = a.countOk
      ? " · within the " + a.min + " to " + a.max + " Elsevier asks for"
      : " · Elsevier asks for " + a.min + " to " + a.max;
    summary.append(verdict);
    out.append(summary);
    const list = document.createElement("ol");
    list.className = "hl-list";
    a.items.forEach((item) => {
      const li = document.createElement("li");
      const count = document.createElement("span");
      count.className = item.over ? "ac-over" : "ac-under";
      count.textContent = item.over
        ? item.chars + " of " + MAX_CHARS + " characters: cut " + item.over
        : item.chars + " of " + MAX_CHARS + " characters";
      li.append(count);
      item.notes.forEach((n) => {
        const note = document.createElement("span");
        note.className = "hl-note";
        note.textContent = n;
        li.append(note);
      });
      list.append(li);
    });
    out.append(list);
  }

  box.addEventListener("input", render);
  cell.addEventListener("change", render);
  render();
})();
