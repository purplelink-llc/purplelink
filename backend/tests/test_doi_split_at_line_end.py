"""A DOI broken at a PDF line end is rejoined when the reference is parsed. The three APA fixtures are the live
references from 2026-12-03 (each read as a dead DOI); the negatives are the tails a complete DOI is often followed by.
"""
import pytest

from latextools.papercheck import _parse_reference

APA_SPLITS = [
    ("Aleroud, A., and Zhou, L. (2017). Phishing environments, techniques, and countermeasures: a survey. "
     "Comput. Secur. 68, 160–196. doi: 10.1016/j.cose.2017.04. 006", "10.1016/j.cose.2017.04.006"),
    ("Forgas, J. P., and East, R. (2008). On being happy and gullible: mood effects on skepticism and the detection "
     "of deception. J. Exp. Soc. Psychol. 44, 1362–1367. doi: 10.1016/j. jesp.2008.04.010",
     "10.1016/j.jesp.2008.04.010"),
    ("Frauenstein, E. D., and Flowerday, S. (2020). Susceptibility to phishing on social network sites: a personality "
     "information processing model. Comput. Secur. 94:101862. doi: 10.1016/j. cose.2020.101862",
     "10.1016/j.cose.2020.101862"),
]


@pytest.mark.parametrize("raw,doi", APA_SPLITS)
def test_apa_dois_split_at_a_line_end_are_rejoined(raw, doi):
    assert _parse_reference(raw).doi == doi


@pytest.mark.parametrize("raw,doi", [
    ("A. Author. A title. In Proc. Things, 2019. doi: 10.1007/978-3-030- 12345-6", "10.1007/978-3-030-12345-6"),
    ("A. Author. A title. J. Things 3, 2019. https://doi.org/10.1002/asi- 24750", "10.1002/asi-24750"),
    ("A. Author (2019). A title. J. Things, 3. doi:10.1016/j.\njesp.2008.04.010", "10.1016/j.jesp.2008.04.010"),
])
def test_breaks_after_a_hyphen_or_a_newline_are_rejoined(raw, doi):
    assert _parse_reference(raw).doi == doi


@pytest.mark.parametrize("raw,doi", [
    # a complete DOI followed by the usual tails stays as it is
    ("A. Author. A title. J. Things, 2017. doi: 10.1145/3052973.3053009. URL http://doi.acm.org/10.1145/3052973",
     "10.1145/3052973.3053009"),
    ("A. Author. A title. doi: 10.1145/3065386. https://example.org/paper", "10.1145/3065386"),
    ("A. Author. A title. doi: 10.1145/3065386. arXiv:1706.03762", "10.1145/3065386"),
    ("A. Author. A title. doi: 10.1145/3065386. 2017.", "10.1145/3065386"),
    ("A. Author. A title. doi: 10.1145/3065386. 123–130.", "10.1145/3065386"),
    ("A. Author. A title. doi: 10.1145/3065386. 12 pages, preprint.", "10.1145/3065386"),
    ("A. Author. A title. doi: 10.1000/abc. 2nd edition.", "10.1000/abc"),
    ("A. Author. A title. doi: 10.1145/3065386. Retrieved 2020.", "10.1145/3065386"),
    ("A. Author. A title. doi: 10.1145/3065386. doi.org/10.1145/3065386", "10.1145/3065386"),
    ("A. Author. A title. doi: 10.1145/3065386. www.example.org", "10.1145/3065386"),
    ("A. Author. A title. doi: 10.1145/3065386", "10.1145/3065386"),
    ("A. Author. A title. doi: 10.1145/3065386.", "10.1145/3065386"),
])
def test_complete_dois_are_not_extended(raw, doi):
    assert _parse_reference(raw).doi == doi
