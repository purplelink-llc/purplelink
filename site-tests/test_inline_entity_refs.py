"""Author, publisher and seller are named on the page itself (2026-12-20).

Pages cited Ben and the company only as `{"@id": ...}`, defined on /about/ and the home page.
Parsers that read one page at a time saw an author with no name. scripts/inline_entity_refs.py
inlines the node; this test fails if a page brings a bare reference back.
"""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "inline_entity_refs.py"


class InlineEntityRefs(unittest.TestCase):
    def test_no_bare_person_or_org_refs(self):
        r = subprocess.run([sys.executable, str(SCRIPT), "--check"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr + "\nRun: python3 scripts/inline_entity_refs.py")


if __name__ == "__main__":
    unittest.main()
