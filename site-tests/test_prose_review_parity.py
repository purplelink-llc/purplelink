"""Wording Review: the browser checker and the backend port must give the same answer for the same text.

site/tools/wording-review/prose-core.js (the free page) and backend/latextools/prose_tells.py (the paid run's "before"
score) read one rule file. These tests hold the backend's copy of that file byte-identical, and run both engines on
texts that stress the places JavaScript and Python regexes differ: Unicode spaces, curly quotes, Windows line ends,
LaTeX escapes, nested environments and the reference-list cut.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import unittest

ROOT = Path(__file__).resolve().parent.parent
SITE_RULES = ROOT / "site/tools/wording-review/prose-rules.json"
BACKEND_RULES = ROOT / "backend/latextools/prose_rules.json"
CORE = ROOT / "site/tools/wording-review/prose-core.js"
sys.path.insert(0, str(ROOT / "backend"))

from latextools import prose_tells as P  # noqa: E402

TEXTS = [
    "In today's rapidly evolving digital landscape, phishing plays a pivotal role. It is important to note that attackers "
    "delve into the intricate interplay between trust and urgency, highlighting the importance of awareness.",
    "This isn\u2019t just a model, it\u2019s a platform.\u00a0It is\u2002worth noting that results may potentially vary.\r\n"
    "Moreover, the dataset serves as a crucial benchmark \u2014 for both researchers and practitioners.",
    "As shown in \\cite{delve2020} and [3, 5\u20137], the cost was \\$16 billion and $x \\leq y$ held. "
    "\\begin{align} a &= \\text{it is important to note that} \\end{align}\n"
    "``It is worth noting that'' was in quotes, as was \u201cdelve into\u201d. % a growing body of research\n"
    "A growing body of research has emerged as a key resource. In conclusion, this sheds light on a wide range of cases.",
    "Results\n\nThe effect held.\n\nReferences\n\nIt is worth noting that this is a reference. Delve into tapestry.",
    "",
    "Not only did rates fall, but costs also rose. Furthermore, it remains one of the most pressing problems, and it "
    "holds considerable promise. These findings underscore the importance of trust; they pave the way for more work.",
]


def _js(texts):
    script = (
        "const fs=require('fs');const mod={exports:{}};"
        "new Function('module','exports',fs.readFileSync(process.argv[1],'utf8'))(mod,mod.exports);"
        "const R=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));"
        "const T=JSON.parse(fs.readFileSync(0,'utf8'));"
        "console.log(JSON.stringify(T.map(t=>{const a=mod.exports.analyze(t,R);"
        "return {words:a.words,tells:a.tells,notes:a.notes,per1000:a.per1000,byRule:a.byRule,"
        "hits:a.hits.map(h=>[h.id,h.level,h.start,h.end,h.text])}})));"
    )
    out = subprocess.run(["node", "-e", script, str(CORE), str(SITE_RULES)], input=json.dumps(texts),
                         capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def _py(texts):
    res = []
    for t in texts:
        a = P.analyze(t)
        res.append({"words": a["words"], "tells": a["tells"], "notes": a["notes"], "per1000": a["per1000"],
                    "byRule": a["byRule"], "hits": [[h["id"], h["level"], h["start"], h["end"], h["text"]]
                                                    for h in a["hits"]]})
    return res


class ProseReviewParity(unittest.TestCase):
    def test_backend_rule_file_is_a_byte_identical_copy(self):
        assert BACKEND_RULES.read_bytes() == SITE_RULES.read_bytes(), (
            "copy site/tools/wording-review/prose-rules.json to backend/latextools/prose_rules.json")

    @unittest.skipIf(shutil.which("node") is None, "node is not installed")
    def test_browser_and_backend_give_the_same_hits_and_score(self):
        js, py = _js(TEXTS), _py(TEXTS)
        for t, a, b in zip(TEXTS, js, py):
            assert a == b, t[:80]

    def test_backend_reference_cut_and_blanking(self):
        a = P.analyze(TEXTS[3])
        assert a["tells"] == 0 and a["words"] == 4
        a = P.analyze(TEXTS[2])
        assert [h["text"] for h in a["hits"] if h["level"] == "tell"] == ["A growing body of research", "has emerged as a key"]
