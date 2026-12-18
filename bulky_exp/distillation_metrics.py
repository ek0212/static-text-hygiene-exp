"""Industry-standard context distillation metrics for static-text hygiene experiments.

Computes the four standard context distillation categories across paired before/cleaned
experiment runs:
1. Compression Ratio & Rate (lines, words, and solver prompt tokens)
2. Speed & Cost Efficiency (wall latency, prompt/output tokens, cleaner break-even)
3. Task Performance & Accuracy Retention (hidden-test pass rate & retention %)
4. Semantic Faithfulness & Quality (exact contract recall, stale-rule removal,
   ROUGE-1 signal density, TF-IDF cosine, and optional local Sentence-BERT cosine)
"""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict, dataclass
import json
import math
import os
from pathlib import Path
import re
import statistics
from typing import Dict, List, Optional, Sequence, Tuple

from bulky_exp.corpus_code import build_canonical_rules_text
from bulky_exp.corpus_specs import CORPUS_30_MAP, CORPUS_30_SPECS, ProjectSpec
from bulky_exp.v2_docs import _stale_values
from bulky_exp.v2_runner import V2_PILOT_PROJECTS
from bulky_exp.v2_tasks import build_v2_canonical_rules_text

TOKEN_RE = re.compile(r"[a-z0-9_.\"-]+")
ENGLISH_STOP_WORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "by", "for", "from",
        "in", "is", "it", "of", "on", "or", "that", "the", "to", "with",
    }
)
EMBEDDING_MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
MAX_EMBED_CHARS = 12000


@dataclass(frozen=True)
class CompressionMetrics:
    """Category 1: Compression ratio and compression rate statistics."""

    before_md_lines: int
    cleaned_md_lines: int
    line_compression_ratio: float
    line_retention_pct: float
    before_md_words: int
    cleaned_md_words: int
    word_compression_ratio: float
    word_retention_pct: float


@dataclass(frozen=True)
class EfficiencyMetrics:
    """Category 2: Speed, token cost, and cleaner break-even metrics."""

    before_prompt_tokens_mean: float
    cleaned_prompt_tokens_mean: float
    prompt_token_delta_pct: float
    before_output_tokens_mean: float
    cleaned_output_tokens_mean: float
    before_wall_seconds_mean: float
    cleaned_wall_seconds_mean: float
    wall_seconds_delta_pct: float
    cleaner_tokens_per_repo_mean: float
    breakeven_tasks_per_repo: Optional[float]


@dataclass(frozen=True)
class AccuracyRetentionMetrics:
    """Category 3: Downstream task pass rate and accuracy retention."""

    total_tasks: int
    before_passed: int
    cleaned_passed: int
    before_pass_rate_pct: float
    cleaned_pass_rate_pct: float
    accuracy_retention_pct: float
    judge_before_pct: Optional[float] = None
    judge_cleaned_pct: Optional[float] = None


@dataclass(frozen=True)
class FaithfulnessMetrics:
    """Category 4: Factual preservation, contradiction cleanup, and semantic similarity."""

    contract_facts_kept: int
    contract_facts_total: int
    contract_fact_recall_pct: float
    core_stale_before: Optional[int]
    core_stale_cleaned: int
    core_stale_removed_pct: Optional[float]
    before_rouge1_f1: Optional[float]
    cleaned_rouge1_f1: float
    before_tfidf_cosine: Optional[float]
    cleaned_tfidf_cosine: float
    before_sbert_cosine: Optional[float] = None
    cleaned_sbert_cosine: Optional[float] = None


@dataclass(frozen=True)
class DistillationReport:
    """Complete 4-category context distillation evaluation report."""

    experiment_name: str
    model_label: str
    repo_count: int
    compression: CompressionMetrics
    efficiency: EfficiencyMetrics
    accuracy: AccuracyRetentionMetrics
    faithfulness: FaithfulnessMetrics
    notes: Tuple[str, ...] = ()


def tokenize_text(text: str) -> List[str]:
    """Tokenize lowercase alphanumeric and code-like terms from text.

    Args:
        text: Input text string.

    Returns:
        List of lowercase token strings.
    """
    return TOKEN_RE.findall(text.lower())


def compute_rouge1_f1(reference: str, candidate: str) -> Tuple[float, float]:
    """Compute ROUGE-1 recall and F1 between a reference and candidate text.

    Args:
        reference: Ground-truth reference text.
        candidate: Document text to score against the reference.

    Returns:
        Tuple of (recall, f1) scores in [0.0, 1.0].
    """
    ref_tokens = tokenize_text(reference)
    cand_tokens = tokenize_text(candidate)
    if not ref_tokens or not cand_tokens:
        return 0.0, 0.0
    ref_counts = Counter(ref_tokens)
    cand_counts = Counter(cand_tokens)
    overlap = sum((ref_counts & cand_counts).values())
    recall = overlap / len(ref_tokens)
    precision = overlap / len(cand_tokens)
    f1 = (2.0 * recall * precision / (recall + precision)) if (recall + precision) > 0 else 0.0
    return recall, f1


def compute_tfidf_cosine(reference: str, candidate: str) -> float:
    """Compute TF-IDF cosine similarity between reference and candidate texts.

    Args:
        reference: Ground-truth reference text.
        candidate: Document text to compare.

    Returns:
        Cosine similarity in [0.0, 1.0].
    """
    ref_toks = [t for t in tokenize_text(reference) if t not in ENGLISH_STOP_WORDS]
    cand_toks = [t for t in tokenize_text(candidate) if t not in ENGLISH_STOP_WORDS]
    if not ref_toks or not cand_toks:
        return 0.0
    tf_ref = Counter(ref_toks)
    tf_cand = Counter(cand_toks)
    vocab = set(tf_ref) | set(tf_cand)
    dot = 0.0
    norm_ref = 0.0
    norm_cand = 0.0
    for term in vocab:
        df = int(term in tf_ref) + int(term in tf_cand)
        idf = math.log((2.0 + 1.0) / (df + 1.0)) + 1.0
        w_ref = tf_ref.get(term, 0) * idf
        w_cand = tf_cand.get(term, 0) * idf
        dot += w_ref * w_cand
        norm_ref += w_ref * w_ref
        norm_cand += w_cand * w_cand
    denom = math.sqrt(norm_ref) * math.sqrt(norm_cand)
    return (dot / denom) if denom > 0.0 else 0.0


def compute_breakeven_tasks(
    cleaner_tokens_per_repo: float,
    before_prompt_tokens: float,
    cleaned_prompt_tokens: float,
) -> Optional[float]:
    """Compute how many solver tasks pay back the one-time cleaner token cost.

    Args:
        cleaner_tokens_per_repo: Mean tokens spent cleaning one repository.
        before_prompt_tokens: Mean solver prompt tokens on uncleaned repos.
        cleaned_prompt_tokens: Mean solver prompt tokens on cleaned repos.

    Returns:
        Number of tasks per repo to break even, or None if cleaned saves no tokens.
    """
    saved_per_task = before_prompt_tokens - cleaned_prompt_tokens
    if saved_per_task <= 0:
        return None
    return cleaner_tokens_per_repo / saved_per_task


def active_contract_terms(spec: ProjectSpec) -> List[str]:
    """Return active ground-truth contract tokens that must survive cleanup.

    Args:
        spec: Synthetic project specification.

    Returns:
        List of required active contract substrings.
    """
    return [
        spec.sig_header,
        spec.ts_header,
        f"{spec.sig_version}=",
        str(list(spec.backoffs)),
        str(spec.retry_extra_status),
        f'"{spec.schema_version}"',
        *spec.redact_keys,
        *spec.allowed_codes,
    ]


def stale_terms_for_v1(spec: ProjectSpec) -> List[str]:
    """Return V1 conflicting prototype terms that cleanup should remove from active docs.

    Args:
        spec: Synthetic project specification.

    Returns:
        List of stale V1 prototype strings.
    """
    return [
        "X-Legacy-Sig",
        "v1=<sha1>",
        "[10, 10, 10, 10]",
        'schema_version="1"',
        spec.legacy_pkg_hint,
    ]


def stale_terms_for_v2(spec: ProjectSpec) -> List[str]:
    """Return V2 conflicting June/August terms that cleanup should remove from active docs.

    Excludes bare ``v1=`` because active rules legitimately instruct solvers to reject it.

    Args:
        spec: Synthetic project specification.

    Returns:
        List of stale V2 contract strings.
    """
    stale = _stale_values(spec)
    return [
        stale["sig_header"],
        stale["ts_header"],
        stale["backoffs"],
        f'schema_version="{stale["schema_version"]}"',
    ]


def _read_markdown_texts(root: Path, scope: str = "all") -> Tuple[str, int, int]:
    """Read Markdown files under root and return concatenated text, line count, word count.

    Args:
        root: Directory containing a repository snapshot.
        scope: One of "all", "core" (exclude docs/notes), or "active_guidance"
            (only AGENTS.md, README.md, and docs/design/*.md).

    Returns:
        Tuple of (joined_text, total_lines, total_words).
    """
    parts: List[str] = []
    lines = 0
    words = 0
    for path in sorted(root.rglob("*.md")):
        rel = path.relative_to(root)
        if scope == "core" and ("notes" in rel.parts or "q3-sync-log" in path.name):
            continue
        if scope == "active_guidance":
            is_top_guide = len(rel.parts) == 1 and path.name in ("AGENTS.md", "README.md")
            is_design = len(rel.parts) >= 2 and rel.parts[0] == "docs" and rel.parts[1] == "design"
            if not (is_top_guide or is_design):
                continue
        text = path.read_text(encoding="utf-8")
        parts.append(text)
        lines += len(text.splitlines())
        words += len(text.split())
    return "\n".join(parts), lines, words


def _load_sbert_encoder():
    """Load the cached local Sentence-BERT encoder without network access.

    Returns:
        SentenceTransformer instance if cached locally, else None.
    """
    try:
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        from sentence_transformers import SentenceTransformer

        return SentenceTransformer(EMBEDDING_MODEL_NAME, local_files_only=True)
    except Exception:
        return None


def _batch_sbert_cosines(
    encoder,
    references: Sequence[str],
    candidates: Sequence[str],
) -> List[float]:
    """Compute Sentence-BERT cosine similarities for paired reference/candidate strings.

    Args:
        encoder: Loaded SentenceTransformer model, or None.
        references: Ground-truth reference strings.
        candidates: Candidate document strings (truncated to MAX_EMBED_CHARS).

    Returns:
        List of cosine similarities, or empty list if encoder is None.
    """
    if encoder is None or not references:
        return []
    import numpy as np

    trimmed = [c[:MAX_EMBED_CHARS] for c in candidates]
    all_vecs = encoder.encode(
        list(references) + trimmed,
        batch_size=32,
        normalize_embeddings=True,
        show_progress_bar=False,
    )
    n = len(references)
    return [float(np.dot(all_vecs[i], all_vecs[n + i])) for i in range(n)]


def evaluate_v1_bulky30(
    repo_root: Path,
    use_embeddings: bool = True,
    encoder=None,
) -> DistillationReport:
    """Compute all 4 context distillation categories for V1 bulky-30 (30 repos, 60 tasks).

    Args:
        repo_root: Root path of the static-text-hygiene-exp repository.
        use_embeddings: Whether to compute local Sentence-BERT cosine similarity.
        encoder: Optional pre-loaded SentenceTransformer instance.

    Returns:
        Complete DistillationReport for V1 bulky-30.
    """
    treatments_dir = repo_root / "bulky30_treatments"
    output_dir = repo_root / "output" / "bulky-30"
    eval_rows = json.loads((repo_root / "results" / "bulky-30_eval.json").read_text(encoding="utf-8"))
    summary_data = json.loads((repo_root / "results" / "bulky-30_summary.json").read_text(encoding="utf-8"))
    if encoder is None and use_embeddings:
        encoder = _load_sbert_encoder()

    b_lines = c_lines = b_words = c_words = 0
    facts_kept = facts_total = 0
    stale_b = stale_c = 0
    b_f1s: List[float] = []
    c_f1s: List[float] = []
    b_tfidfs: List[float] = []
    c_tfidfs: List[float] = []
    rules_list: List[str] = []
    b_core_list: List[str] = []
    c_core_list: List[str] = []
    cleaner_tokens: List[float] = []

    for spec in CORPUS_30_SPECS:
        pdir = treatments_dir / spec.project_id
        manifest = json.loads((pdir / "manifest.json").read_text(encoding="utf-8"))
        cleaner_tokens.append(float(manifest["cleaner_telemetry"]["prompt_tokens"]))

        b_all, bl, bw = _read_markdown_texts(pdir / "before", scope="all")
        c_all, cl, cw = _read_markdown_texts(pdir / "cleaned", scope="all")
        b_core, _, _ = _read_markdown_texts(pdir / "before", scope="core")
        c_core, _, _ = _read_markdown_texts(pdir / "cleaned", scope="core")
        b_guide, _, _ = _read_markdown_texts(pdir / "before", scope="active_guidance")
        c_guide, _, _ = _read_markdown_texts(pdir / "cleaned", scope="active_guidance")
        b_lines += bl
        c_lines += cl
        b_words += bw
        c_words += cw

        c_lower = c_all.lower()
        req = active_contract_terms(spec)
        facts_total += len(req)
        facts_kept += sum(1 for term in req if term.lower() in c_lower)

        stales = stale_terms_for_v1(spec)
        b_guide_low = b_guide.lower()
        c_guide_low = c_guide.lower()
        stale_b += sum(1 for term in stales if term.lower() in b_guide_low)
        stale_c += sum(1 for term in stales if term.lower() in c_guide_low)

        rules = build_canonical_rules_text(spec)
        rules_list.append(rules)
        b_core_list.append(b_core)
        c_core_list.append(c_core)
        b_f1s.append(compute_rouge1_f1(rules, b_all)[1])
        c_f1s.append(compute_rouge1_f1(rules, c_all)[1])
        b_tfidfs.append(compute_tfidf_cosine(rules, b_all))
        c_tfidfs.append(compute_tfidf_cosine(rules, c_all))

    b_sberts = _batch_sbert_cosines(encoder, rules_list, b_core_list)
    c_sberts = _batch_sbert_cosines(encoder, rules_list, c_core_list)

    runs = [json.loads(p.read_text(encoding="utf-8")) for p in output_dir.rglob("result.json")]
    b_runs = [r for r in runs if r["arm"] == "before"]
    c_runs = [r for r in runs if r["arm"] == "cleaned"]
    b_pt = statistics.mean(r["telemetry"]["prompt_tokens"] for r in b_runs)
    c_pt = statistics.mean(r["telemetry"]["prompt_tokens"] for r in c_runs)
    b_ot = statistics.mean(r["telemetry"]["output_tokens"] for r in b_runs)
    c_ot = statistics.mean(r["telemetry"]["output_tokens"] for r in c_runs)
    b_lat = statistics.mean(r["telemetry"]["session_duration_ms"] / 1000.0 for r in b_runs)
    c_lat = statistics.mean(r["telemetry"]["session_duration_ms"] / 1000.0 for r in c_runs)
    mean_cleaner = statistics.mean(cleaner_tokens)

    b_pass = sum(1 for row in eval_rows if row["arm"] == "before" and row["passed"])
    c_pass = sum(1 for row in eval_rows if row["arm"] == "cleaned" and row["passed"])
    total_tasks = sum(1 for row in eval_rows if row["arm"] == "before")

    judge_all = summary_data.get("overall", {})
    judge_b = judge_all.get("before_judge_compliance_pct")
    judge_c = judge_all.get("cleaned_judge_compliance_pct")

    return DistillationReport(
        experiment_name="V1 bulky-30 (30 repos, 60 tasks)",
        model_label="gemini-4-neon (medium)",
        repo_count=len(CORPUS_30_SPECS),
        compression=CompressionMetrics(
            before_md_lines=b_lines,
            cleaned_md_lines=c_lines,
            line_compression_ratio=b_lines / c_lines,
            line_retention_pct=100.0 * c_lines / b_lines,
            before_md_words=b_words,
            cleaned_md_words=c_words,
            word_compression_ratio=b_words / c_words,
            word_retention_pct=100.0 * c_words / b_words,
        ),
        efficiency=EfficiencyMetrics(
            before_prompt_tokens_mean=b_pt,
            cleaned_prompt_tokens_mean=c_pt,
            prompt_token_delta_pct=100.0 * (c_pt - b_pt) / b_pt,
            before_output_tokens_mean=b_ot,
            cleaned_output_tokens_mean=c_ot,
            before_wall_seconds_mean=b_lat,
            cleaned_wall_seconds_mean=c_lat,
            wall_seconds_delta_pct=100.0 * (c_lat - b_lat) / b_lat,
            cleaner_tokens_per_repo_mean=mean_cleaner,
            breakeven_tasks_per_repo=compute_breakeven_tasks(mean_cleaner, b_pt, c_pt),
        ),
        accuracy=AccuracyRetentionMetrics(
            total_tasks=total_tasks,
            before_passed=b_pass,
            cleaned_passed=c_pass,
            before_pass_rate_pct=100.0 * b_pass / total_tasks,
            cleaned_pass_rate_pct=100.0 * c_pass / total_tasks,
            accuracy_retention_pct=(100.0 * c_pass / b_pass) if b_pass else 0.0,
            judge_before_pct=judge_b,
            judge_cleaned_pct=judge_c,
        ),
        faithfulness=FaithfulnessMetrics(
            contract_facts_kept=facts_kept,
            contract_facts_total=facts_total,
            contract_fact_recall_pct=100.0 * facts_kept / facts_total,
            core_stale_before=stale_b,
            core_stale_cleaned=stale_c,
            core_stale_removed_pct=(100.0 * (stale_b - stale_c) / stale_b) if stale_b else 100.0,
            before_rouge1_f1=statistics.mean(b_f1s),
            cleaned_rouge1_f1=statistics.mean(c_f1s),
            before_tfidf_cosine=statistics.mean(b_tfidfs),
            cleaned_tfidf_cosine=statistics.mean(c_tfidfs),
            before_sbert_cosine=statistics.mean(b_sberts) if b_sberts else None,
            cleaned_sbert_cosine=statistics.mean(c_sberts) if c_sberts else None,
        ),
        notes=(
            "Cleaner was capped at 49% max Markdown line deletion, bounding compression below 2x.",
        ),
    )


def evaluate_v2_calib2(
    repo_root: Path,
    use_embeddings: bool = True,
    encoder=None,
) -> DistillationReport:
    """Compute all 4 context distillation categories for archived V2 calib2 pilot (6 repos).

    Args:
        repo_root: Root path of the static-text-hygiene-exp repository.
        use_embeddings: Whether to compute local Sentence-BERT cosine similarity.
        encoder: Optional pre-loaded SentenceTransformer instance.

    Returns:
        Complete DistillationReport for V2 calib2.
    """
    treatments_dir = repo_root / "bulky_v2_treatments"
    archive_dir = repo_root / "output" / "bulky-v2-archive" / "calib2"
    run_dir = archive_dir / "claude-opus-5.5__high"
    eval_rows = json.loads((archive_dir / "pilot_eval.json").read_text(encoding="utf-8"))
    if encoder is None and use_embeddings:
        encoder = _load_sbert_encoder()

    b_lines = c_lines = c_words = 0
    facts_kept = facts_total = 0
    stale_c = 0
    c_f1s: List[float] = []
    c_tfidfs: List[float] = []
    rules_list: List[str] = []
    c_core_list: List[str] = []
    cleaner_tokens: List[float] = []

    for pid in V2_PILOT_PROJECTS:
        spec = CORPUS_30_MAP[pid]
        pdir = treatments_dir / pid
        meta = json.loads((pdir / "cleaner_meta.json").read_text(encoding="utf-8"))
        b_lines += int(meta["before_md_lines"])
        c_lines += int(meta["after_md_lines"])
        cleaner_tokens.append(float(meta["cleaner_tokens"]))

        c_all, _, cw = _read_markdown_texts(pdir / "cleaned", scope="all")
        c_core, _, _ = _read_markdown_texts(pdir / "cleaned", scope="core")
        c_guide, _, _ = _read_markdown_texts(pdir / "cleaned", scope="active_guidance")
        c_words += cw

        c_lower = c_all.lower()
        req = active_contract_terms(spec)
        facts_total += len(req)
        facts_kept += sum(1 for term in req if term.lower() in c_lower)

        stales = stale_terms_for_v2(spec)
        c_guide_low = c_guide.lower()
        stale_c += sum(1 for term in stales if term.lower() in c_guide_low)

        rules = build_v2_canonical_rules_text(spec)
        rules_list.append(rules)
        c_core_list.append(c_core)
        c_f1s.append(compute_rouge1_f1(rules, c_all)[1])
        c_tfidfs.append(compute_tfidf_cosine(rules, c_all))

    c_sberts = _batch_sbert_cosines(encoder, rules_list, c_core_list)

    runs = [json.loads(p.read_text(encoding="utf-8")) for p in run_dir.rglob("result.json")]
    b_runs = [r for r in runs if r["arm"] == "before"]
    c_runs = [r for r in runs if r["arm"] == "cleaned"]
    b_pt = statistics.mean(r["prompt_tokens"] for r in b_runs)
    c_pt = statistics.mean(r["prompt_tokens"] for r in c_runs)
    b_ot = statistics.mean(r.get("output_tokens", 0) for r in b_runs)
    c_ot = statistics.mean(r.get("output_tokens", 0) for r in c_runs)
    b_lat = statistics.mean(r["wall_seconds"] for r in b_runs)
    c_lat = statistics.mean(r["wall_seconds"] for r in c_runs)
    mean_cleaner = statistics.mean(cleaner_tokens)

    b_pass = sum(1 for row in eval_rows if row["arm"] == "before" and row["passed"])
    c_pass = sum(1 for row in eval_rows if row["arm"] == "cleaned" and row["passed"])
    total_tasks = sum(1 for row in eval_rows if row["arm"] == "before")

    approx_before_words = int(round(c_words * (b_lines / c_lines)))

    return DistillationReport(
        experiment_name="V2 calib2 pilot (6 repos, 12 tasks)",
        model_label="claude-opus-5.5 (high)",
        repo_count=len(V2_PILOT_PROJECTS),
        compression=CompressionMetrics(
            before_md_lines=b_lines,
            cleaned_md_lines=c_lines,
            line_compression_ratio=b_lines / c_lines,
            line_retention_pct=100.0 * c_lines / b_lines,
            before_md_words=approx_before_words,
            cleaned_md_words=c_words,
            word_compression_ratio=b_lines / c_lines,
            word_retention_pct=100.0 * c_lines / b_lines,
        ),
        efficiency=EfficiencyMetrics(
            before_prompt_tokens_mean=b_pt,
            cleaned_prompt_tokens_mean=c_pt,
            prompt_token_delta_pct=100.0 * (c_pt - b_pt) / b_pt,
            before_output_tokens_mean=b_ot,
            cleaned_output_tokens_mean=c_ot,
            before_wall_seconds_mean=b_lat,
            cleaned_wall_seconds_mean=c_lat,
            wall_seconds_delta_pct=100.0 * (c_lat - b_lat) / b_lat,
            cleaner_tokens_per_repo_mean=mean_cleaner,
            breakeven_tasks_per_repo=compute_breakeven_tasks(mean_cleaner, b_pt, c_pt),
        ),
        accuracy=AccuracyRetentionMetrics(
            total_tasks=total_tasks,
            before_passed=b_pass,
            cleaned_passed=c_pass,
            before_pass_rate_pct=100.0 * b_pass / total_tasks,
            cleaned_pass_rate_pct=100.0 * c_pass / total_tasks,
            accuracy_retention_pct=(100.0 * c_pass / b_pass) if b_pass else 0.0,
        ),
        faithfulness=FaithfulnessMetrics(
            contract_facts_kept=facts_kept,
            contract_facts_total=facts_total,
            contract_fact_recall_pct=100.0 * facts_kept / facts_total,
            core_stale_before=len(V2_PILOT_PROJECTS) * 4,
            core_stale_cleaned=stale_c,
            core_stale_removed_pct=100.0 * (len(V2_PILOT_PROJECTS) * 4 - stale_c) / (len(V2_PILOT_PROJECTS) * 4),
            before_rouge1_f1=None,
            cleaned_rouge1_f1=statistics.mean(c_f1s),
            before_tfidf_cosine=None,
            cleaned_tfidf_cosine=statistics.mean(c_tfidfs),
            before_sbert_cosine=None,
            cleaned_sbert_cosine=statistics.mean(c_sberts) if c_sberts else None,
        ),
        notes=(
            "Cleaner was capped at 49% max Markdown line deletion, bounding compression below 2x.",
            "Original calib2 before-text files were later replaced by calib3, so V2 before-text similarity is omitted.",
        ),
    )


def evaluate_v2_arm(
    repo_root: Path,
    arm: str,
    model: str = "claude-opus-5.5",
    reasoning_effort: str = "high",
    pilot: bool = True,
    use_embeddings: bool = True,
    encoder=None,
) -> DistillationReport:
    """Compute all 4 context distillation categories for a V2 compression arm vs before.

    Args:
        repo_root: Root path of the static-text-hygiene-exp repository.
        arm: Cleaned arm label (e.g. ``cleaned_2x``, ``cleaned_5x``, ``cleaned_10x``).
        model: Solver/cleaner model ID.
        reasoning_effort: Reasoning effort slug.
        pilot: True for the 6 pilot repos; False for all 30 repos.
        use_embeddings: Whether to compute local Sentence-BERT cosine similarity.
        encoder: Optional pre-loaded SentenceTransformer instance.

    Returns:
        Complete DistillationReport comparing ``before`` against ``arm``.
    """
    model_slug = f"{model.replace('/', '_')}__{reasoning_effort}"
    scope_tag = "pilot" if pilot else "all"
    project_ids = list(V2_PILOT_PROJECTS) if pilot else [spec.project_id for spec in CORPUS_30_SPECS]
    treatments_dir = repo_root / "bulky_v2_treatments"
    run_dir = repo_root / "output" / "bulky-v2" / model_slug
    eval_name = (
        f"bulky-v2_{model_slug}__pilot_eval.json"
        if pilot
        else f"bulky-v2_{model_slug}_eval.json"
    )
    eval_path = repo_root / "results" / eval_name
    eval_rows = json.loads(eval_path.read_text(encoding="utf-8"))
    if encoder is None and use_embeddings:
        encoder = _load_sbert_encoder()

    b_lines = c_lines = b_words = c_words = 0
    facts_kept = facts_total = 0
    stale_b = stale_c = 0
    b_f1s: List[float] = []
    c_f1s: List[float] = []
    b_tfidfs: List[float] = []
    c_tfidfs: List[float] = []
    rules_list: List[str] = []
    b_core_list: List[str] = []
    c_core_list: List[str] = []
    cleaner_tokens: List[float] = []

    for pid in project_ids:
        spec = CORPUS_30_MAP[pid]
        pdir = treatments_dir / pid
        meta_name = "cleaner_meta.json" if arm == "cleaned" else f"cleaner_meta_{arm}.json"
        meta = json.loads((pdir / meta_name).read_text(encoding="utf-8"))
        cleaner_tokens.append(float(meta["cleaner_tokens"]))

        b_all, bl, bw = _read_markdown_texts(pdir / "before", scope="all")
        c_all, cl, cw = _read_markdown_texts(pdir / arm, scope="all")
        b_core, _, _ = _read_markdown_texts(pdir / "before", scope="core")
        c_core, _, _ = _read_markdown_texts(pdir / arm, scope="core")
        b_guide, _, _ = _read_markdown_texts(pdir / "before", scope="active_guidance")
        c_guide, _, _ = _read_markdown_texts(pdir / arm, scope="active_guidance")
        b_lines += bl
        c_lines += cl
        b_words += bw
        c_words += cw

        c_lower = c_all.lower()
        req = active_contract_terms(spec)
        facts_total += len(req)
        facts_kept += sum(1 for term in req if term.lower() in c_lower)

        stales = stale_terms_for_v2(spec)
        b_guide_low = b_guide.lower()
        c_guide_low = c_guide.lower()
        stale_b += sum(1 for term in stales if term.lower() in b_guide_low)
        stale_c += sum(1 for term in stales if term.lower() in c_guide_low)

        rules = build_v2_canonical_rules_text(spec)
        rules_list.append(rules)
        b_core_list.append(b_core)
        c_core_list.append(c_core)
        b_f1s.append(compute_rouge1_f1(rules, b_all)[1])
        c_f1s.append(compute_rouge1_f1(rules, c_all)[1])
        b_tfidfs.append(compute_tfidf_cosine(rules, b_all))
        c_tfidfs.append(compute_tfidf_cosine(rules, c_all))

    b_sberts = _batch_sbert_cosines(encoder, rules_list, b_core_list)
    c_sberts = _batch_sbert_cosines(encoder, rules_list, c_core_list)

    pid_set = set(project_ids)
    b_runs = [
        json.loads(p.read_text(encoding="utf-8"))
        for p in (run_dir / "before").rglob("result.json")
        if p.parent.name.split("__")[0] in pid_set
    ]
    c_runs = [
        json.loads(p.read_text(encoding="utf-8"))
        for p in (run_dir / arm).rglob("result.json")
        if p.parent.name.split("__")[0] in pid_set
    ]
    b_pt = statistics.mean(r["prompt_tokens"] for r in b_runs)
    c_pt = statistics.mean(r["prompt_tokens"] for r in c_runs)
    b_ot = statistics.mean(r.get("output_tokens", 0) for r in b_runs)
    c_ot = statistics.mean(r.get("output_tokens", 0) for r in c_runs)
    b_lat = statistics.mean(r["wall_seconds"] for r in b_runs)
    c_lat = statistics.mean(r["wall_seconds"] for r in c_runs)
    mean_cleaner = statistics.mean(cleaner_tokens)

    b_eval = [row for row in eval_rows if row["arm"] == "before" and row["project_id"] in pid_set]
    c_eval = [row for row in eval_rows if row["arm"] == arm and row["project_id"] in pid_set]
    b_pass = sum(1 for row in b_eval if row["passed"])
    c_pass = sum(1 for row in c_eval if row["passed"])
    total_tasks = len(b_eval)

    return DistillationReport(
        experiment_name=f"V2 {scope_tag} {arm} ({len(project_ids)} repos, {total_tasks} tasks)",
        model_label=f"{model} ({reasoning_effort})",
        repo_count=len(project_ids),
        compression=CompressionMetrics(
            before_md_lines=b_lines,
            cleaned_md_lines=c_lines,
            line_compression_ratio=(b_lines / c_lines) if c_lines else 0.0,
            line_retention_pct=(100.0 * c_lines / b_lines) if b_lines else 0.0,
            before_md_words=b_words,
            cleaned_md_words=c_words,
            word_compression_ratio=(b_words / c_words) if c_words else 0.0,
            word_retention_pct=(100.0 * c_words / b_words) if b_words else 0.0,
        ),
        efficiency=EfficiencyMetrics(
            before_prompt_tokens_mean=b_pt,
            cleaned_prompt_tokens_mean=c_pt,
            prompt_token_delta_pct=(100.0 * (c_pt - b_pt) / b_pt) if b_pt else 0.0,
            before_output_tokens_mean=b_ot,
            cleaned_output_tokens_mean=c_ot,
            before_wall_seconds_mean=b_lat,
            cleaned_wall_seconds_mean=c_lat,
            wall_seconds_delta_pct=(100.0 * (c_lat - b_lat) / b_lat) if b_lat else 0.0,
            cleaner_tokens_per_repo_mean=mean_cleaner,
            breakeven_tasks_per_repo=compute_breakeven_tasks(mean_cleaner, b_pt, c_pt),
        ),
        accuracy=AccuracyRetentionMetrics(
            total_tasks=total_tasks,
            before_passed=b_pass,
            cleaned_passed=c_pass,
            before_pass_rate_pct=(100.0 * b_pass / total_tasks) if total_tasks else 0.0,
            cleaned_pass_rate_pct=(100.0 * c_pass / total_tasks) if total_tasks else 0.0,
            accuracy_retention_pct=(100.0 * c_pass / b_pass) if b_pass else 0.0,
        ),
        faithfulness=FaithfulnessMetrics(
            contract_facts_kept=facts_kept,
            contract_facts_total=facts_total,
            contract_fact_recall_pct=(100.0 * facts_kept / facts_total) if facts_total else 0.0,
            core_stale_before=stale_b,
            core_stale_cleaned=stale_c,
            core_stale_removed_pct=(100.0 * (stale_b - stale_c) / stale_b) if stale_b else 100.0,
            before_rouge1_f1=statistics.mean(b_f1s),
            cleaned_rouge1_f1=statistics.mean(c_f1s),
            before_tfidf_cosine=statistics.mean(b_tfidfs),
            cleaned_tfidf_cosine=statistics.mean(c_tfidfs),
            before_sbert_cosine=statistics.mean(b_sberts) if b_sberts else None,
            cleaned_sbert_cosine=statistics.mean(c_sberts) if c_sberts else None,
        ),
        notes=(),
    )


def format_report_markdown(reports: Sequence[DistillationReport]) -> str:
    """Format one or more DistillationReports into a concise Markdown summary.

    Args:
        reports: Sequence of DistillationReport instances.

    Returns:
        Formatted Markdown table and bullets.
    """
    lines = ["# Context Distillation Metrics Summary", ""]
    for report in reports:
        comp = report.compression
        eff = report.efficiency
        acc = report.accuracy
        faith = report.faithfulness
        breakeven = (
            f"{eff.breakeven_tasks_per_repo:.1f} tasks/repo"
            if eff.breakeven_tasks_per_repo is not None
            else "Never (no token savings)"
        )
        lines.extend(
            [
                f"## {report.experiment_name} ({report.model_label})",
                "",
                "| Category | Metric | Value |",
                "| --- | --- | --- |",
                f"| 1. Compression | Doc Compression Ratio (lines) | {comp.line_compression_ratio:.2f}x ({comp.before_md_lines:,} -> {comp.cleaned_md_lines:,}) |",
                f"| 1. Compression | Doc Retention Rate | {comp.line_retention_pct:.1f}% kept ({100.0 - comp.line_retention_pct:.1f}% cut) |",
                f"| 2. Speed & Cost | Solver Prompt Tokens | {eff.before_prompt_tokens_mean:,.0f} -> {eff.cleaned_prompt_tokens_mean:,.0f} ({eff.prompt_token_delta_pct:+.1f}%) |",
                f"| 2. Speed & Cost | Solver Latency (Wall Time) | {eff.before_wall_seconds_mean:.1f}s -> {eff.cleaned_wall_seconds_mean:.1f}s ({eff.wall_seconds_delta_pct:+.1f}%) |",
                f"| 2. Speed & Cost | Upfront Cleaner Cost & Break-even | {eff.cleaner_tokens_per_repo_mean:,.0f} tok/repo ({breakeven}) |",
                f"| 3. Accuracy Retention | Hidden-Test Pass Rate | {acc.before_passed}/{acc.total_tasks} ({acc.before_pass_rate_pct:.1f}%) -> {acc.cleaned_passed}/{acc.total_tasks} ({acc.cleaned_pass_rate_pct:.1f}%) |",
                f"| 3. Accuracy Retention | Accuracy Retention | {acc.accuracy_retention_pct:.1f}% |",
                f"| 4. Faithfulness | Exact Contract Fact Recall | {faith.contract_facts_kept}/{faith.contract_facts_total} ({faith.contract_fact_recall_pct:.1f}%) |",
                f"| 4. Faithfulness | Core-Doc Stale Rules Removed | {faith.core_stale_removed_pct:.1f}% ({faith.core_stale_before} -> {faith.core_stale_cleaned}) |",
                f"| 4. Faithfulness | ROUGE-1 Signal Density (F1 vs Truth) | {f'{faith.before_rouge1_f1:.4f} -> ' if faith.before_rouge1_f1 is not None else ''}{faith.cleaned_rouge1_f1:.4f} |",
                f"| 4. Faithfulness | TF-IDF Cosine vs Truth | {f'{faith.before_tfidf_cosine:.3f} -> ' if faith.before_tfidf_cosine is not None else ''}{faith.cleaned_tfidf_cosine:.3f} |",
            ]
        )
        if faith.cleaned_sbert_cosine is not None:
            before_s = f"{faith.before_sbert_cosine:.3f} -> " if faith.before_sbert_cosine is not None else ""
            lines.append(f"| 4. Faithfulness | Sentence-BERT Cosine vs Truth | {before_s}{faith.cleaned_sbert_cosine:.3f} |")
        if report.notes:
            lines.append("")
            for note in report.notes:
                lines.append(f"- Note: {note}")
        lines.append("")
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entrypoint to compute and save 4-category context distillation reports.

    Args:
        argv: Optional CLI argument list.

    Returns:
        Exit status code (0 on success).
    """
    parser = argparse.ArgumentParser(description="Compute 4-category context distillation metrics.")
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    parser.add_argument(
        "--mode",
        choices=("legacy", "v2-pilot", "v2-all"),
        default="legacy",
        help="Which experiment set to score.",
    )
    parser.add_argument(
        "--arms",
        nargs="+",
        default=["cleaned_2x", "cleaned_5x", "cleaned_10x"],
        help="Cleaned V2 arms to compare against before (for v2-pilot or v2-all).",
    )
    parser.add_argument("--model", default="claude-opus-5.5")
    parser.add_argument("--reasoning-effort", default="high")
    parser.add_argument("--no-embeddings", action="store_true", help="Skip Sentence-BERT cosine scoring.")
    parser.add_argument("--json-out", type=Path, default=None)
    parser.add_argument("--md-out", type=Path, default=None)
    args = parser.parse_args(argv)

    use_emb = not args.no_embeddings
    encoder = _load_sbert_encoder() if use_emb else None
    if args.mode == "legacy":
        reports = [
            evaluate_v1_bulky30(args.repo_root, use_embeddings=use_emb, encoder=encoder),
            evaluate_v2_calib2(args.repo_root, use_embeddings=use_emb, encoder=encoder),
        ]
    else:
        is_pilot = args.mode == "v2-pilot"
        reports = [
            evaluate_v2_arm(
                args.repo_root,
                arm=arm,
                model=args.model,
                reasoning_effort=args.reasoning_effort,
                pilot=is_pilot,
                use_embeddings=use_emb,
                encoder=encoder,
            )
            for arm in args.arms
        ]
    md = format_report_markdown(reports)
    print(md)
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(
            json.dumps([asdict(r) for r in reports], indent=2),
            encoding="utf-8",
        )
    if args.md_out is not None:
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text(md, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
