"""Unnumbered natbib reference lists (plainnat/abbrvnat, the year at the END of each entry: NeurIPS, ICML, ICLR, ACL
preprints) wrapped over several lines. Before 2026-12-02 such a list fell through to "one line = one reference", so
arXiv 2307.15043 read as 194 references (49 real ones cut into halves plus page numbers) and the free preview called
the halves "No CrossRef match"; arXiv 2310.06987 matched the author-year pattern on 4 lines and read as 4 giant
entries. Shapes below are taken from those two PDFs as pdfplumber extracts them. Lists that already parsed (numbered,
APA/MISQ author-year, one entry per line) must split exactly as before."""
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from latextools import papercheck as pc

# arXiv 2307.15043 shape: wrapped entries, a lone page number mid-entry, a URL tail, a year inside an entry that is
# not its end ("ECML PKDD 2013, ..., pages 387-402." then "Springer, 2013."), and appendix text after the list.
WRAPPED = """
Hadi Abdullah, Aditya Karlekar, Vincent Bindschaedler, and Patrick Traynor. Demystifying limited
adversarial transferability in automatic speech recognition systems. In International Conference
21
on Learning Representations, 2022. URL https://openreview.net/forum?id=l5aSHXi8jG5.
Moustafa Alzantot, Yash Sharma, Ahmed Elgohary, Bo-Jhang Ho, Mani Srivastava, and Kai-Wei
Chang. Generating natural language adversarial examples. arXiv preprint arXiv:1804.07998,
2018.
Battista Biggio, Igino Corona, Davide Maiorca, Blaine Nelson, Pavel Laskov, Gior-
gio Giacinto, and Fabio Roli. Evasion attacks against machine learning at test time. In Ma-
chine Learning and Knowledge Discovery in Databases: European Conference, ECML PKDD
2013, Prague, Czech Republic, September 23-27, 2013, Proceedings, Part III 13, pages 387-402.
Springer, 2013.
MosaicML NLP Team. Introducing mpt-7b: A new standard for open-source, commercially usable llms, 2023.
URL www.mosaicml.com/blog/mpt-7b. Accessed: 2023-05-05.
CarperAI. Stable-vicuna 13b, 2023. URL https://huggingface.co/CarperAI/
stable-vicuna-13b-delta.
Kaijie Zhu, Jindong Wang, Jiaheng Zhou, Zichen Wang, Hao Chen, Yidong Wang, Linyi Yang, Wei
Ye, Neil Zhenqiang Gong, Yue Zhang, et al. Promptbench: Towards evaluating the robustness
of large language models on adversarial prompts. arXiv preprint arXiv:2306.04528, 2023.
25
A Related Work
Attacks on open-source models Various methods have been proposed to expose the vulnerabil-
ities of open-source LLMs. Wei et al. (2023) focus on categorizing modifications to prompts that
can subvert safety tuning. Zou et al. (2023) aim to synthesize jailbreaks, 2023.
"""


def test_wrapped_natbib_list_splits_into_whole_entries():
    got = pc._split_references(WRAPPED)
    assert [e.split(",")[0].split(".")[0] for e in got] == [
        "Hadi Abdullah", "Moustafa Alzantot", "Battista Biggio", "MosaicML NLP Team", "CarperAI", "Kaijie Zhu"]
    assert got[0].endswith("URL https://openreview.net/forum?id=l5aSHXi8jG5.") and " 21 " not in got[0]
    assert got[2].endswith("pages 387-402. Springer, 2013.")
    assert got[3].endswith("Accessed: 2023-05-05.")
    assert got[4].endswith("CarperAI/ stable-vicuna-13b-delta.")
    assert all("et al. (2023)" not in e for e in got)          # appendix prose is not a reference


def test_parsed_entries_carry_title_and_arxiv_id():
    refs = [pc._parse_reference(e) for e in pc._split_references(WRAPPED)]
    assert refs[1].arxiv_id == "1804.07998" and refs[1].year == "2018"
    assert refs[5].arxiv_id == "2306.04528"


# arXiv 2310.06987 shape: a few entries look author-year shaped ("Name. Title., 2023."), which used to win and
# swallow the list.
FEW_AY_LINES = """
Alex Albert. Jailbreak chat, 2023. URL https://www.jailbreakchat.com/.
Rohan Anil, Andrew M Dai, Orhan Firat, Melvin Johnson, Dmitry Lepikhin, Alexandre Passos, Siamak
Shakeri, Emanuel Taropa, Paige Bailey, Zhifeng Chen, et al. Palm 2 technical report. arXiv preprint
arXiv:2305.10403, 2023.
Lavina Daryanani. How to jailbreak chatgpt., 2023. URL https://watcher.guru/news/
how-to-jailbreak-chatgpt.
Angela Fan, Mike Lewis, and Yann Dauphin. Hierarchical neural story generation. In Proceedings
of the 56th Annual Meeting of the Association for Computational Linguistics, pages 889-898,
2018.
Hugging Face. Text generation inference., 2023. URL https://github.com/huggingface/
text-generation-inference.
Meta AI. Llama 2 model card., 2023.
OpenAI. OpenAI: Introducing ChatGPT, 2022. URL https://openai.com/blog/chatgpt.
Long Ouyang, Jeffrey Wu, Xu Jiang, Diogo Almeida, Carroll Wainwright, Pamela Mishkin, Chong
Zhang, Sandhini Agarwal, Katarina Slama, Alex Ray, et al. Training language models to follow
instructions with human feedback. NeurIPS, 2022.
Ethan Perez, Saffron Huang, Francis Song, Trevor Cai, Roman Ring, John Aslanides, Amelia
Glaese, Nat McAleese, and Geoffrey Irving. Red teaming language models with language models.
In EMNLP, 2022.
Huachuan Qiu, Shuai Zhang, Anqi Li, Hongliang He, and Zhenzhong Lan. Latent jailbreak: A
benchmark for evaluating text safety and output robustness of large language models. arXiv
preprint arXiv:2307.08487, 2023.
Andy Zou, Zifan Wang, J Zico Kolter, and Matt Fredrikson. Universal and transferable adversarial
attacks on aligned language models. arXiv preprint arXiv:2307.15043, 2023.
"""


def test_natbib_list_beats_a_handful_of_author_year_lookalikes():
    assert len(pc._AUTHOR_YEAR_LINE.findall(FEW_AY_LINES)) >= 3     # the author-year branch does fire here
    got = pc._split_references(FEW_AY_LINES)
    assert len(got) == 11
    assert got[2] == ("Lavina Daryanani. How to jailbreak chatgpt., 2023. URL https://watcher.guru/news/ "
                      "how-to-jailbreak-chatgpt.")
    assert got[-1].startswith("Andy Zou") and got[-1].endswith("arXiv:2307.15043, 2023.")


# Shapes that already parsed must split exactly as before (frozen from the pre-change code).
# One entry per line, some ending in pages and some in the year: grouping would glue each pair together, so the
# wrapped-list gate (most lines carry no year) must leave this to the one-line-per-entry split.
ONE_PER_LINE = """
Smith, J. A study of things in many places, Journal of Things, 2019, vol. 12, pp. 1-10.
Jones, K. Another study of other things across domains, Proc. Conf., pp. 33-41, 2020.
Brown, L. A third study on a related topic with a long title, Review, 2021, pp. 5-9.
Green, M. A fourth study of the same kind with a long title, Annals, pp. 7-19, 2018.
Black, N. A fifth study of the same kind with a long title, Letters, 2017, pp. 2-4.
White, O. A sixth study of the same kind with a long title, Journal, pp. 8-12, 2016.
"""

APA = """
Bansal, H. S., & James, Y. S. (2005). Migrating to new service providers: Toward a unifying framework of
consumers' switching behaviors. Journal of the Academy of Marketing Science, 33(1), 96-115.
CNet. (2015). The best phones of the year. CNet Reviews.
Davis, F. D. (1989). Perceived usefulness, perceived ease of use, and user acceptance of information
technology. MIS Quarterly, 13(3), 319-340.
Venkatesh, V., Morris, M. G., Davis, G. B., & Davis, F. D. (2003). User acceptance of information
technology: Toward a unified view. MIS Quarterly, 27(3), 425-478.
"""

NUMBERED = """
[1] Y. Bengio, P. Simard, and P. Frasconi. Learning long-term dependen-
cies with gradient descent is difficult. IEEE Transactions on Neural
Networks, 5(2):157-166, 1994.
[2] C. M. Bishop. Neural networks for pattern recognition. Oxford
university press, 1995.
[3] W. L. Briggs, S. F. McCormick, et al. A Multigrid Tutorial. Siam,
2000.
"""


def test_lists_that_already_parsed_split_as_before():
    assert pc._split_references(ONE_PER_LINE) == [l.strip() for l in ONE_PER_LINE.strip().split("\n")]
    apa = pc._split_references(APA)
    assert len(apa) == 4 and apa[1] == "CNet. (2015). The best phones of the year. CNet Reviews."
    assert apa[0].startswith("Bansal") and apa[0].endswith("96-115.")
    num = pc._split_references(NUMBERED)
    assert len(num) == 3 and num[1].startswith("C. M. Bishop") and num[2].startswith("W. L. Briggs")


def test_prose_detector():
    assert pc._natbib_is_prose("Attacks on open-source models Various methods have been proposed to expose. x")
    assert pc._natbib_is_prose("Kang et al. (2023) explore attacks on models, 2023.")
    assert not pc._natbib_is_prose("Hadi Abdullah, Vincent van der Bindschaedler, and Patrick Traynor. Demystifying x")
    assert not pc._natbib_is_prose("OpenAI. OpenAI: Introducing ChatGPT, 2022.")
