"""Abstract Checker word count (2026-12-09).

Dollar amounts in a plain-text abstract ("$1.2 billion in 2024 and $300 million") were paired as one inline formula,
so the words between them counted as one and the abstract looked shorter than its limit. The count runs the page's
own countWords under node.
"""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

JS = Path(__file__).resolve().parent.parent / "site" / "tools" / "abstract-checker" / "abstract-checker.js"

CASES = [
    ("Losses reached $1.2 billion in 2024 and $300 million in 2023 across firms.", 13),
    ("Losses reached \\$1.2 billion in 2024 and \\$300 million in 2023.", 11),
    ("Fees of $5 each.", 4),
    ("We find that $p < 0.05$ for all models.", 7),
    ("The model, $f(x) = x^2$, fits well.", 5),
    ("A sample of $10^{6}$ firms and $n = 40$ teams.", 8),
    ("Costs fell by $3 \\times 10^6$ overall.", 5),
    ("Display math $$a + b = c$$ counts once.", 5),
    ("Accuracy rose by 5\\% over the baseline \\citep{a,b}. % a comment", 7),
    ("It cost $40 million, and the $\\alpha$ was 0.9.", 9),
]


def count_all(texts):
    src = JS.read_text(encoding="utf-8")
    funcs = re.search(r"  function collapseMath\(t\) \{.*?\n  function countWords\(raw\) \{.*?\n  \}\n", src, re.S)
    assert funcs, "collapseMath and countWords not found"
    driver = funcs.group(0) + "\nconsole.log(JSON.stringify(JSON.parse(process.argv[1]).map(countWords)));"
    p = subprocess.run(["node", "-e", driver, json.dumps(texts)], capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


@unittest.skipUnless(shutil.which("node"), "node not installed")
class AbstractCount(unittest.TestCase):
    def test_counts(self):
        got = count_all([t for t, _ in CASES])
        for (text, want), n in zip(CASES, got):
            self.assertEqual(n, want, text)


if __name__ == "__main__":
    unittest.main()
