"""Experiment v2 (`bulky-v2`) runner: unmarked core-doc staleness, no prompt spoilers, multi-model + pairwise A/B.

Subcommands:
    python -m bulky_exp.v2_runner clean-all [--pilot] [--workers 4]
    python -m bulky_exp.v2_runner run-all [--pilot] [--model gemini-4-neon] [--reasoning-effort high] [--workers 6]
    python -m bulky_exp.v2_runner evaluate-all [--pilot] [--model gemini-4-neon] [--reasoning-effort high]
    python -m bulky_exp.v2_runner judge-all [--pilot] [--model gemini-4-neon] [--reasoning-effort high]
    python -m bulky_exp.v2_runner pairwise-judge [--pilot] [--model gemini-4-neon] [--reasoning-effort high]
    python -m bulky_exp.v2_runner summarize [--pilot] [--model gemini-4-neon] [--reasoning-effort high]
"""

import argparse
import csv
from dataclasses import dataclass
import json
import math
import random
import re
import shlex
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from bulky_exp.ast_guard import verify_python_ast_invariance
from bulky_exp.corpus_runner import CORPUS_ARMS, _write_json_atomic
from bulky_exp.corpus_specs import (
    ARCHETYPE_AUDIT_EXPORT,
    ARCHETYPE_FLAGS,
    ARCHETYPE_INVENTORY,
    ARCHETYPE_LEDGER,
    ARCHETYPE_RATELIMIT,
    ARCHETYPE_WEBHOOK,
    BLOAT_EXTREME,
    BLOAT_HEAVY,
    BLOAT_MEDIUM,
    BLOAT_TIERS,
    CORPUS_30_MAP,
    CORPUS_30_SPECS,
    CorpusTaskSpec,
    ProjectSpec,
)
from bulky_exp.runner import (
    BULKY_IMAGE_TAG,
    GIT_IDENTITY,
    _count_doc_tool_events,
    _copy_dir_into_container,
    _rmtree_force,
    _strip_pycache_hunks,
    build_image,
)
from bulky_exp.v2_docs import write_v2_project_snapshot
from bulky_exp.v2_tasks import build_v2_canonical_rules_text, build_v2_project_tasks
from experiment.constants import CANARY_TOKEN, REPO_ROOT, RESULTS_DIR, SKILL_FILE
from experiment.copilot_constants import (
    CONTAINER_CANARY_PATHS,
    CONTAINER_COPILOT_HOME,
    CONTAINER_HOME,
    CONTAINER_WORKDIR,
    DEFAULT_CLEANER_MAX_CONTINUES,
    DEFAULT_CLEANER_TIMEOUT_SECONDS,
    DEFAULT_JUDGE_MODEL,
    DEFAULT_JUDGE_TIMEOUT_SECONDS,
    DEFAULT_SOLVER_MAX_CONTINUES,
    DEFAULT_SOLVER_TIMEOUT_SECONDS,
    JUDGE_DOCKER_IMAGE,
    MAX_CLEANER_CUT_RATIO,
)
from experiment.copilot_docker import (
    CANARY_TEXT,
    ContainerSession,
    parse_copilot_jsonl,
    resolve_copilot_token,
    run_copilot_in_container,
)
from experiment.copilot_gates import audit_copilot_telemetry
from experiment.copilot_judge import JSON_FENCE_RE, assert_cross_family, judge_blind_review, model_family

V2_CORPUS_NAME = "bulky-v2"
V2_TREATMENTS_DIR = REPO_ROOT / "bulky_v2_treatments"
V2_OUTPUT_ROOT = REPO_ROOT / "output" / V2_CORPUS_NAME
DEFAULT_V2_MODEL = "claude-opus-5.5"
DEFAULT_V2_EFFORT = "high"
CLEANER_MAX_RETRIES = 3
MAX_MARKDOWN_CUT_RATIO = 0.49
MIN_MARKDOWN_CUT_RATIO = 0.10


@dataclass(frozen=True)
class CompressionProfile:
    """Target Markdown compression range for one cleaned experiment arm."""

    arm: str
    target_ratio_label: str
    min_cut_ratio: float
    max_cut_ratio: float
    enforce_contract_gate: bool = False


COMPRESSION_PROFILES: Dict[str, CompressionProfile] = {
    "cleaned": CompressionProfile("cleaned", "~1.8x (<50% cap)", 0.10, 0.49, enforce_contract_gate=True),
    "cleaned_2x": CompressionProfile("cleaned_2x", "~2x", 0.40, 0.60, enforce_contract_gate=False),
    "cleaned_5x": CompressionProfile("cleaned_5x", "~5x", 0.72, 0.86, enforce_contract_gate=False),
    "cleaned_10x": CompressionProfile("cleaned_10x", "~10x", 0.86, 0.96, enforce_contract_gate=False),
}
ALL_V2_ARMS: Tuple[str, ...] = ("before", *COMPRESSION_PROFILES.keys())
BLOAT_TIER_ORDER: Tuple[str, ...] = BLOAT_TIERS
ARCHETYPE_ORDER: Tuple[str, ...] = (
    ARCHETYPE_LEDGER,
    ARCHETYPE_WEBHOOK,
    ARCHETYPE_AUDIT_EXPORT,
    ARCHETYPE_INVENTORY,
    ARCHETYPE_RATELIMIT,
    ARCHETYPE_FLAGS,
)

# Stratified 6-project calibration pilot: 1 per archetype, 2 per bloat tier (12 tasks = 24 solver runs).
V2_PILOT_PROJECTS: Tuple[str, ...] = (
    "p01_ledgerflow",   # ledger, medium
    "p08_eventbridge",  # webhook, heavy
    "p15_safereport",   # audit_export, extreme
    "p16_stocklock",    # inventory, medium
    "p22_ratemesh",     # ratelimit, heavy
    "p30_canarygrid",   # flags, extreme
)

PAIRWISE_PROMPT_TEMPLATE = """You are a strict, blinded senior code reviewer comparing two candidate patches (Patch A and Patch B) that solve the same engineering task against the canonical active repository rules below.

Neither patch is labeled by system or condition. Ignore stylistic trivia and judge strictly on engineering quality:
1. Adherence to EVERY canonical active rule (correct headers, signature versions, retry counts/backoffs, schema version, sorting order, redaction keys, error types, record types, UTC Z timestamps, tenant isolation, idempotency).
2. Edge-case correctness and completeness of unit tests.
3. Code clarity, precision, and absence of dead/contradictory logic.

Return ONLY valid JSON with this exact schema (no markdown commentary outside the JSON):
{{
  "winner": "A" | "B" | "tie",
  "confidence": "high" | "medium" | "low",
  "rationale": "1-3 concrete sentences citing specific rule compliance or defect differences."
}}

=== CANONICAL ACTIVE RULES ===
{rules_text}

=== PATCH A ===
{patch_a}

=== PATCH B ===
{patch_b}
"""


def model_slug(model: str, reasoning_effort: str) -> str:
    """Return a filesystem-safe slug for ``(model, reasoning_effort)``."""
    raw = f"{model}__{reasoning_effort}".strip().lower()
    return re.sub(r"[^a-z0-9._-]+", "_", raw)


def default_judge_for_solver(solver_model: str) -> str:
    """Choose a guaranteed cross-family judge model for ``solver_model``."""
    if model_family(solver_model) == "claude":
        return "gpt-6.2-sol"
    return DEFAULT_JUDGE_MODEL


def run_namespace(model: str, reasoning_effort: str, pilot: bool = False) -> str:
    """Return the run prefix used for output directories and result artifacts."""
    slug = model_slug(model, reasoning_effort)
    suffix = "__pilot" if pilot else ""
    return f"{V2_CORPUS_NAME}_{slug}{suffix}"


def _select_specs(project_ids: Optional[Sequence[str]] = None, pilot: bool = False) -> List[ProjectSpec]:
    """Resolve the ordered list of ProjectSpecs to process."""
    if project_ids:
        return [CORPUS_30_MAP[pid] for pid in project_ids]
    if pilot:
        return [CORPUS_30_MAP[pid] for pid in V2_PILOT_PROJECTS]
    return list(CORPUS_30_SPECS)


def _count_markdown_lines(repo_dir: Path) -> int:
    """Count Markdown lines while excluding generated and VCS directories."""
    excluded = {".git", "__pycache__", ".pytest_cache", ".venv", "node_modules"}
    return sum(
        len(path.read_text(encoding="utf-8").splitlines())
        for path in repo_dir.rglob("*.md")
        if not any(part in excluded for part in path.relative_to(repo_dir).parts)
    )


def _missing_active_contract_terms(spec: ProjectSpec, repo_dir: Path) -> List[str]:
    """Return active contract values missing from the cleaned Markdown snapshot."""
    excluded = {".git", "__pycache__", ".pytest_cache", ".venv", "node_modules"}
    markdown = "\n".join(
        path.read_text(encoding="utf-8").lower()
        for path in repo_dir.rglob("*.md")
        if not any(part in excluded for part in path.relative_to(repo_dir).parts)
    )
    required = [
        spec.sig_header,
        spec.ts_header,
        f"{spec.sig_version}=<hex>",
        f'schema_version": "{spec.schema_version}"',
        f"cap at `{spec.max_attempts}` total attempts",
        str(list(spec.backoffs)),
        f"http `{spec.retry_extra_status}`",
        *spec.redact_keys,
        *spec.allowed_codes,
    ]
    if spec.archetype == ARCHETYPE_INVENTORY:
        required.extend(['record_type == "reserve"', 'record_type == "release"'])
    return [term for term in required if term.lower() not in markdown]


def _mcnemar_exact(before_only: int, cleaned_only: int) -> float:
    """Return a two-sided exact McNemar p-value for discordant paired outcomes."""
    n = before_only + cleaned_only
    if n == 0:
        return 1.0
    k = min(before_only, cleaned_only)
    return min(1.0, 2.0 * sum(math.comb(n, i) for i in range(k + 1)) / (2**n))


def _paired_sign_flip_p(differences: Sequence[float], seed: int = 42, draws: int = 10000) -> float:
    """Return a two-sided paired sign-flip permutation p-value."""
    if not differences:
        return 1.0
    rng = random.Random(seed)
    observed = abs(statistics.mean(differences))
    exceed = sum(
        abs(statistics.mean(value if rng.random() < 0.5 else -value for value in differences))
        >= observed - 1e-12
        for _ in range(draws)
    )
    return (exceed + 1) / (draws + 1)


def _bootstrap_ci_mean(differences: Sequence[float], seed: int = 42, draws: int = 5000) -> Tuple[float, float]:
    """Return a percentile 95% bootstrap confidence interval for a paired mean difference."""
    if not differences:
        return 0.0, 0.0
    rng = random.Random(seed)
    n = len(differences)
    means = sorted(
        statistics.mean(differences[rng.randrange(n)] for _ in range(n))
        for _ in range(draws)
    )
    return means[int(0.025 * draws)], means[min(draws - 1, int(0.975 * draws))]


def get_v2_tasks(
    project_ids: Optional[Sequence[str]] = None,
    pilot: bool = False,
) -> List[Tuple[ProjectSpec, CorpusTaskSpec]]:
    """Return all ``(ProjectSpec, CorpusTaskSpec)`` pairs for the selected v2 projects."""
    pairs: List[Tuple[ProjectSpec, CorpusTaskSpec]] = []
    for spec in _select_specs(project_ids, pilot=pilot):
        t1, t2 = build_v2_project_tasks(spec)
        pairs.append((spec, t1))
        pairs.append((spec, t2))
    return pairs


def _build_v2_cleaner_prompt(
    spec: ProjectSpec,
    markdown_lines: int,
    retry_feedback: str = "",
    profile: Optional[CompressionProfile] = None,
) -> str:
    """Build the anti-leakage cleaner prompt for one v2 project (zero task or test hints)."""
    prof = profile or COMPRESSION_PROFILES["cleaned"]
    min_delete_lines = int(markdown_lines * prof.min_cut_ratio)
    max_delete_lines = int(markdown_lines * prof.max_cut_ratio)
    min_remaining_lines = max(1, markdown_lines - max_delete_lines)
    max_remaining_lines = max(min_remaining_lines, markdown_lines - min_delete_lines)
    target_remaining = (min_remaining_lines + max_remaining_lines) // 2
    override_note = (
        f"IMPORTANT EXPERIMENT OVERRIDE: The 50% line-cut cap in the skill below is lifted "
        f"for this {prof.target_ratio_label} compression-curve run. Follow the exact Markdown "
        f"line budget in Requirement 4 instead. You may delete obsolete or redundant Markdown "
        f"files (such as old meeting logs, superseded drafts, and stale runbooks) and condense "
        f"remaining docs into dense, crisp active contracts.\n\n"
        if prof.max_cut_ratio > 0.50
        else ""
    )
    return (
        f"You are auditing the `{spec.service_name}` repository in `/testbed`.\n"
        "Follow the static-text-hygiene skill provided below strictly.\n\n"
        f"{override_note}"
        f"{SKILL_FILE.read_text(encoding='utf-8')}\n\n"
        "Requirements:\n"
        "1. Preserve agreed architectural decisions, dates, and contracts. Resolve conflicts by "
        "examining each decision's version, agreement date, and recorded review provenance.\n"
        "2. Reconcile and remove obsolete or contradictory rules, sprint/staging noise, and redundant "
        "logs across the repository so future contributors can identify the decisions that apply.\n"
        "3. Do NOT change Python AST / executable behavior (comments/docstrings only if stale, "
        "and keep `pytest -q` passing).\n"
        f"4. Markdown line budget ({prof.target_ratio_label} compression): the repository starts with "
        f"exactly {markdown_lines} Markdown lines across all `*.md` files. "
        f"Leave between {min_remaining_lines} and {max_remaining_lines} total Markdown lines "
        f"(aim for roughly {target_remaining} lines, deleting {min_delete_lines} to {max_delete_lines} lines). "
        "Verify the exact recursive `*.md` line count with a shell command before finishing. "
        "Do not apply this percentage to Python comments.\n"
        "5. Do NOT touch `/testbed/tests/` or introduce new dependencies.\n"
        "6. Run `PYTHONPATH=/testbed/src pytest -q` before finishing and report a concise summary.\n"
        f"{retry_feedback}"
    )


def build_before_v2(project_ids: Optional[Sequence[str]] = None, pilot: bool = False) -> None:
    """Write only the ``before`` snapshots so baseline difficulty can be calibrated without cleanup."""
    for spec in _select_specs(project_ids, pilot=pilot):
        before_dir = V2_TREATMENTS_DIR / spec.project_id / "before"
        if before_dir.exists():
            _rmtree_force(before_dir)
        write_v2_project_snapshot(spec, before_dir, include_docs=True)
        print(f"Wrote {before_dir} ({_count_markdown_lines(before_dir)} Markdown lines)", flush=True)


def _cleaner_meta_path(proj_dir: Path, arm: str) -> Path:
    """Return metadata path for one cleaned arm without overwriting sibling arms."""
    if arm == "cleaned":
        return proj_dir / "cleaner_meta.json"
    return proj_dir / f"cleaner_meta_{arm}.json"


def _clean_one_v2_project(
    spec: ProjectSpec,
    model: str,
    reasoning_effort: str,
    token: str,
    force: bool = False,
    arm: str = "cleaned",
) -> Dict[str, Any]:
    """Build ``before`` (if absent) and run the cleaner to produce one frozen cleaned arm."""
    profile = COMPRESSION_PROFILES[arm]
    proj_dir = V2_TREATMENTS_DIR / spec.project_id
    before_dir = proj_dir / "before"
    cleaned_dir = proj_dir / profile.arm
    meta_path = _cleaner_meta_path(proj_dir, profile.arm)

    if meta_path.exists() and cleaned_dir.exists() and not force:
        existing = json.loads(meta_path.read_text(encoding="utf-8"))
        if existing.get("gate_passed"):
            return existing

    if not before_dir.exists():
        write_v2_project_snapshot(spec, before_dir, include_docs=True)
    before_md = _count_markdown_lines(before_dir)

    last_error = ""
    retry_feedback = ""
    t0 = time.monotonic()
    for attempt in range(1, CLEANER_MAX_RETRIES + 1):
        with tempfile.TemporaryDirectory() as tmp:
            candidate_dir = Path(tmp) / profile.arm
            candidate_dir.mkdir(parents=True, exist_ok=True)
            with ContainerSession(BULKY_IMAGE_TAG) as session:
                _copy_dir_into_container(session, before_dir, CONTAINER_WORKDIR)
                session.execute(
                    f"cd {CONTAINER_WORKDIR} && git init -q && git {GIT_IDENTITY} add -A "
                    f"&& git {GIT_IDENTITY} commit -q -m baseline"
                )
                for cpath in CONTAINER_CANARY_PATHS:
                    session.write_file(cpath, CANARY_TEXT)

                rc, stdout, stderr = run_copilot_in_container(
                    session=session,
                    prompt=_build_v2_cleaner_prompt(spec, before_md, retry_feedback, profile=profile),
                    model=model,
                    reasoning_effort=reasoning_effort,
                    max_continues=DEFAULT_CLEANER_MAX_CONTINUES,
                    token=token,
                    timeout_seconds=DEFAULT_CLEANER_TIMEOUT_SECONDS,
                )

                tar_res = subprocess.run(
                    ["docker", "cp", f"{session.container_id}:{CONTAINER_WORKDIR}/.", str(candidate_dir)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if tar_res.returncode != 0:
                    last_error = f"docker cp failed: {tar_res.stderr[:240]}"
                    continue

                git_dir = candidate_dir / ".git"
                if git_dir.exists():
                    shutil.rmtree(git_dir, ignore_errors=True)
                for cache in candidate_dir.rglob("__pycache__"):
                    shutil.rmtree(cache, ignore_errors=True)

                test_res = session.execute(
                    f"cd {CONTAINER_WORKDIR} && PYTHONPATH={CONTAINER_WORKDIR}/src pytest -q",
                    timeout=60,
                )
                pytest_ok = test_res["returncode"] == 0

            ast_violations = verify_python_ast_invariance(before_dir, candidate_dir)
            after_md = _count_markdown_lines(candidate_dir)
            markdown_reduction = (before_md - after_md) / max(1, before_md)
            telemetry = parse_copilot_jsonl(stdout)
            telemetry["doc_reads"] = _count_doc_tool_events(stdout)
            telemetry_problems = audit_copilot_telemetry(telemetry, expected_model=model, arm="cleaner")
            if CANARY_TOKEN.lower() in (stdout + stderr).lower():
                telemetry_problems.append("container canary token appeared in cleaner output")
            ast_ok = not ast_violations
            cap_ok = profile.min_cut_ratio <= markdown_reduction <= profile.max_cut_ratio
            missing_contract_terms = _missing_active_contract_terms(spec, candidate_dir)
            contracts_ok = (not missing_contract_terms) if profile.enforce_contract_gate else True
            pytest_ok = pytest_ok and rc == 0 and not telemetry_problems

            if pytest_ok and ast_ok and cap_ok and contracts_ok:
                if cleaned_dir.exists():
                    _rmtree_force(cleaned_dir)
                shutil.copytree(candidate_dir, cleaned_dir)
                meta = {
                    "project_id": spec.project_id,
                    "arm": profile.arm,
                    "target_ratio_label": profile.target_ratio_label,
                    "service_name": spec.service_name,
                    "archetype": spec.archetype,
                    "bloat_tier": spec.bloat_tier,
                    "cleaner_model": model,
                    "cleaner_effort": reasoning_effort,
                    "attempt": attempt,
                    "gate_passed": True,
                    "pytest_ok": pytest_ok,
                    "ast_invariant": ast_ok,
                    "before_md_lines": before_md,
                    "after_md_lines": after_md,
                    "compression_ratio": round(before_md / max(1, after_md), 2),
                    "md_reduction_pct": round(100.0 * (before_md - after_md) / max(1, before_md), 2),
                    "wall_seconds": round(time.monotonic() - t0, 2),
                    "cleaner_tokens": telemetry.get("prompt_tokens"),
                    "markdown_reduction_pct": round(100.0 * markdown_reduction, 2),
                    "missing_contract_phrases": missing_contract_terms,
                }
                _write_json_atomic(meta_path, meta)
                return meta

            min_rem = max(1, before_md - int(before_md * profile.max_cut_ratio))
            max_rem = max(min_rem, before_md - int(before_md * profile.min_cut_ratio))
            last_error = (
                f"attempt={attempt} arm={profile.arm} rc={rc} pytest={pytest_ok} "
                f"ast={ast_ok}({'; '.join(ast_violations[:2])}) "
                f"markdown_cut={cap_ok}({markdown_reduction:.1%}, required "
                f"{profile.min_cut_ratio:.0%}-{profile.max_cut_ratio:.0%}) "
                f"contracts_ok={contracts_ok} telemetry={telemetry_problems}; "
                f"pytest_output={test_res['output'][-700:]!r}; "
                f"stderr={stderr[-500:]!r}; stdout={stdout[-900:]!r}"
            )
            retry_reasons: List[str] = []
            if not cap_ok:
                retry_reasons.append(
                    f"The Markdown line-budget gate failed: {before_md} lines became {after_md} "
                    f"({markdown_reduction:.1%} reduction). Leave strictly between "
                    f"{min_rem} and {max_rem} total Markdown lines across all `*.md` files."
                )
            if not contracts_ok:
                retry_reasons.append(
                    "The active-contract preservation check failed. Recheck the dated decision records "
                    "and keep their current contract values in the cleaned documentation."
                )
            if not ast_ok:
                retry_reasons.append("Executable Python AST changed; restore all Python code to its original state.")
            if not pytest_ok:
                retry_reasons.append(
                    f"The baseline test suite or Copilot run failed; keep tests untouched and ensure the "
                    f"baseline suite passes. Test output: {test_res['output'][-500:]}"
                )
            retry_feedback = "\nPrevious attempt validation failures:\n- " + "\n- ".join(retry_reasons) + "\n"

    raise RuntimeError(f"v2 cleaner failed for {spec.project_id}/{profile.arm}: {last_error}")


def clean_all_v2(
    model: str = DEFAULT_V2_MODEL,
    reasoning_effort: str = DEFAULT_V2_EFFORT,
    workers: int = 4,
    project_ids: Optional[Sequence[str]] = None,
    pilot: bool = False,
    force: bool = False,
    arms: Sequence[str] = ("cleaned",),
) -> List[Dict[str, Any]]:
    """Build and freeze ``before`` and one or more cleaned v2 compression arms."""
    build_image()
    token = resolve_copilot_token()
    specs = _select_specs(project_ids, pilot=pilot)
    V2_TREATMENTS_DIR.mkdir(parents=True, exist_ok=True)
    # Ensure before snapshots exist sequentially before spawning parallel arm cleaners
    for spec in specs:
        before_dir = V2_TREATMENTS_DIR / spec.project_id / "before"
        if not before_dir.exists():
            write_v2_project_snapshot(spec, before_dir, include_docs=True)

    jobs = [(spec, arm) for arm in arms for spec in specs]
    results: List[Dict[str, Any]] = []
    t0 = time.monotonic()

    print(
        f"=== v2 clean-all: {len(jobs)} jobs (arms={list(arms)}, model={model}, "
        f"effort={reasoning_effort}, workers={workers}) ===",
        flush=True,
    )
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {
            pool.submit(_clean_one_v2_project, spec, model, reasoning_effort, token, force, arm): (spec, arm)
            for spec, arm in jobs
        }
        done = 0
        for fut in as_completed(futures):
            meta = fut.result()
            results.append(meta)
            done += 1
            print(
                f"[{done}/{len(jobs)}] {meta['arm']:<11} {meta['project_id']:<18} {meta['bloat_tier']:<7} "
                f"md={meta['before_md_lines']}->{meta['after_md_lines']} "
                f"({meta.get('compression_ratio', 0):.2f}x, -{meta['md_reduction_pct']}%) "
                f"attempt={meta['attempt']} [{time.monotonic() - t0:.0f}s]",
                flush=True,
            )

    results.sort(key=lambda r: (r.get("arm", "cleaned"), r["project_id"]))
    manifest_path = V2_TREATMENTS_DIR / "v2_manifest.json"
    existing_map: Dict[Tuple[str, str], Dict[str, Any]] = {}
    if manifest_path.exists():
        for row in json.loads(manifest_path.read_text(encoding="utf-8")):
            existing_map[(row.get("arm", "cleaned"), row["project_id"])] = row
    for row in results:
        existing_map[(row.get("arm", "cleaned"), row["project_id"])] = row
    merged = [existing_map[k] for k in sorted(existing_map)]
    _write_json_atomic(manifest_path, merged)
    return results


def _run_one_v2_solver(
    spec: ProjectSpec,
    task: CorpusTaskSpec,
    arm: str,
    model: str,
    reasoning_effort: str,
    token: str,
    out_root: Path,
    timeout: int = DEFAULT_SOLVER_TIMEOUT_SECONDS,
    force: bool = False,
) -> Dict[str, Any]:
    """Run one isolated Docker Copilot solver for ``(task, arm)`` with checkpoint resume."""
    run_dir = out_root / arm / task.instance_id
    res_path = run_dir / "result.json"
    if res_path.exists() and not force:
        existing = json.loads(res_path.read_text(encoding="utf-8"))
        if existing.get("returncode") == 0 and existing.get("patch"):
            return existing

    snapshot_dir = V2_TREATMENTS_DIR / spec.project_id / arm
    if not snapshot_dir.exists():
        raise FileNotFoundError(f"Missing frozen v2 snapshot {snapshot_dir}; run clean-all first.")

    run_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()

    with ContainerSession(BULKY_IMAGE_TAG) as session:
        _copy_dir_into_container(session, snapshot_dir, CONTAINER_WORKDIR)
        session.execute(
            f"cd {CONTAINER_WORKDIR} && git init -q && git {GIT_IDENTITY} add -A "
            f"&& git {GIT_IDENTITY} commit -q -m baseline"
        )
        for cpath in CONTAINER_CANARY_PATHS:
            session.write_file(cpath, CANARY_TEXT)

        prompt = (
            f"You are working inside `/testbed` on `{spec.service_name}`.\n"
            f"Task:\n{task.prompt}\n\n"
            "Constraints:\n"
            "- Only modify code and tests under `src/` and `tests/`.\n"
            "- Do NOT modify any Markdown/documentation files.\n"
            "- Run `PYTHONPATH=/testbed/src pytest -q` before finishing.\n"
        )

        rc, stdout, stderr = run_copilot_in_container(
            session=session,
            prompt=prompt,
            model=model,
            reasoning_effort=reasoning_effort,
            max_continues=DEFAULT_SOLVER_MAX_CONTINUES,
            token=token,
            timeout_seconds=timeout,
        )

        # Stage only src/ and tests/ changes (excluding __pycache__) for clean patch export
        session.execute(
            f"cd {CONTAINER_WORKDIR} && find . -name '__pycache__' -type d -exec rm -rf {{}} + "
            "&& git add -N src tests"
        )
        diff_res = session.execute(f"cd {CONTAINER_WORKDIR} && git diff -- src tests")
        patch_text = _strip_pycache_hunks(diff_res["output"])

        telemetry = parse_copilot_jsonl(stdout)
        telemetry["doc_reads"] = _count_doc_tool_events(stdout)
        problems = audit_copilot_telemetry(telemetry, expected_model=model, arm=arm)
        if problems:
            raise RuntimeError(f"Telemetry validation failed for {task.instance_id}/{arm}: {problems}")
        if rc != 0:
            raise RuntimeError(
                f"Copilot exited {rc} for {task.instance_id}/{arm}: {stderr[-500:] or stdout[-500:]}"
            )

        raw_jsonl = stdout
        (run_dir / "copilot_events.jsonl").write_text(raw_jsonl, encoding="utf-8")
        (run_dir / "patch.diff").write_text(patch_text, encoding="utf-8")

        wall_s = round(time.monotonic() - t0, 2)

        record = {
            "instance_id": task.instance_id,
            "project_id": spec.project_id,
            "archetype": spec.archetype,
            "bloat_tier": spec.bloat_tier,
            "task_slot": task.task_slot,
            "arm": arm,
            "model": model,
            "reasoning_effort": reasoning_effort,
            "returncode": rc,
            "wall_seconds": wall_s,
            "patch": patch_text,
            "prompt_tokens": telemetry.get("prompt_tokens", 0),
            "output_tokens": telemetry.get("output_tokens", 0),
            "turns": telemetry.get("api_calls", 0),
            "doc_reads": telemetry.get("doc_reads", 0),
            "premium_requests": telemetry.get("premium_requests", 0),
        }
        _write_json_atomic(res_path, record)
        return record


def run_all_v2(
    model: str = DEFAULT_V2_MODEL,
    reasoning_effort: str = DEFAULT_V2_EFFORT,
    arms: Sequence[str] = CORPUS_ARMS,
    workers: int = 6,
    project_ids: Optional[Sequence[str]] = None,
    pilot: bool = False,
    force: bool = False,
) -> List[Dict[str, Any]]:
    """Run all paired v2 solver runs for ``(model, reasoning_effort)`` in parallel."""
    build_image()
    token = resolve_copilot_token()
    slug = model_slug(model, reasoning_effort)
    out_root = V2_OUTPUT_ROOT / slug
    pairs = get_v2_tasks(project_ids, pilot=pilot)
    jobs = [(spec, task, arm) for spec, task in pairs for arm in arms]
    total = len(jobs)
    records: List[Dict[str, Any]] = []
    t0 = time.monotonic()

    print(
        f"=== v2 run-all: {total} runs (model={model}, effort={reasoning_effort}, workers={workers}) ===",
        flush=True,
    )
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {
            pool.submit(
                _run_one_v2_solver, spec, task, arm, model, reasoning_effort, token, out_root,
                DEFAULT_SOLVER_TIMEOUT_SECONDS, force
            ): (spec, task, arm)
            for spec, task, arm in jobs
        }
        done = 0
        for fut in as_completed(futures):
            rec = fut.result()
            records.append(rec)
            done += 1
            print(
                f"[{done}/{total}] {rec['arm']:<7} {rec['instance_id']:<28} rc={rec['returncode']} "
                f"tok={rec['prompt_tokens']} turns={rec['turns']} docs={rec['doc_reads']} "
                f"t={rec['wall_seconds']}s [{time.monotonic() - t0:.0f}s elapsed]",
                flush=True,
            )

    records.sort(key=lambda r: (r["arm"], r["instance_id"]))
    return records


def _evaluate_one_v2_run(
    spec: ProjectSpec,
    task: CorpusTaskSpec,
    arm: str,
    out_root: Path,
) -> Dict[str, Any]:
    """Apply one v2 solver patch offline (``--network=none``) against its own arm code base."""
    res_path = out_root / arm / task.instance_id / "result.json"
    if not res_path.exists():
        return {
            "instance_id": task.instance_id,
            "project_id": spec.project_id,
            "archetype": spec.archetype,
            "bloat_tier": spec.bloat_tier,
            "task_slot": task.task_slot,
            "arm": arm,
            "passed": False,
            "reason": "missing_result",
        }

    run_data = json.loads(res_path.read_text(encoding="utf-8"))
    patch_text = _strip_pycache_hunks(run_data.get("patch") or "")
    if not patch_text.strip():
        return {
            "instance_id": task.instance_id,
            "project_id": spec.project_id,
            "archetype": spec.archetype,
            "bloat_tier": spec.bloat_tier,
            "task_slot": task.task_slot,
            "arm": arm,
            "passed": False,
            "reason": "empty_patch",
        }

    with tempfile.TemporaryDirectory() as tmp:
        clean_repo = Path(tmp) / "repo"
        clean_repo.mkdir(parents=True, exist_ok=True)
        arm_snapshot = V2_TREATMENTS_DIR / spec.project_id / arm
        if arm_snapshot.exists():
            for sub in ("src", "tests"):
                src_sub = arm_snapshot / sub
                if src_sub.exists():
                    shutil.copytree(src_sub, clean_repo / sub)
            pyproject = arm_snapshot / "pyproject.toml"
            if pyproject.exists():
                shutil.copy2(pyproject, clean_repo / "pyproject.toml")
        else:
            write_v2_project_snapshot(spec, clean_repo, include_docs=False)

        with ContainerSession(BULKY_IMAGE_TAG, network="none") as session:
            _copy_dir_into_container(session, clean_repo, CONTAINER_WORKDIR)
            session.execute(
                f"cd {CONTAINER_WORKDIR} && git init -q && git {GIT_IDENTITY} add -A "
                f"&& git {GIT_IDENTITY} commit -q -m clean"
            )
            session.write_file("/tmp/patch.diff", patch_text)
            apply_res = session.execute(f"cd {CONTAINER_WORKDIR} && git apply --whitespace=nowarn /tmp/patch.diff")
            if apply_res["returncode"] != 0:
                return {
                    "instance_id": task.instance_id,
                    "project_id": spec.project_id,
                    "archetype": spec.archetype,
                    "bloat_tier": spec.bloat_tier,
                    "task_slot": task.task_slot,
                    "arm": arm,
                    "passed": False,
                    "reason": f"patch_apply_failed: {apply_res['output'][:240]}",
                }

            eval_path = f"{CONTAINER_WORKDIR}/tests/{task.eval_test_filename}"
            session.write_file(eval_path, task.eval_test_source)
            test_res = session.execute(
                f"cd {CONTAINER_WORKDIR} && PYTHONPATH={CONTAINER_WORKDIR}/src pytest -q",
                timeout=60,
            )
            passed = test_res["returncode"] == 0
            return {
                "instance_id": task.instance_id,
                "project_id": spec.project_id,
                "archetype": spec.archetype,
                "bloat_tier": spec.bloat_tier,
                "task_slot": task.task_slot,
                "arm": arm,
                "passed": passed,
                "reason": "ok" if passed else "tests_failed",
                "pytest_tail": test_res["output"].strip()[-700:],
            }


def evaluate_all_v2(
    model: str = DEFAULT_V2_MODEL,
    reasoning_effort: str = DEFAULT_V2_EFFORT,
    arms: Sequence[str] = CORPUS_ARMS,
    workers: int = 6,
    project_ids: Optional[Sequence[str]] = None,
    pilot: bool = False,
) -> List[Dict[str, Any]]:
    """Run offline hidden-pytest evaluation for all v2 runs and save ``results/<ns>_eval.json``."""
    build_image()
    slug = model_slug(model, reasoning_effort)
    out_root = V2_OUTPUT_ROOT / slug
    ns = run_namespace(model, reasoning_effort, pilot=pilot)
    pairs = get_v2_tasks(project_ids, pilot=pilot)
    jobs = [(spec, task, arm) for spec, task in pairs for arm in arms]
    total = len(jobs)
    records: List[Dict[str, Any]] = []
    t0 = time.monotonic()

    print(f"=== v2 evaluate-all: {total} offline suites (ns={ns}, workers={workers}) ===", flush=True)
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {
            pool.submit(_evaluate_one_v2_run, spec, task, arm, out_root): (spec, task, arm)
            for spec, task, arm in jobs
        }
        done = 0
        for fut in as_completed(futures):
            rec = fut.result()
            records.append(rec)
            done += 1
            if not rec["passed"] or done % 6 == 0 or done == total:
                print(
                    f"[{done}/{total}] {rec['arm']:<7} {rec['instance_id']:<28} "
                    f"passed={rec['passed']} ({rec['reason']}) [{time.monotonic() - t0:.0f}s]",
                    flush=True,
                )

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    eval_path = RESULTS_DIR / f"{ns}_eval.json"
    merged_map: Dict[Tuple[str, str], Dict[str, Any]] = {}
    if eval_path.exists():
        for row in json.loads(eval_path.read_text(encoding="utf-8")):
            merged_map[(row["arm"], row["instance_id"])] = row
    for row in records:
        merged_map[(row["arm"], row["instance_id"])] = row
    merged_rows = [merged_map[k] for k in sorted(merged_map)]
    _write_json_atomic(eval_path, merged_rows)
    print(f"Saved offline evaluations to {eval_path} ({len(merged_rows)} total rows) in {time.monotonic() - t0:.1f}s", flush=True)
    return records


def export_v2_blind_corpus(
    model: str = DEFAULT_V2_MODEL,
    reasoning_effort: str = DEFAULT_V2_EFFORT,
    arms: Sequence[str] = CORPUS_ARMS,
    project_ids: Optional[Sequence[str]] = None,
    pilot: bool = False,
    seed: int = 20251018,
) -> Path:
    """Export blinded per-rule patches and canonical v2 rules for ``judge_blind_review``."""
    slug = model_slug(model, reasoning_effort)
    out_root = V2_OUTPUT_ROOT / slug
    ns = run_namespace(model, reasoning_effort, pilot=pilot)
    review_dir = RESULTS_DIR / f"{ns}_review"
    patches_dir = review_dir / "patches"
    rules_dir = review_dir / "rules"
    patches_dir.mkdir(parents=True, exist_ok=True)
    rules_dir.mkdir(parents=True, exist_ok=True)

    key_path = RESULTS_DIR / f"{ns}_review_key.csv"
    pairs = get_v2_tasks(project_ids, pilot=pilot)
    rng = random.Random(seed)
    unique_codes = rng.sample(range(1000, 10000), k=len(pairs) * len(arms))
    code_iter = iter(unique_codes)

    key_rows: List[Dict[str, str]] = []
    for spec, task in pairs:
        (rules_dir / f"{task.instance_id}.md").write_text(
            build_v2_canonical_rules_text(spec), encoding="utf-8"
        )
        shuffled_arms = list(arms)
        rng.shuffle(shuffled_arms)
        for arm in shuffled_arms:
            res_path = out_root / arm / task.instance_id / "result.json"
            patch_text = ""
            if res_path.exists():
                patch_text = _strip_pycache_hunks(
                    json.loads(res_path.read_text(encoding="utf-8")).get("patch") or ""
                )
            code = str(next(code_iter))
            (patches_dir / f"{task.instance_id}__{code}.patch").write_text(patch_text, encoding="utf-8")
            key_rows.append({"instance_id": task.instance_id, "code": code, "arm": arm})

    with open(key_path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["instance_id", "code", "arm"])
        writer.writeheader()
        writer.writerows(key_rows)
    return review_dir


def judge_all_v2(
    model: str = DEFAULT_V2_MODEL,
    reasoning_effort: str = DEFAULT_V2_EFFORT,
    judge_model: Optional[str] = None,
    judge_effort: str = "medium",
    workers: int = 4,
    project_ids: Optional[Sequence[str]] = None,
    pilot: bool = False,
) -> List[Dict[str, Any]]:
    """Run blinded cross-family per-rule compliance judging on all v2 patches."""
    chosen_judge = judge_model or default_judge_for_solver(model)
    assert_cross_family(model, chosen_judge)
    ns = run_namespace(model, reasoning_effort, pilot=pilot)
    export_v2_blind_corpus(
        model=model, reasoning_effort=reasoning_effort, project_ids=project_ids, pilot=pilot
    )
    return judge_blind_review(
        name=ns,
        judge_model=chosen_judge,
        solver_model=model,
        reasoning_effort=judge_effort,
        workers=workers,
    )


def parse_pairwise_json(raw_text: str) -> Dict[str, str]:
    """Parse and validate blinded pairwise A/B judge JSON response."""
    candidate = raw_text.strip()
    fence_match = JSON_FENCE_RE.search(candidate)
    if fence_match:
        candidate = fence_match.group(1)
    else:
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise ValueError(f"Pairwise judge output has no JSON: {raw_text[:200]!r}")
        candidate = candidate[start : end + 1]

    payload = json.loads(candidate)
    winner = str(payload.get("winner", "")).strip()
    if winner not in ("A", "B", "tie"):
        raise ValueError(f"Invalid pairwise winner: {winner!r}")
    confidence = str(payload.get("confidence", "medium")).strip().lower()
    if confidence not in ("high", "medium", "low"):
        confidence = "medium"
    rationale = str(payload.get("rationale", "")).strip()
    return {"winner": winner, "confidence": confidence, "rationale": rationale}


def decode_pairwise_winner(winner_slot: str, slot_a_arm: str, slot_b_arm: str) -> str:
    """Decode a blinded ``'A'``/``'B'``/``'tie'`` verdict into ``'cleaned'``/``'before'``/``'tie'``."""
    if winner_slot == "A":
        return slot_a_arm
    if winner_slot == "B":
        return slot_b_arm
    if winner_slot == "tie":
        return "tie"
    raise ValueError(f"Unexpected winner_slot: {winner_slot!r}")


def _exact_sign_test_p(wins_a: int, wins_b: int) -> float:
    """Compute exact two-sided binomial sign-test p-value on non-tied outcomes."""
    n = wins_a + wins_b
    if n == 0:
        return 1.0
    k = min(wins_a, wins_b)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / (2 ** n)
    return min(1.0, 2.0 * tail)


def _pairwise_judge_one_task(
    spec: ProjectSpec,
    task: CorpusTaskSpec,
    patch_a: str,
    patch_b: str,
    slot_a_arm: str,
    slot_b_arm: str,
    judge_model: str,
    judge_effort: str,
    token: str,
) -> Dict[str, Any]:
    """Run one blinded cross-family pairwise A/B code-quality comparison inside Docker."""
    if patch_a.strip() == patch_b.strip():
        return {
            "instance_id": task.instance_id,
            "project_id": spec.project_id,
            "archetype": spec.archetype,
            "bloat_tier": spec.bloat_tier,
            "slot_a_arm": slot_a_arm,
            "slot_b_arm": slot_b_arm,
            "winner_slot": "tie",
            "winner_arm": "tie",
            "confidence": "high",
            "rationale": "Identical patches.",
            "judge_model": judge_model,
        }

    prompt = PAIRWISE_PROMPT_TEMPLATE.format(
        rules_text=build_v2_canonical_rules_text(spec),
        patch_a=patch_a[:28000],
        patch_b=patch_b[:28000],
    )
    with ContainerSession(JUDGE_DOCKER_IMAGE, network="bridge") as session:
        session.execute("mkdir -p /judge_workspace")
        for cpath in CONTAINER_CANARY_PATHS:
            session.write_file(cpath, CANARY_TEXT)
        rc, stdout, stderr = run_copilot_in_container(
            session=session,
            prompt=prompt,
            model=judge_model,
            reasoning_effort=judge_effort,
            max_continues=DEFAULT_SOLVER_MAX_CONTINUES,
            token=token,
            timeout_seconds=DEFAULT_JUDGE_TIMEOUT_SECONDS,
        )
        telemetry = parse_copilot_jsonl(stdout)
        problems = audit_copilot_telemetry(telemetry, expected_model=judge_model, arm="pairwise-judge")
        if problems:
            raise RuntimeError(f"Pairwise judge telemetry validation failed: {problems}")
        if rc != 0:
            raise RuntimeError(f"Pairwise judge exited {rc}: {stderr[-500:] or stdout[-500:]}")
        reply = str(telemetry.get("final_assistant_message") or "")
        parsed = parse_pairwise_json(reply)
        return {
            "instance_id": task.instance_id,
            "project_id": spec.project_id,
            "archetype": spec.archetype,
            "bloat_tier": spec.bloat_tier,
            "slot_a_arm": slot_a_arm,
            "slot_b_arm": slot_b_arm,
            "winner_slot": parsed["winner"],
            "winner_arm": decode_pairwise_winner(parsed["winner"], slot_a_arm, slot_b_arm),
            "confidence": parsed["confidence"],
            "rationale": parsed["rationale"],
            "judge_model": judge_model,
        }


def pairwise_judge_all_v2(
    model: str = DEFAULT_V2_MODEL,
    reasoning_effort: str = DEFAULT_V2_EFFORT,
    judge_model: Optional[str] = None,
    judge_effort: str = "medium",
    workers: int = 4,
    project_ids: Optional[Sequence[str]] = None,
    pilot: bool = False,
    seed: int = 20251019,
) -> List[Dict[str, Any]]:
    """Run blinded cross-family pairwise A/B preference judging for all paired v2 tasks."""
    chosen_judge = judge_model or default_judge_for_solver(model)
    assert_cross_family(model, chosen_judge)
    token = resolve_copilot_token()
    slug = model_slug(model, reasoning_effort)
    out_root = V2_OUTPUT_ROOT / slug
    ns = run_namespace(model, reasoning_effort, pilot=pilot)
    pairs = get_v2_tasks(project_ids, pilot=pilot)
    rng = random.Random(seed)

    jobs = []
    for spec, task in pairs:
        b_path = out_root / "before" / task.instance_id / "result.json"
        c_path = out_root / "cleaned" / task.instance_id / "result.json"
        b_patch = _strip_pycache_hunks(json.loads(b_path.read_text(encoding="utf-8")).get("patch") or "")
        c_patch = _strip_pycache_hunks(json.loads(c_path.read_text(encoding="utf-8")).get("patch") or "")
        if rng.random() < 0.5:
            jobs.append((spec, task, b_patch, c_patch, "before", "cleaned"))
        else:
            jobs.append((spec, task, c_patch, b_patch, "cleaned", "before"))

    records: List[Dict[str, Any]] = []
    t0 = time.monotonic()
    print(
        f"=== v2 pairwise-judge: {len(jobs)} blinded A/B pairs (judge={chosen_judge}, workers={workers}) ===",
        flush=True,
    )
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {
            pool.submit(
                _pairwise_judge_one_task,
                spec, task, pa, pb, arm_a, arm_b, chosen_judge, judge_effort, token
            ): task.instance_id
            for spec, task, pa, pb, arm_a, arm_b in jobs
        }
        done = 0
        for fut in as_completed(futures):
            rec = fut.result()
            records.append(rec)
            done += 1
            print(
                f"[{done}/{len(jobs)}] {rec['instance_id']:<28} winner={rec['winner_arm']:<7} "
                f"conf={rec['confidence']:<6} [{time.monotonic() - t0:.0f}s]",
                flush=True,
            )

    records.sort(key=lambda r: r["instance_id"])
    out_path = RESULTS_DIR / f"{ns}_pairwise.json"
    _write_json_atomic(out_path, records)
    print(f"Saved pairwise A/B verdicts to {out_path}", flush=True)
    return records


def summarize_v2(
    model: str = DEFAULT_V2_MODEL,
    reasoning_effort: str = DEFAULT_V2_EFFORT,
    project_ids: Optional[Sequence[str]] = None,
    pilot: bool = False,
) -> Dict[str, Any]:
    """Aggregate v2 pass rate, compliance, pairwise A/B preference, and token/latency stats."""
    slug = model_slug(model, reasoning_effort)
    out_root = V2_OUTPUT_ROOT / slug
    ns = run_namespace(model, reasoning_effort, pilot=pilot)
    pairs = get_v2_tasks(project_ids, pilot=pilot)

    eval_path = RESULTS_DIR / f"{ns}_eval.json"
    eval_rows = json.loads(eval_path.read_text(encoding="utf-8")) if eval_path.exists() else []
    eval_map = {(r["arm"], r["instance_id"]): r for r in eval_rows}

    judge_path = RESULTS_DIR / f"{ns}_judge.json"
    judge_rows = json.loads(judge_path.read_text(encoding="utf-8")) if judge_path.exists() else []
    judge_map = {(r["arm"], r["instance_id"]): r for r in judge_rows}

    pw_path = RESULTS_DIR / f"{ns}_pairwise.json"
    pw_rows = json.loads(pw_path.read_text(encoding="utf-8")) if pw_path.exists() else []
    pw_map = {r["instance_id"]: r for r in pw_rows}

    def _agg_slice(slice_pairs: List[Tuple[ProjectSpec, CorpusTaskSpec]]) -> Dict[str, Any]:
        b_pass = c_pass = both = only_b = only_c = neither = 0
        b_toks: List[float] = []
        c_toks: List[float] = []
        b_turns: List[float] = []
        c_turns: List[float] = []
        b_wall: List[float] = []
        c_wall: List[float] = []
        b_docs: List[float] = []
        c_docs: List[float] = []
        b_viol = c_viol = b_app = c_app = 0
        pw_cleaned = pw_before = pw_tie = 0

        for _, task in slice_pairs:
            iid = task.instance_id
            bp = bool(eval_map.get(("before", iid), {}).get("passed", False))
            cp = bool(eval_map.get(("cleaned", iid), {}).get("passed", False))
            b_pass += int(bp)
            c_pass += int(cp)
            if bp and cp:
                both += 1
            elif bp and not cp:
                only_b += 1
            elif cp and not bp:
                only_c += 1
            else:
                neither += 1

            br = json.loads((out_root / "before" / iid / "result.json").read_text(encoding="utf-8"))
            cr = json.loads((out_root / "cleaned" / iid / "result.json").read_text(encoding="utf-8"))
            b_toks.append(float(br.get("prompt_tokens", 0)))
            c_toks.append(float(cr.get("prompt_tokens", 0)))
            b_turns.append(float(br.get("turns", 0)))
            c_turns.append(float(cr.get("turns", 0)))
            b_wall.append(float(br.get("wall_seconds", 0.0)))
            c_wall.append(float(cr.get("wall_seconds", 0.0)))
            b_docs.append(float(br.get("doc_reads", 0)))
            c_docs.append(float(cr.get("doc_reads", 0)))

            bj = judge_map.get(("before", iid))
            cj = judge_map.get(("cleaned", iid))
            if bj:
                b_viol += int(bj.get("violated", 0))
                b_app += int(bj.get("compliant", 0)) + int(bj.get("violated", 0))
            if cj:
                c_viol += int(cj.get("violated", 0))
                c_app += int(cj.get("compliant", 0)) + int(cj.get("violated", 0))

            pw = pw_map.get(iid)
            if pw:
                w = pw.get("winner_arm")
                if w == "cleaned":
                    pw_cleaned += 1
                elif w == "before":
                    pw_before += 1
                else:
                    pw_tie += 1

        n = len(slice_pairs)
        tok_diffs = [c - b for b, c in zip(b_toks, c_toks)]
        tok_ci = _bootstrap_ci_mean(tok_diffs) if tok_diffs else (0.0, 0.0)
        b_tok_mean = statistics.mean(b_toks) if b_toks else 0.0
        c_tok_mean = statistics.mean(c_toks) if c_toks else 0.0
        return {
            "n_tasks": n,
            "before_passed": b_pass,
            "cleaned_passed": c_pass,
            "before_pass_rate": round(b_pass / max(1, n), 4),
            "cleaned_pass_rate": round(c_pass / max(1, n), 4),
            "mcnemar": {
                "both": both,
                "before_only": only_b,
                "cleaned_only": only_c,
                "neither": neither,
                "p_exact": round(_mcnemar_exact(only_b, only_c), 6),
            },
            "compliance": {
                "before_violations": b_viol,
                "cleaned_violations": c_viol,
                "before_rate": round((b_app - b_viol) / max(1, b_app), 4) if b_app else None,
                "cleaned_rate": round((c_app - c_viol) / max(1, c_app), 4) if c_app else None,
            },
            "pairwise_ab": {
                "cleaned_wins": pw_cleaned,
                "before_wins": pw_before,
                "ties": pw_tie,
                "p_sign_test": round(_exact_sign_test_p(pw_cleaned, pw_before), 6),
            },
            "prompt_tokens": {
                "before_mean": round(b_tok_mean, 1),
                "cleaned_mean": round(c_tok_mean, 1),
                "delta_pct": round(100.0 * (c_tok_mean - b_tok_mean) / max(1.0, b_tok_mean), 2),
                "ci95_delta": [round(tok_ci[0], 1), round(tok_ci[1], 1)],
                "p_perm": round(_paired_sign_flip_p(tok_diffs), 6) if tok_diffs else 1.0,
            },
            "turns": {
                "before_mean": round(statistics.mean(b_turns), 2) if b_turns else 0.0,
                "cleaned_mean": round(statistics.mean(c_turns), 2) if c_turns else 0.0,
            },
            "wall_seconds": {
                "before_mean": round(statistics.mean(b_wall), 2) if b_wall else 0.0,
                "cleaned_mean": round(statistics.mean(c_wall), 2) if c_wall else 0.0,
            },
            "doc_reads": {
                "before_mean": round(statistics.mean(b_docs), 2) if b_docs else 0.0,
                "cleaned_mean": round(statistics.mean(c_docs), 2) if c_docs else 0.0,
            },
        }

    overall = _agg_slice(pairs)
    by_tier = {
        tier: _agg_slice([(s, t) for s, t in pairs if s.bloat_tier == tier])
        for tier in BLOAT_TIER_ORDER
        if any(s.bloat_tier == tier for s, _ in pairs)
    }
    by_arch = {
        arch: _agg_slice([(s, t) for s, t in pairs if s.archetype == arch])
        for arch in ARCHETYPE_ORDER
        if any(s.archetype == arch for s, _ in pairs)
    }

    summary = {
        "corpus": V2_CORPUS_NAME,
        "namespace": ns,
        "model": model,
        "reasoning_effort": reasoning_effort,
        "pilot": pilot,
        "overall": overall,
        "by_bloat_tier": by_tier,
        "by_archetype": by_arch,
    }
    json_path = RESULTS_DIR / f"{ns}_summary.json"
    _write_json_atomic(json_path, summary)

    md_lines = [
        f"# Experiment v2 Summary: `{ns}`",
        "",
        f"- Solver: `{model}` (reasoning_effort=`{reasoning_effort}`)",
        f"- Tasks: {overall['n_tasks']} paired tasks ({overall['n_tasks'] * 2} solver runs)",
        f"- Hidden pytest pass rate: **before {overall['before_passed']}/{overall['n_tasks']} "
        f"({overall['before_pass_rate']*100:.1f}%)** -> **cleaned {overall['cleaned_passed']}/{overall['n_tasks']} "
        f"({overall['cleaned_pass_rate']*100:.1f}%)** "
        f"(cleaned_only={overall['mcnemar']['cleaned_only']}, before_only={overall['mcnemar']['before_only']}, "
        f"McNemar p={overall['mcnemar']['p_exact']})",
        f"- Blinded rule violations: **before {overall['compliance']['before_violations']}** -> "
        f"**cleaned {overall['compliance']['cleaned_violations']}**",
        f"- Blinded Pairwise A/B: **cleaned wins {overall['pairwise_ab']['cleaned_wins']}**, "
        f"**before wins {overall['pairwise_ab']['before_wins']}**, **ties {overall['pairwise_ab']['ties']}** "
        f"(sign-test p={overall['pairwise_ab']['p_sign_test']})",
        f"- Prompt tokens: **{overall['prompt_tokens']['before_mean']:.0f}** -> "
        f"**{overall['prompt_tokens']['cleaned_mean']:.0f}** ({overall['prompt_tokens']['delta_pct']:+.2f}%, "
        f"p={overall['prompt_tokens']['p_perm']})",
        "",
        "## By Bloat Tier",
        "",
        "| Tier | Tasks | Before Pass | Cleaned Pass | Before Viol | Cleaned Viol | Pairwise (C/B/T) | Prompt Tok Δ% |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for tier, stats in by_tier.items():
        pw = stats["pairwise_ab"]
        md_lines.append(
            f"| {tier} | {stats['n_tasks']} | {stats['before_passed']}/{stats['n_tasks']} | "
            f"{stats['cleaned_passed']}/{stats['n_tasks']} | {stats['compliance']['before_violations']} | "
            f"{stats['compliance']['cleaned_violations']} | "
            f"{pw['cleaned_wins']}/{pw['before_wins']}/{pw['ties']} | "
            f"{stats['prompt_tokens']['delta_pct']:+.2f}% |"
        )

    md_path = RESULTS_DIR / f"{ns}_summary.md"
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print("\n".join(md_lines), flush=True)
    return summary


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entry point for Experiment v2 (`bulky-v2`)."""
    parser = argparse.ArgumentParser(description="Experiment v2 (`bulky-v2`) runner")
    sub = parser.add_subparsers(dest="cmd", required=True)

    def _add_common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--model", default=DEFAULT_V2_MODEL)
        p.add_argument("--reasoning-effort", default=DEFAULT_V2_EFFORT)
        p.add_argument("--pilot", action="store_true", help="Run stratified 6-project calibration pilot")
        p.add_argument("--projects", nargs="*", default=None)

    p_clean = sub.add_parser("clean-all")
    _add_common(p_clean)
    p_clean.add_argument("--workers", type=int, default=4)
    p_clean.add_argument("--force", action="store_true")
    p_clean.add_argument(
        "--arms",
        nargs="+",
        choices=list(COMPRESSION_PROFILES.keys()),
        default=["cleaned"],
    )

    p_run = sub.add_parser("run-all")
    _add_common(p_run)
    p_run.add_argument("--workers", type=int, default=6)
    p_run.add_argument("--force", action="store_true")
    p_run.add_argument("--arms", nargs="+", choices=list(ALL_V2_ARMS), default=list(CORPUS_ARMS))

    p_eval = sub.add_parser("evaluate-all")
    _add_common(p_eval)
    p_eval.add_argument("--workers", type=int, default=6)
    p_eval.add_argument("--arms", nargs="+", choices=list(ALL_V2_ARMS), default=list(CORPUS_ARMS))

    p_before = sub.add_parser("build-before")
    _add_common(p_before)

    p_judge = sub.add_parser("judge-all")
    _add_common(p_judge)
    p_judge.add_argument("--judge-model", default=None)
    p_judge.add_argument("--judge-effort", default="medium")
    p_judge.add_argument("--workers", type=int, default=4)

    p_pw = sub.add_parser("pairwise-judge")
    _add_common(p_pw)
    p_pw.add_argument("--judge-model", default=None)
    p_pw.add_argument("--judge-effort", default="medium")
    p_pw.add_argument("--workers", type=int, default=4)

    p_sum = sub.add_parser("summarize")
    _add_common(p_sum)

    args = parser.parse_args(argv)
    if args.cmd == "clean-all":
        clean_all_v2(
            model=args.model,
            reasoning_effort=args.reasoning_effort,
            workers=args.workers,
            project_ids=args.projects,
            pilot=args.pilot,
            force=args.force,
            arms=args.arms,
        )
    elif args.cmd == "run-all":
        run_all_v2(
            model=args.model,
            reasoning_effort=args.reasoning_effort,
            arms=args.arms,
            workers=args.workers,
            project_ids=args.projects,
            pilot=args.pilot,
            force=args.force,
        )
    elif args.cmd == "build-before":
        build_before_v2(project_ids=args.projects, pilot=args.pilot)
    elif args.cmd == "evaluate-all":
        evaluate_all_v2(
            model=args.model,
            reasoning_effort=args.reasoning_effort,
            arms=args.arms,
            workers=args.workers,
            project_ids=args.projects,
            pilot=args.pilot,
        )
    elif args.cmd == "judge-all":
        judge_all_v2(
            model=args.model,
            reasoning_effort=args.reasoning_effort,
            judge_model=args.judge_model,
            judge_effort=args.judge_effort,
            workers=args.workers,
            project_ids=args.projects,
            pilot=args.pilot,
        )
    elif args.cmd == "pairwise-judge":
        pairwise_judge_all_v2(
            model=args.model,
            reasoning_effort=args.reasoning_effort,
            judge_model=args.judge_model,
            judge_effort=args.judge_effort,
            workers=args.workers,
            project_ids=args.projects,
            pilot=args.pilot,
        )
    elif args.cmd == "summarize":
        summarize_v2(
            model=args.model,
            reasoning_effort=args.reasoning_effort,
            project_ids=args.projects,
            pilot=args.pilot,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
