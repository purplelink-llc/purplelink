"""The release counts on /moderntex/ must match its own release list (scripts/gen_release_proof.py writes them)."""
import importlib.util
import re
import unittest
from pathlib import Path

from common import read_site

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("gen_release_proof", ROOT / "scripts" / "gen_release_proof.py")
gen = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gen)


class ModernTexReleaseProof(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = read_site("moderntex/index.html")

    def test_page_is_up_to_date(self):
        self.assertEqual(gen.render(self.page), self.page,
                         "release counts are stale: run python3 scripts/gen_release_proof.py")

    def test_proof_line_sits_under_the_buy_buttons(self):
        buy = self.page.index('id="buy"')
        proof = self.page.index("<!-- release-proof:start -->")
        quote = self.page.index('class="buy-proof"><span class="buy-proof-quote"')
        self.assertLess(buy, proof)
        self.assertLess(proof, quote)

    def test_count_matches_list(self):
        lst = re.search(r'<ol class="release-list"[^>]*>(.*?)</ol>', self.page, re.S).group(1)
        n = len(re.findall(r"<li><time ", lst))
        self.assertIn(">%d updates since launch" % n, self.page)
        self.assertIn(gen.words(n).capitalize() + " updates since launch", self.page)

    def test_number_words(self):
        self.assertEqual(gen.words(7), "seven")
        self.assertEqual(gen.words(40), "forty")
        self.assertEqual(gen.words(69), "sixty-nine")
        self.assertEqual(gen.words(104), "one hundred and four")
        self.assertEqual(gen.words(300), "three hundred")

    def test_stale_page_is_caught(self):
        stale = re.sub(r">(\d+) updates since launch", lambda m: ">%d updates since launch" % (int(m.group(1)) + 1),
                       self.page, count=1)
        self.assertNotEqual(stale, self.page)
        self.assertNotEqual(gen.render(stale), stale)


if __name__ == "__main__":
    unittest.main()
