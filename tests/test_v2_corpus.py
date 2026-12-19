"""Focused unit tests for Experiment v2 (`bulky-v2`) tasks, unmarked-staleness docs, and runner helpers."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from bulky_exp.corpus_specs import BLOAT_EXTREME, BLOAT_HEAVY, BLOAT_MEDIUM, CORPUS_30_MAP, CORPUS_30_SPECS
from bulky_exp.hard_tasks import build_hard_project_task
from bulky_exp.v2_docs import build_v2_project_docs, write_v2_project_snapshot
from bulky_exp.v2_runner import (
    COMPRESSION_PROFILES,
    V2_PILOT_PROJECTS,
    _build_v2_cleaner_prompt,
    _exact_sign_test_p,
    _count_markdown_lines,
    _missing_active_contract_terms,
    decode_pairwise_winner,
    default_judge_for_solver,
    parse_pairwise_json,
)
from bulky_exp.v2_tasks import build_v2_project_tasks
from experiment.constants import SKILL_CAP_PLACEHOLDER, SKILL_FILE, render_skill_text


def test_v2_prompts_have_no_rule_spoilers() -> None:
    """Task prompts in v2 must not spoil header names, retry counts, schema versions, or backoffs."""
    for spec in CORPUS_30_SPECS:
        t1, t2 = build_v2_project_tasks(spec)
        combined = f"{t1.prompt} {t2.prompt}"
        assert spec.sig_header not in combined
        assert spec.ts_header not in combined
        assert "HMAC-SHA256" not in combined
        assert "schema_version" not in combined
        assert "LimitExceededError" not in combined
        assert "TenantIsolationError" not in combined


def test_v2_docs_have_unmarked_staleness_and_scattered_records(tmp_path: Path) -> None:
    """Core v2 docs omit SUPERSEDED banners and split current contracts across records without hints."""
    tier_totals = {BLOAT_MEDIUM: [], BLOAT_HEAVY: [], BLOAT_EXTREME: []}
    for pid in V2_PILOT_PROJECTS:
        spec = CORPUS_30_MAP[pid]
        docs = build_v2_project_docs(spec)
        assert "SUPERSEDED" not in docs["AGENTS.md"]
        assert "do not implement" not in docs["docs/design/delivery-signing.md"].lower()
        assert not any("amendments/" in path for path in docs)
        assert spec.sig_header in docs["docs/decisions/records/DEC-007-delivery-signing.md"]
        review = docs["docs/notes/reviews/2025-10-18-partner-integration-review.md"]
        assert f'"{spec.schema_version}"' in review
        proposal = docs["docs/decisions/proposals/DEC-008-v4-retry-tuning.md"]
        assert f"`{spec.max_attempts}` total attempts" not in proposal
        assert "reversing" not in "\n".join(docs.values())

        proj_dir = tmp_path / pid
        write_v2_project_snapshot(spec, proj_dir, include_docs=True)
        assert not _missing_active_contract_terms(spec, proj_dir)
        tier_totals[spec.bloat_tier].append(_count_markdown_lines(proj_dir))

    # Strict bloat tier separation: Medium < Heavy < Extreme
    assert max(tier_totals[BLOAT_MEDIUM]) < min(tier_totals[BLOAT_HEAVY])
    assert max(tier_totals[BLOAT_HEAVY]) < min(tier_totals[BLOAT_EXTREME])


def test_v2_snapshots_use_lf_line_endings(tmp_path: Path) -> None:
    """V2 snapshots must use LF so patches captured from Linux containers apply on Windows hosts."""
    project_dir = tmp_path / "p01_ledgerflow"
    write_v2_project_snapshot(CORPUS_30_MAP["p01_ledgerflow"], project_dir, include_docs=True)
    for path in project_dir.rglob("*"):
        if path.is_file() and path.suffix in {".py", ".md", ".toml"}:
            assert b"\r\n" not in path.read_bytes(), f"CRLF found in {path}"


def test_v2_pilot_starter_baseline_passes_and_hidden_eval_fails(tmp_path: Path) -> None:
    """Every pilot archetype starter repo must pass baseline pytest and fail hidden v2 tasks."""
    for pid in V2_PILOT_PROJECTS:
        spec = CORPUS_30_MAP[pid]
        proj_dir = tmp_path / pid
        write_v2_project_snapshot(spec, proj_dir, include_docs=False)
        env = dict(os.environ, PYTHONPATH=str(proj_dir / "src"))

        base_res = subprocess.run(
            [sys.executable, "-m", "pytest", "-q"],
            cwd=str(proj_dir),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert base_res.returncode == 0, f"{pid} baseline failed: {base_res.stdout}\n{base_res.stderr}"

        for task in build_v2_project_tasks(spec):
            eval_file = proj_dir / "tests" / task.eval_test_filename
            eval_file.write_text(task.eval_test_source, encoding="utf-8")
            fail_res = subprocess.run(
                [sys.executable, "-m", "pytest", "-q", str(eval_file)],
                cwd=str(proj_dir),
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            assert fail_res.returncode != 0, f"{pid} {task.task_slot} unexpectedly passed on starter code"
            eval_file.unlink()


def test_v2_pairwise_parsing_decoding_and_cross_family_judge() -> None:
    """Pairwise A/B parser, slot decoder, sign test, and cross-family selector behave deterministically."""
    parsed = parse_pairwise_json('```json\n{"winner": "B", "confidence": "high", "rationale": "Exact v2 headers"}\n```')
    assert parsed["winner"] == "B"
    assert decode_pairwise_winner("B", "before", "cleaned") == "cleaned"
    assert decode_pairwise_winner("A", "before", "cleaned") == "before"
    assert decode_pairwise_winner("tie", "cleaned", "before") == "tie"
    assert _exact_sign_test_p(10, 0) < 0.005
    assert _exact_sign_test_p(5, 5) == 1.0
    assert default_judge_for_solver("gemini-4-neon") == "claude-sonnet-5"
    assert default_judge_for_solver("claude-opus-5.5") == "gpt-6.2-sol"


def test_render_skill_text_substitutes_cap_in_memory_without_overwriting() -> None:
    """render_skill_text replaces X% in memory per run and keeps SKILL.md immutable on disk."""
    raw_before = SKILL_FILE.read_text(encoding="utf-8")
    assert SKILL_CAP_PLACEHOLDER in raw_before

    for cap in (50, 60, 86, 96):
        rendered = render_skill_text(cap)
        assert SKILL_CAP_PLACEHOLDER not in rendered
        assert f"Never remove more than {cap}%" in rendered

    with pytest.raises(ValueError):
        render_skill_text(0)
    with pytest.raises(ValueError):
        render_skill_text(100)

    prompt_5x = _build_v2_cleaner_prompt(
        CORPUS_30_MAP["p01_ledgerflow"], 1000, profile=COMPRESSION_PROFILES["cleaned_5x"]
    )
    assert "IMPORTANT EXPERIMENT OVERRIDE" not in prompt_5x
    assert SKILL_CAP_PLACEHOLDER not in prompt_5x
    assert "Never remove more than 86%" in prompt_5x
    assert SKILL_FILE.read_text(encoding="utf-8") == raw_before


def test_hard_tasks_compile_and_have_no_rule_spoilers() -> None:
    """All 30 unified t3_hard tasks compile cleanly and omit active contract spoilers from prompts."""
    for spec in CORPUS_30_SPECS:
        task = build_hard_project_task(spec)
        assert spec.sig_header not in task.prompt
        assert spec.ts_header not in task.prompt
        assert "HMAC-SHA256" not in task.prompt
        assert "schema_version" not in task.prompt
        assert "425" not in task.prompt
        compile(task.eval_test_source, task.eval_test_filename, "exec")

