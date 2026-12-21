"""Word Counter: accented words stay whole and Chinese or Japanese text is counted per character (2026-12-09).

Before, the vocabulary and readability tokenizer kept only a-z, so "résumé" became "r" and "sum", and a Chinese
paragraph, which has no spaces, counted as one word. English text must count exactly as before.
"""
import json
import pathlib
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORDSTATS = ROOT / "site" / "tools" / "word-counter" / "wordstats.js"

_RUN = r"""
const fs = require("fs");
global.window = global;
eval(fs.readFileSync(process.argv[1], "utf8"));
const W = global.WordStats;
const out = {};
for (const [k, t] of Object.entries(JSON.parse(process.argv[2]))) {
  const b = W.basicCounts(t);
  out[k] = { words: b.words, sentences: b.sentences, lexical: W.vocabulary(t) };
}
process.stdout.write(JSON.stringify(out));
"""

ENGLISH = (
    "We tested 3 models. The well-known baseline (BERT) didn't win! Results: 92.4% accuracy, "
    "see e.g. Table 2.\n\nA second paragraph — with a dash — ends here?"
)


@unittest.skipUnless(shutil.which("node"), "node not installed")
class WordCounterUnicode(unittest.TestCase):
    def run_stats(self, texts):
        r = subprocess.run(["node", "-e", _RUN, str(WORDSTATS), json.dumps(texts)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_english_counts_are_unchanged(self):
        # Pinned from the code before this change: whitespace tokens (the spaced dashes count, as they did).
        s = self.run_stats({"en": ENGLISH})["en"]
        self.assertEqual((s["words"], s["sentences"]), (27, 5))
        self.assertEqual(s["lexical"]["totalTokens"], 28)

    def test_accented_words_stay_whole(self):
        v = json.dumps(ensure_ascii=False, obj=self.run_stats({"fr": "Le résumé naïve de Gödel et Müller. Le résumé."})["fr"]["lexical"])
        self.assertIn("résumé", v)
        self.assertIn("gödel", v)
        self.assertNotIn('"sum"', v)

    def test_chinese_and_japanese_count_per_character(self):
        s = self.run_stats({"zh": "我们提出了一种新方法。结果很好！", "ja": "これはテストです。", "mix": "使用BERT模型"})
        self.assertEqual(s["zh"]["words"], 14)  # 14 Han characters; the full stops are not words
        self.assertEqual(s["zh"]["sentences"], 2)
        self.assertEqual(s["ja"]["words"], 8)
        self.assertEqual(s["mix"]["words"], 5)  # 使 用 BERT 模 型

    def test_korean_still_counts_by_spaces(self):
        self.assertEqual(self.run_stats({"ko": "이것은 테스트 문장입니다."})["ko"]["words"], 3)


if __name__ == "__main__":
    unittest.main()
