"""The citation checker reported booktitle={KDD} as a venue mismatch on the real XGBoost paper (2026-12-22). The full
names below are the container titles CrossRef and Semantic Scholar hold."""
import pytest

from latextools import citation_check as cc

KDD = "Proceedings of the 22nd ACM SIGKDD International Conference on Knowledge Discovery and Data Mining"
KDD_AMP = "Proceedings of the 25th ACM SIGKDD International Conference on Knowledge Discovery &amp; Data Mining"
CVPR = "2016 IEEE Conference on Computer Vision and Pattern Recognition (CVPR)"
ICML = "Proceedings of the 34th International Conference on Machine Learning"
NAACL = ("Proceedings of the 2019 Conference of the North American Chapter of the Association for Computational "
         "Linguistics: Human Language Technologies, Volume 1 (Long and Short Papers)")
ACL = "Proceedings of the 54th Annual Meeting of the Association for Computational Linguistics (Volume 1: Long Papers)"
TKDD = "ACM Transactions on Knowledge Discovery from Data"


@pytest.mark.parametrize("cited, found", [
    ("KDD", KDD), ("KDD", KDD_AMP), ("Proceedings of KDD", KDD), ("Proc. KDD 2016", KDD), ("KDD '16", KDD), ("KDD16", KDD),
    ("SIGKDD", KDD_AMP), ("Proceedings of CVPR", CVPR), ("ICML", ICML), ("Proceedings of ICML 2017", ICML),
    ("NAACL", NAACL), ("ACL", ACL),
    ("EMNLP", "Proceedings of the 2014 Conference on Empirical Methods in Natural Language Processing (EMNLP)"),
    ("WWW", "Proceedings of the 26th International Conference on World Wide Web"),
    ("CCS", "Proceedings of the 2016 ACM SIGSAC Conference on Computer and Communications Security"),
    ("SOSP", "Proceedings of the Twenty-Fourth ACM Symposium on Operating Systems Principles"),
    ("ICASSP", "2013 IEEE International Conference on Acoustics, Speech and Signal Processing"),
    ("ICDM", "2008 Eighth IEEE International Conference on Data Mining"),
    ("IEEE S&P", "2017 IEEE Symposium on Security and Privacy (SP)"),
    ("SIGMOD", "Proceedings of the 2019 International Conference on Management of Data"),
    ("NeurIPS", "Neural Information Processing Systems"), ("NIPS", "Advances in Neural Information Processing Systems"),
    ("AISTATS", "International Conference on Artificial Intelligence and Statistics"),
    ("TPAMI", "IEEE Transactions on Pattern Analysis and Machine Intelligence"),
    ("TOIS", "ACM Transactions on Information Systems"),
    ("PNAS", "Proceedings of the National Academy of Sciences"), ("MISQ", "MIS Quarterly"),
    ("NEJM", "New England Journal of Medicine"),
])
def test_an_abbreviation_is_the_same_venue_either_way_round(cited, found):
    assert cc.same_venue(cited, found) and cc.same_venue(found, cited)


@pytest.mark.parametrize("cited, found", [
    ("KDD", ICML), ("ICML", KDD), ("KDD", TKDD), ("KDD", "ACM SIGKDD Explorations Newsletter"),
    ("KDD", "Pacific-Asia Conference on Knowledge Discovery and Data Mining"),
    ("KDD", "Machine Learning and Knowledge Discovery in Databases"),
    ("ICML", "2015 IEEE 14th International Conference on Machine Learning and Applications"),
    ("KDD", "Advances in Knowledge Discovery and Data Mining"),   # the PAKDD volumes
    ("ICIP", "International Conference on Signal and Image Processing"),
    ("ACL", NAACL), ("ACL", "Transactions of the Association for Computational Linguistics"),
    ("CVPR", "2019 IEEE/CVF Conference on Computer Vision and Pattern Recognition Workshops (CVPRW)"),
    ("CVPR", "2017 IEEE International Conference on Computer Vision (ICCV)"), ("NeurIPS", ICML), ("Nature", KDD),
    ("ICDM", "Proceedings of the 2010 SIAM International Conference on Data Mining"),
    ("MISQ", "Information Systems Research"), ("Journal of Applied Botany", "Nature"),
])
def test_another_venue_is_still_a_mismatch(cited, found):
    assert not cc.same_venue(cited, found) and not cc.same_venue(found, cited)


def mismatches(venue, *container_titles):
    ref = cc.parse_references("@inproceedings{k, title={T}, author={A, B}, booktitle={%s}}" % venue)[0][0]
    found = cc.candidate_from_crossref({"title": ["T"], "container-title": list(container_titles)})
    return cc.find_mismatches(ref, found)


def test_find_mismatches():
    assert mismatches("KDD", KDD) == []
    assert mismatches("ICML", KDD) == [{"field": "venue", "cited": "ICML", "found": KDD}]


def test_a_springer_record_names_the_series_before_the_conference():
    record = ("Lecture Notes in Computer Science", "Computer Vision – ECCV 2014")
    assert mismatches("ECCV", *record) == []
    assert [m["found"] for m in mismatches("KDD", *record)] == [record[0]]


def test_long_venues_are_checked_quickly():
    assert not cc._abbreviates("aaaaaaaaab", " ".join(["a"] * 100))
