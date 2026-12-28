"""Wording Review guard: a rewrite may change wording, never a checkable fact."""

import pytest

from latextools.prose_guard import check, protected

KEEP = [
    # the tell goes, every fact stays
    ("The rate rose from 12% to 34% (OR=2.75, 95% CI [1.98, 3.81]), highlighting the importance of training [4].",
     "The rate rose from 12% to 34% (OR=2.75, 95% CI [1.98, 3.81]) [4]."),
    ("We collected 4,210 emails (Smith et al., 2020).", "We gathered 4,210 emails (Smith et al., 2020)."),
    ("LLMs such as GPT-4 \\cite{openai2023} play a pivotal role.", "LLMs such as GPT-4 \\cite{openai2023} matter."),
    ("As one said, \"it is key\", and $x=1$ held.", "As one said, \"it is key\"; $x=1$ held."),
    ("This is not just a model, it's a framework for H1.", "This framework tests H1."),
    ("Latency fell to 10ms, a 1.5x speedup that serves as a testament to caching.",
     "Latency fell to 10ms, a 1.5x speedup from caching."),
    ("It is important to note that accuracy did not improve.", "Accuracy did not improve."),
    ("This model can serve as a general framework.", "This model can be a general framework."),
    ("It should be noted that the sample is small.", "The sample is small."),
    ("It can be seen that recall improves.", "Recall improves."),
    ("As mentioned above, the sample is small.", "The sample is small."),
    ("We can argue that the sample is small.", "The sample is small."),
    ("Moreover, the sample is small.", "The sample is also small."),
    ("The effect may potentially matter.", "The effect may matter."),
    ("The effect could possibly matter.", "The effect could matter."),
    ("Teens report distress, highlighting their investment (Huang & Zhao, 2023).",
     "Teens report distress and invest in the apps (Huang & Zhao, 2023)."),
    ("Studies harness the potential of LLMs [2].", "Studies use LLMs [2]."),
    ("This demands a multi-faceted approach, including training and audits.", "This requires steps including training and audits."),
    ("Training took 24h on 8 GPUs in the 1990s-style setup.", "Training took 24h on 8 GPUs in a 1990s-style setup."),
]

CHANGE = [
    ("We collected 4,210 emails.", "We gathered 4210 emails.", "4,210"),
    ("Three annotators agreed (kappa = .81).", "Three annotators agreed (kappa = 0.81).", ".81"),
    ("LLMs such as GPT-4 \\cite{openai2023} play a pivotal role.", "Models such as GPT-4 \\cite{openai2023} matter.", "LLMs"),
    ("p < .05 in 2 of 3 runs.", "p < .05 in two of 3 runs.", "2"),
    ("Latency is 10ms.", "Latency is 20ms.", "10ms"),
    ("A 1.5x gain.", "A 1.9x gain.", "1.5x"),
    ("H1 was supported.", "H2 was supported.", "H1"),
    ("F1 rose to 0.91.", "Accuracy rose to 0.91.", "F1"),
    ("The effect was -0.5.", "The effect was 0.5.", "-0.5"),
    ("The threshold was 1e-5.", "The threshold was 1e-4.", "1e-5"),
    ("Phishing rose in the 1990s.", "Phishing rose in the 2000s.", "1990s"),
    ("Accuracy increased after training.", "Accuracy decreased after training.", "#up"),
    ("The model did not outperform the baseline.", "The model outperformed the baseline.", "#negation"),
    ("Recall was higher than precision.", "Recall was lower than precision.", "#up"),
    ("See \\citep[p. 5]{smith2020}.", "See \\citep{smith2020}.", "smith2020"),
    ("Prior work [3, 5-7] agrees.", "Prior work [3] agrees.", "[3, 5-7]"),
    ("Prior work (Smith and Lee, 2020a) agrees.", "Prior work agrees.", "2020a"),
    ("This model can serve as a general framework.", "This model is a general framework.", "#modal"),
    ("The effect may potentially matter.", "The effect matters.", "#modal"),
    ("It should be noted that results may vary.", "Results vary.", "#modal"),
    ("Accuracy rose over the baseline.", "Accuracy matched the baseline.", "#up"),
    ("Poor data risks potentially leading to misguided policy.", "Poor data risks leading to misguided policy.",
     "#hedge"),
    ("These results suggest a link.", "These results show a link.", "#hedge"),
    ("Some report distress, highlighting their investment (Huang & Zhao, 2023).",
     "Some report distress (Huang & Zhao, 2023). This shows their investment.", "Huang & Zhao, 2023"),
    ("Addressing this demands a multi-faceted approach, including observer training, audits and tools.",
     "Addressing this demands observer training, audits and tools.", "#scope"),
    ("Tools such as BERT were used.", "BERT was used.", "#scope"),
    ("Models reached 90% accuracy, suggesting a way to validate data (Zhang et al., 2022).",
     "Models reached 90% accuracy. This suggests a way to validate data (Zhang et al., 2022).", "splits"),
    ("Errors stayed high in the field [12].", "Errors stayed high [12] in the field.", "[12]"),
    ("See https://example.org/data for the data.", "See the data online.", "https://example.org/data"),
]


@pytest.mark.parametrize("orig,new", KEEP)
def test_wording_only_edits_pass(orig, new):
    ok, why = check(orig, new)
    assert ok, why


@pytest.mark.parametrize("orig,new,token", CHANGE)
def test_fact_changes_are_refused_and_named(orig, new, token):
    ok, why = check(orig, new)
    assert not ok
    assert token in why


def test_empty_rewrite_is_refused():
    assert check("A sentence.", "  ") == (False, "empty rewrite")


def test_order_is_free():
    assert check("It went from 12% to 34%.", "From 12%, it went to 34%.")[0]


def test_tokens_are_whole():
    toks = {t for _, t in protected("Use 1.5x, 10ms, -0.5, 1e-5, H2a, COVID-19, Llama-3.1, 5G and 2nd.")}
    assert {"1.5x", "10ms", "-0.5", "1e-5", "H2a", "COVID-19", "Llama-3.1", "5G", "2nd"} <= toks
    assert "1" not in toks and "5" not in toks


def test_word_objects_must_survive():
    assert check("As shown in ￼, it serves as a key step.", "As shown in ￼, it is a key step.")[0]
    ok, why = check("The loss ￼ serves as a key term.", "The loss is a key term.")
    assert not ok and "equation" in why
