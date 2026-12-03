"""natbib (year-last) references whose URL wraps inside the host name.

"URL https://openreview." / "net/forum?id=B1gJ1L2aW. accepted as poster." ends the first line with a dot that is
not the entry's full stop. The split closed the entry there and started the next one with "net/forum?id=...", which
then read as prose and ended the list: an ICML paper (arXiv 1802.00420) gave 20 of its 34 references.
"""
from latextools import papercheck as pc

ENTRIES = [
    ["Ma, X., Li, B., Wang, Y., Erfani, S. M., and Bailey, J.", "Characterizing adversarial subspaces using local intrinsic",
     "dimensionality. International Conference on Learning", "Representations, 2018. URL https://openreview.",
     "net/forum?id=B1gJ1L2aW. accepted as oral pre-", "sentation."],
    ["Madry, A., Makelov, A., Schmidt, L., Tsipras, D., and", "Vladu, A. Towards deep learning models resistant to ad-",
     "versarial attacks. International Conference on Learning", "Representations, 2018. URL https://openreview.",
     "net/forum?id=rJzIBfZAb. accepted as poster."],
    ["Papernot, N., McDaniel, P., Goodfellow, I., Jha, S., Ce-", "lik, Z. B., and Swami, A. Practical black-box attacks",
     "against machine learning. In ASIA CCS, pp. 506-519, 2017.", "URL http://doi.acm.",
     "org/10.1145/3052973.3053009."],
    ["LangChain. Langchain, 2023. URL https://www.", "langchain.com/."],
    ["Rumelhart, D. E., Hinton, G. E., and Williams, R. J. Learn-", "ing representations by back-propagating errors. Nature,",
     "323:533-536, 1986."],
    ["Salimans, T., Karpathy, A., Chen, X., and Kingma, D. P.", "Pixelcnn++: an improved pixelcnn. In",
     "ICLR, 2017."],
]


def test_url_wrapped_in_host_stays_in_its_entry():
    entries = pc._split_natbib_wrapped("\n".join(l for e in ENTRIES for l in e))
    assert entries is not None and len(entries) == len(ENTRIES)
    assert entries[0].endswith("URL https://openreview. net/forum?id=B1gJ1L2aW. accepted as oral pre- sentation.")
    assert entries[1].startswith("Madry, A.")
    assert entries[2].endswith("URL http://doi.acm. org/10.1145/3052973.3053009.")
    assert entries[3] == "LangChain. Langchain, 2023. URL https://www. langchain.com/."
    assert entries[4].startswith("Rumelhart")


def test_finished_url_still_closes_the_entry():
    # A URL whose host is complete ends the entry as before, even when the next entry starts lowercase-looking.
    lines = ["Zeiler, M. D. Adadelta: an adaptive learning rate", "method. arXiv preprint, 2012. URL https://arxiv.org/abs/1212.5701.",
             "Zinkevich, M. Online convex programming and generalized", "infinitesimal gradient ascent. In ICML, 2003.",
             "Zou, A., Wang, Z., Kolter, J. Z., and Fredrikson, M.", "Universal and transferable attacks. arXiv, 2023."]
    entries = pc._split_natbib_wrapped("\n".join(lines))
    assert entries is not None and len(entries) == 3


def test_host_cut_followed_by_new_entry_closes():
    # The host looks cut but the next line is a new entry (capitalised author), so the entry still ends there.
    lines = ["Doe, J. A study of things that matter, 2020. URL https://www.", "Roe, R. Another study of",
             "things that matter, 2021.", "Poe, E. A third study of", "the same things, 2022.",
             "Moe, M. A fourth study of", "the same things, 2023."]
    entries = pc._split_natbib_wrapped("\n".join(lines))
    assert entries is not None and len(entries) == 4
    assert entries[1].startswith("Roe, R.")
