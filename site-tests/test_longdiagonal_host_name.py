"""The Long Diagonal's host is Amy (called Ines until 2026-12-13). Captions must use one name and say who she is."""
import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = sorted((ROOT / "video" / "longdiagonal").glob("*.py"))
OLD = re.compile(r"\bines\b", re.I)


def strings(tree):
    """Every string constant except docstrings, which may keep the history."""
    docs = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)) and n.body:
            first = n.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                docs.add(id(first.value))
    return [n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs]


def tail(name):
    tree = ast.parse((ROOT / "video" / "longdiagonal" / name).read_text())
    for n in tree.body:
        if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "TAIL":
            return ast.literal_eval(n.value)
    raise AssertionError(f"no TAIL in {name}")


class HostName(unittest.TestCase):
    def test_no_text_uses_the_old_name(self):
        self.assertTrue(FILES)
        for f in FILES:
            for s in strings(ast.parse(f.read_text())):
                self.assertIsNone(OLD.search(s), f"{f.name}: {s[:80]!r}")

    def test_no_site_page_uses_the_old_name(self):
        pages = list((ROOT / "site").rglob("*.html"))
        self.assertGreater(len(pages), 100)
        for f in pages:
            self.assertIsNone(OLD.search(f.read_text(encoding="utf-8", errors="replace")), str(f.relative_to(ROOT)))

    def test_daily_captions_say_who_amy_is_once(self):
        for name in ("post_daily.py", "tiktok_daily.py"):
            t = tail(name)
            self.assertEqual(t.count("Amy, our animated host,"), 1, name)
            self.assertEqual(t.count("Amy"), 1, name)


if __name__ == "__main__":
    unittest.main()
