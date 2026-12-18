"""Unit tests for context distillation metrics."""

from bulky_exp.distillation_metrics import (
    compute_breakeven_tasks,
    compute_rouge1_f1,
    compute_tfidf_cosine,
)
from bulky_exp.v2_runner import COMPRESSION_PROFILES, CORPUS_30_SPECS, _build_v2_cleaner_prompt


def test_compute_breakeven_tasks_positive_savings_returns_ratio() -> None:
    """Break-even returns cleaner cost divided by per-task token savings."""
    result = compute_breakeven_tasks(
        cleaner_tokens_per_repo=60000.0,
        before_prompt_tokens=50000.0,
        cleaned_prompt_tokens=44000.0,
    )
    assert result == 10.0


def test_compute_breakeven_tasks_no_savings_returns_none() -> None:
    """Break-even returns None when cleaned prompts do not save tokens."""
    result = compute_breakeven_tasks(
        cleaner_tokens_per_repo=60000.0,
        before_prompt_tokens=40000.0,
        cleaned_prompt_tokens=42000.0,
    )
    assert result is None


def test_compute_rouge1_f1_shorter_exact_text_has_higher_f1() -> None:
    """Removing unrelated filler improves ROUGE-1 signal density (F1) while keeping recall."""
    truth = "use header x-sig v2 with retries 4 and schema 2"
    bloated = truth + " " + " ".join(["meeting notes coffee lunch notes"] * 20)
    cleaned = truth + " extra summary"

    b_rec, b_f1 = compute_rouge1_f1(truth, bloated)
    c_rec, c_f1 = compute_rouge1_f1(truth, cleaned)

    assert b_rec == 1.0
    assert c_rec == 1.0
    assert c_f1 > b_f1


def test_compute_tfidf_cosine_matching_text_exceeds_unrelated() -> None:
    """TF-IDF cosine similarity is higher when document text aligns with ground-truth rules."""
    truth = "hmac sha256 signature verification retry backoff dead letter"
    aligned = "hmac sha256 signature verification uses retry backoff and dead letter records"
    unrelated = "office catering menu quarterly town hall seating chart"

    assert compute_tfidf_cosine(truth, aligned) > compute_tfidf_cosine(truth, unrelated)


def test_compression_profiles_override_50pct_cap_only_for_high_arms() -> None:
    """High compression arms monotonically tighten targets and override the 50% cap."""
    p2 = COMPRESSION_PROFILES["cleaned_2x"]
    p5 = COMPRESSION_PROFILES["cleaned_5x"]
    p10 = COMPRESSION_PROFILES["cleaned_10x"]
    assert p2.min_cut_ratio < p5.min_cut_ratio < p10.min_cut_ratio
    assert p2.max_cut_ratio < p5.max_cut_ratio < p10.max_cut_ratio
    assert p5.max_cut_ratio > 0.50
    assert "EXPERIMENT OVERRIDE" in _build_v2_cleaner_prompt(CORPUS_30_SPECS[0], 1000, profile=p5)
    assert "EXPERIMENT OVERRIDE" not in _build_v2_cleaner_prompt(
        CORPUS_30_SPECS[0], 1000, profile=COMPRESSION_PROFILES["cleaned"]
    )
