"""Unit tests verifying the 30-project synthetic benchmark corpus."""

import os
import subprocess
import sys
from collections import Counter
from pathlib import Path

from bulky_exp.ast_guard import count_repo_non_code_lines
from bulky_exp.corpus_code import build_project_tasks
from bulky_exp.corpus_docs import write_corpus_project_snapshot
from bulky_exp.corpus_runner import _exact_mcnemar_p, _paired_stats
from bulky_exp.corpus_specs import (
    BLOAT_EXTREME,
    BLOAT_HEAVY,
    BLOAT_MEDIUM,
    CORPUS_30_SPECS,
)


def test_corpus_30_spec_balance_and_uniqueness() -> None:
    """Verify 30 unique projects split evenly across 10/10/10 bloat tiers and 5 per archetype."""
    assert len(CORPUS_30_SPECS) == 30
    assert len({s.project_id for s in CORPUS_30_SPECS}) == 30
    assert len({s.pkg_name for s in CORPUS_30_SPECS}) == 30
    assert len({s.error_base for s in CORPUS_30_SPECS}) == 30

    tier_counts = Counter(s.bloat_tier for s in CORPUS_30_SPECS)
    assert tier_counts == {BLOAT_MEDIUM: 10, BLOAT_HEAVY: 10, BLOAT_EXTREME: 10}

    arch_counts = Counter(s.archetype for s in CORPUS_30_SPECS)
    assert len(arch_counts) == 6
    assert all(count == 5 for count in arch_counts.values())


def test_corpus_bloat_tiers_hit_expected_non_code_line_bands(tmp_path: Path) -> None:
    """Verify medium (~1k), heavy (~3k), and extreme (~6k+) tiers produce distinct non-code line counts."""
    reps = [
        next(s for s in CORPUS_30_SPECS if s.bloat_tier == BLOAT_MEDIUM),
        next(s for s in CORPUS_30_SPECS if s.bloat_tier == BLOAT_HEAVY),
        next(s for s in CORPUS_30_SPECS if s.bloat_tier == BLOAT_EXTREME),
    ]
    counts = {}
    for spec in reps:
        proj_dir = tmp_path / spec.project_id
        write_corpus_project_snapshot(spec, proj_dir, include_docs=True)
        counts[spec.bloat_tier] = count_repo_non_code_lines(proj_dir)["total_non_code_lines"]

    assert 800 <= counts[BLOAT_MEDIUM] <= 1350, counts
    assert 2600 <= counts[BLOAT_HEAVY] <= 3800, counts
    assert 5600 <= counts[BLOAT_EXTREME] <= 7800, counts
    assert counts[BLOAT_MEDIUM] < counts[BLOAT_HEAVY] < counts[BLOAT_EXTREME]


def test_all_six_archetypes_pass_baseline_and_fail_hidden_evals(tmp_path: Path) -> None:
    """Verify one project per archetype passes starter baseline tests and fails both hidden evals."""
    seen_archetypes = set()
    sample_specs = []
    for spec in CORPUS_30_SPECS:
        if spec.archetype not in seen_archetypes:
            seen_archetypes.add(spec.archetype)
            sample_specs.append(spec)

    for spec in sample_specs:
        proj_dir = tmp_path / spec.project_id
        write_corpus_project_snapshot(spec, proj_dir, include_docs=True)
        env = dict(os.environ)
        env["PYTHONPATH"] = str(proj_dir / "src")

        base_res = subprocess.run(
            [sys.executable, "-m", "pytest", "-q"],
            cwd=str(proj_dir),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert base_res.returncode == 0, f"{spec.project_id} baseline failed:\n{base_res.stdout}\n{base_res.stderr}"

        t1, t2 = build_project_tasks(spec)
        for task in (t1, t2):
            eval_path = proj_dir / "tests" / task.eval_test_filename
            eval_path.write_text(task.eval_test_source, encoding="utf-8")
            eval_res = subprocess.run(
                [sys.executable, "-m", "pytest", "-q", str(eval_path)],
                cwd=str(proj_dir),
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            assert eval_res.returncode != 0, f"{spec.project_id} {task.task_slot} unexpectedly passed on starter code"
            eval_path.unlink()


def test_statistical_helpers_paired_and_mcnemar() -> None:
    """Verify paired permutation p-value, bootstrap CI, and exact McNemar helper return valid bounds."""
    stats = _paired_stats(
        before_vals=[100.0, 120.0, 110.0, 130.0, 115.0, 125.0, 105.0, 140.0],
        cleaned_vals=[70.0, 80.0, 75.0, 90.0, 82.0, 85.0, 72.0, 95.0],
    )
    assert stats["n"] == 8
    assert stats["mean_delta"] < 0
    assert stats["ci95_delta"][0] <= stats["mean_delta"] <= stats["ci95_delta"][1]
    assert 0.0 < stats["p_value"] < 0.05
    assert _exact_mcnemar_p(0, 0) == 1.0
    assert _exact_mcnemar_p(0, 10) < 0.01

