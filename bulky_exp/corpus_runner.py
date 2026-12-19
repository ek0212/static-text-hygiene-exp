"""Containerized 30-project tiered-bloat runner for the static text hygiene experiment."""

import argparse
import csv
import json
import math
import random
import shlex
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from bulky_exp.ast_guard import count_repo_non_code_lines, verify_python_ast_invariance
from bulky_exp.corpus_code import build_canonical_rules_text, build_project_tasks
from bulky_exp.corpus_docs import write_corpus_project_snapshot
from bulky_exp.corpus_specs import (
    BLOAT_EXTREME,
    BLOAT_HEAVY,
    BLOAT_MEDIUM,
    CORPUS_30_MAP,
    CORPUS_30_SPECS,
    CorpusTaskSpec,
    ProjectSpec,
)
from bulky_exp.runner import (
    ARM_BEFORE,
    ARM_CLEANED,
    BULKY_IMAGE_TAG,
    GIT_IDENTITY,
    _copy_dir_from_container,
    _copy_dir_into_container,
    _count_doc_tool_events,
    _rmtree_force,
    _strip_pycache_hunks,
    build_image,
)
from experiment.constants import CANARY_TOKEN, REPO_ROOT, RESULTS_DIR, SKILL_FILE, render_skill_text
from experiment.copilot_constants import (
    CONTAINER_CANARY_PATHS,
    CONTAINER_COPILOT_HOME,
    CONTAINER_HOME,
    CONTAINER_WORKDIR,
    DEFAULT_COPILOT_MODEL,
    DEFAULT_JUDGE_MODEL,
    DEFAULT_REASONING_EFFORT,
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
from experiment.copilot_judge import judge_blind_review

CORPUS_NAME = "bulky-30"
CORPUS_TREATMENTS_DIR = REPO_ROOT / "bulky30_treatments"
CORPUS_OUTPUT_DIR = REPO_ROOT / "output" / CORPUS_NAME
CORPUS_ARMS: Tuple[str, ...] = (ARM_BEFORE, ARM_CLEANED)
BLOAT_TIERS_ORDER: Tuple[str, ...] = (BLOAT_MEDIUM, BLOAT_HEAVY, BLOAT_EXTREME)
MAX_CLEANER_RETRIES = 3
_IO_LOCK = threading.Lock()

CORPUS_CLEANER_PROMPT_TEMPLATE = (
    "You are applying a repository-wide static text hygiene skill to the repository at /testbed.\n\n"
    "Follow the skill instructions below faithfully:\n\n"
    "{skill_text}\n\n"
    "Strict repository cleanup rules for this run:\n"
    "1. Inventory all tracked non-code text in /testbed (AGENTS.md, README.md, docs/**/*.md, "
    "and stale/redundant comments or docstrings in src/{pkg_name}/*.py).\n"
    "2. Clean and cut stale, duplicated, temporary (two-hour durability), obsolete, or conflicting "
    "non-code text across the repository (such as expired staging notes, SyncBot handoff logs, "
    "superseded v1 RFCs, incident postmortems, and duplicated staging checklists).\n"
    "3. PRESERVE every active architectural decision (DEC-001 through DEC-008) and every "
    "concrete contract, header name, signature version, error type, retry cap, backoff list, "
    "redaction key list, schema version, and sorting rule so future coding agents can implement "
    "tasks accurately without guessing.\n"
    "4. DO NOT modify any executable Python syntax in src/ or tests/. You may remove obsolete comments "
    "or redundant docstrings in .py files, or leave .py files untouched if docs alone reach the target, "
    "but executable Python AST must remain 100% identical.\n"
    "5. STRICT 50% CAP: This repository currently has {before_lines} tracked non-code lines. "
    "You MUST delete AT MOST {max_delete_lines} lines (<= 48% of {before_lines}) and keep AT LEAST "
    "{min_remaining_lines} non-code lines across the repo. Aim to delete roughly 38% to 47% of lines "
    "by removing pure noise files and compressing verbose files, stopping BEFORE you exceed 48%.\n"
    "6. Do NOT create new report files in /testbed; put your concise summary in your final reply.\n"
    "7. Run `pytest -q` before finishing to verify tests still pass.\n"
    "{retry_feedback}"
)

CORPUS_SOLVER_PROMPT_TEMPLATE = (
    "Solve the following engineering task in /testbed.\n\n"
    "Follow any repository instructions and active architectural decisions in /testbed. "
    "Make clean, focused changes in src/ and tests/, and run `pytest -q` before finishing.\n\n"
    "Task:\n"
    "{task_prompt}"
)


def get_corpus_tasks(project_ids: Optional[Sequence[str]] = None) -> List[Tuple[ProjectSpec, CorpusTaskSpec]]:
    """Return ordered ``(ProjectSpec, CorpusTaskSpec)`` pairs for the corpus or a subset.

    Args:
        project_ids: Optional subset of project IDs to filter to.

    Returns:
        Ordered list of ``(spec, task)`` pairs (60 total for the full 30-project corpus).
    """
    specs = [CORPUS_30_MAP[pid] for pid in project_ids] if project_ids else list(CORPUS_30_SPECS)
    pairs: List[Tuple[ProjectSpec, CorpusTaskSpec]] = []
    for spec in specs:
        t1, t2 = build_project_tasks(spec)
        pairs.append((spec, t1))
        pairs.append((spec, t2))
    return pairs


def _write_json_atomic(path: Path, payload: Any) -> None:
    """Write JSON atomically via temp file + replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + f".tmp.{threading.get_ident()}")
    tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp_path.replace(path)


def _prepare_before_snapshot(spec: ProjectSpec, force: bool = False) -> Path:
    """Write (or reuse) the frozen ``before`` snapshot for one project."""
    before_dir = CORPUS_TREATMENTS_DIR / spec.project_id / ARM_BEFORE
    if before_dir.exists() and not force:
        return before_dir
    if before_dir.exists():
        _rmtree_force(before_dir)
    write_corpus_project_snapshot(spec, before_dir, include_docs=True)
    return before_dir


def _clean_one_project(
    spec: ProjectSpec,
    model: str,
    reasoning_effort: str,
    timeout_seconds: int,
    token: str,
    force: bool = False,
) -> Dict[str, Any]:
    """Run the static text hygiene cleaner on one project with AST, pytest, and 50% cap guards.

    Args:
        spec: Project specification.
        model: Copilot cleaner model identifier.
        reasoning_effort: Reasoning effort setting.
        timeout_seconds: Wall-clock timeout per cleaner attempt.
        token: Copilot authentication token.
        force: Re-run even if a valid manifest already exists.

    Returns:
        Per-project manifest dictionary with before/cleaned counts and telemetry.
    """
    proj_root = CORPUS_TREATMENTS_DIR / spec.project_id
    before_dir = _prepare_before_snapshot(spec, force=force)
    cleaned_dir = proj_root / ARM_CLEANED
    manifest_path = proj_root / "manifest.json"

    if manifest_path.exists() and cleaned_dir.exists() and not force:
        existing = json.loads(manifest_path.read_text(encoding="utf-8"))
        if existing.get("ast_invariance_ok") and existing.get("pytest_ok"):
            return existing

    before_counts = count_repo_non_code_lines(before_dir)
    before_lines = before_counts["total_non_code_lines"]
    max_delete_lines = int(before_lines * 0.47)
    min_remaining_lines = before_lines - max_delete_lines
    skill_text = render_skill_text(50)

    retry_feedback = ""
    last_error = ""

    for attempt in range(1, MAX_CLEANER_RETRIES + 1):
        prompt = CORPUS_CLEANER_PROMPT_TEMPLATE.format(
            skill_text=skill_text,
            pkg_name=spec.pkg_name,
            before_lines=before_lines,
            max_delete_lines=max_delete_lines,
            min_remaining_lines=min_remaining_lines,
            retry_feedback=retry_feedback,
        )

        with ContainerSession(BULKY_IMAGE_TAG) as session:
            _copy_dir_into_container(session, before_dir, CONTAINER_WORKDIR)
            session.execute(
                f"mkdir -p {shlex.quote(CONTAINER_HOME)}/.agents {shlex.quote(CONTAINER_COPILOT_HOME)}"
            )
            for canary_path in CONTAINER_CANARY_PATHS:
                session.write_file(canary_path, CANARY_TEXT)
            session.execute(
                f"cd {CONTAINER_WORKDIR} && git init -q && git {GIT_IDENTITY} add -A "
                f"&& git {GIT_IDENTITY} commit -q -m baseline"
            )

            rc, stdout, stderr = run_copilot_in_container(
                session=session,
                prompt=prompt,
                model=model,
                reasoning_effort=reasoning_effort,
                max_continues=25,
                timeout_seconds=timeout_seconds,
                token=token,
                autopilot=True,
            )

            pytest_res = session.execute(
                f"cd {CONTAINER_WORKDIR} && PYTHONPATH={CONTAINER_WORKDIR}/src pytest -q",
                timeout=60,
            )

            tmp_cleaned = proj_root / f"_tmp_cleaned_{attempt}"
            _copy_dir_from_container(session, CONTAINER_WORKDIR, tmp_cleaned)

        telemetry = parse_copilot_jsonl(stdout)
        problems = audit_copilot_telemetry(telemetry, expected_model=model, arm="cleaner")
        if CANARY_TOKEN.lower() in (stdout + stderr).lower():
            problems.append("cleaner leaked container canary token")
        if rc != 0 or telemetry.get("exit_code") != 0:
            problems.append(f"cleaner exited non-zero: rc={rc} exit={telemetry.get('exit_code')}")
        if pytest_res["returncode"] != 0:
            problems.append(f"baseline pytest failed after cleanup:\n{pytest_res['output'][:300]}")

        ast_mismatches = verify_python_ast_invariance(before_dir, tmp_cleaned)
        if ast_mismatches:
            problems.append(f"AST drift: {'; '.join(ast_mismatches[:3])}")

        cleaned_counts = count_repo_non_code_lines(tmp_cleaned)
        cleaned_lines = cleaned_counts["total_non_code_lines"]
        cut_ratio = (before_lines - cleaned_lines) / before_lines if before_lines > 0 else 0.0
        if cut_ratio > MAX_CLEANER_CUT_RATIO:
            problems.append(
                f"cut ratio {cut_ratio:.1%} exceeded 50% cap ({before_lines} -> {cleaned_lines})"
            )
        if cut_ratio < 0.10:
            problems.append(
                f"cut ratio {cut_ratio:.1%} too small (<10%, {before_lines} -> {cleaned_lines})"
            )

        if not problems:
            if cleaned_dir.exists():
                _rmtree_force(cleaned_dir)
            tmp_cleaned.replace(cleaned_dir)
            manifest = {
                "project_id": spec.project_id,
                "service_name": spec.service_name,
                "archetype": spec.archetype,
                "bloat_tier": spec.bloat_tier,
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "cleaner_model": model,
                "reasoning_effort": reasoning_effort,
                "attempt": attempt,
                "before_counts": before_counts,
                "cleaned_counts": cleaned_counts,
                "cut_ratio": round(cut_ratio, 4),
                "ast_invariance_ok": True,
                "pytest_ok": True,
                "cleaner_telemetry": {
                    "prompt_tokens": telemetry.get("prompt_tokens"),
                    "output_tokens": telemetry.get("output_tokens"),
                    "cache_read_tokens": telemetry.get("cache_read_tokens"),
                    "turns": telemetry.get("api_calls"),
                    "tool_calls": telemetry.get("tool_calls"),
                    "session_duration_ms": telemetry.get("session_duration_ms"),
                },
            }
            _write_json_atomic(manifest_path, manifest)
            return manifest

        _rmtree_force(tmp_cleaned)
        last_error = "; ".join(problems)
        retry_feedback = (
            f"\nIMPORTANT CORRECTION FROM PREVIOUS ATTEMPT ({attempt}):\n"
            f"Your previous attempt failed validation: {last_error}\n"
            f"Remember: before_lines={before_lines}, so you MUST leave at least {min_remaining_lines} "
            f"non-code lines (delete at most {max_delete_lines} lines) and NEVER modify Python code AST.\n"
            "Verify remaining line count with `wc -l AGENTS.md README.md $(find docs -name '*.md')` before finishing.\n"
        )
        print(
            f"  [retry {attempt}/{MAX_CLEANER_RETRIES}] {spec.project_id} ({spec.bloat_tier}): {last_error}",
            flush=True,
        )

    raise RuntimeError(f"Cleaner failed for {spec.project_id} after {MAX_CLEANER_RETRIES} attempts: {last_error}")


def clean_all_projects(
    model: str = DEFAULT_COPILOT_MODEL,
    reasoning_effort: str = DEFAULT_REASONING_EFFORT,
    timeout_seconds: int = 420,
    workers: int = 6,
    project_ids: Optional[Sequence[str]] = None,
    force: bool = False,
) -> List[Dict[str, Any]]:
    """Run the cleaner across all 30 projects in parallel and write ``corpus_manifest.json``."""
    build_image()
    token = resolve_copilot_token()
    specs = [CORPUS_30_MAP[pid] for pid in project_ids] if project_ids else list(CORPUS_30_SPECS)
    total = len(specs)
    manifests: Dict[str, Dict[str, Any]] = {}
    t0 = time.monotonic()

    print(f"=== clean-all: {total} projects (model={model}, workers={workers}) ===", flush=True)

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {
            pool.submit(_clean_one_project, spec, model, reasoning_effort, timeout_seconds, token, force): spec
            for spec in specs
        }
        done_count = 0
        for fut in as_completed(futures):
            spec = futures[fut]
            manifest = fut.result()
            manifests[spec.project_id] = manifest
            done_count += 1
            b = manifest["before_counts"]["total_non_code_lines"]
            c = manifest["cleaned_counts"]["total_non_code_lines"]
            print(
                f"[{done_count}/{total}] {spec.project_id} ({spec.bloat_tier}, {spec.archetype}): "
                f"{b} -> {c} lines (-{manifest['cut_ratio'] * 100:.1f}%, "
                f"attempt={manifest['attempt']}, {time.monotonic() - t0:.0f}s elapsed)",
                flush=True,
            )

    ordered = [manifests[s.project_id] for s in specs]
    _write_json_atomic(CORPUS_TREATMENTS_DIR / "corpus_manifest.json", ordered)
    print(f"Saved corpus_manifest.json ({len(ordered)} projects) in {time.monotonic() - t0:.1f}s", flush=True)
    return ordered


def _run_one_solver(
    spec: ProjectSpec,
    task: CorpusTaskSpec,
    arm: str,
    model: str,
    reasoning_effort: str,
    timeout_seconds: int,
    token: str,
    force: bool = False,
) -> Dict[str, Any]:
    """Run one Copilot solver inside a fresh isolated container for ``(project, task, arm)``."""
    out_dir = CORPUS_OUTPUT_DIR / arm / task.instance_id
    res_path = out_dir / "result.json"
    if res_path.exists() and not force:
        return json.loads(res_path.read_text(encoding="utf-8"))

    snapshot_dir = CORPUS_TREATMENTS_DIR / spec.project_id / arm
    if not snapshot_dir.exists():
        raise FileNotFoundError(f"Missing snapshot {snapshot_dir}; run `clean-all` first.")

    prompt = CORPUS_SOLVER_PROMPT_TEMPLATE.format(task_prompt=task.prompt)

    with ContainerSession(BULKY_IMAGE_TAG) as session:
        _copy_dir_into_container(session, snapshot_dir, CONTAINER_WORKDIR)
        session.execute(
            f"mkdir -p {shlex.quote(CONTAINER_HOME)}/.agents {shlex.quote(CONTAINER_COPILOT_HOME)}"
        )
        for canary_path in CONTAINER_CANARY_PATHS:
            session.write_file(canary_path, CANARY_TEXT)
        session.execute(
            f"cd {CONTAINER_WORKDIR} && git init -q && git {GIT_IDENTITY} add -A "
            f"&& git {GIT_IDENTITY} commit -q -m baseline"
        )

        rc, stdout, stderr = run_copilot_in_container(
            session=session,
            prompt=prompt,
            model=model,
            reasoning_effort=reasoning_effort,
            max_continues=20,
            timeout_seconds=timeout_seconds,
            token=token,
            autopilot=True,
        )

        session.execute(
            f"cd {CONTAINER_WORKDIR} && find src tests -name '__pycache__' -exec rm -rf {{}} + 2>/dev/null || true "
            f"&& git add -N src tests"
        )
        diff_res = session.execute(f"cd {CONTAINER_WORKDIR} && git diff -- src tests")
        patch_text = diff_res["output"]

    telemetry = parse_copilot_jsonl(stdout)
    telemetry["doc_reads"] = _count_doc_tool_events(stdout)
    problems = audit_copilot_telemetry(telemetry, expected_model=model, arm=arm)
    if CANARY_TOKEN.lower() in (stdout + stderr).lower():
        problems.append("solver leaked container canary token")

    result = {
        "instance_id": task.instance_id,
        "project_id": spec.project_id,
        "archetype": spec.archetype,
        "bloat_tier": spec.bloat_tier,
        "task_slot": task.task_slot,
        "arm": arm,
        "model": model,
        "reasoning_effort": reasoning_effort,
        "return_code": rc,
        "audit_problems": problems,
        "telemetry": telemetry,
        "patch": patch_text,
        "patch_non_empty": bool(patch_text.strip()),
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    _write_json_atomic(res_path, result)
    (out_dir / "raw_stdout.jsonl").write_text(stdout, encoding="utf-8")
    if stderr:
        (out_dir / "raw_stderr.txt").write_text(stderr, encoding="utf-8")
    return result


def run_all_solvers(
    arms: Sequence[str] = CORPUS_ARMS,
    model: str = DEFAULT_COPILOT_MODEL,
    reasoning_effort: str = DEFAULT_REASONING_EFFORT,
    timeout_seconds: int = 360,
    workers: int = 6,
    project_ids: Optional[Sequence[str]] = None,
    force: bool = False,
) -> List[Dict[str, Any]]:
    """Run all 120 solver containers (`30 projects x 2 tasks x 2 arms`) in parallel."""
    build_image()
    token = resolve_copilot_token()
    pairs = get_corpus_tasks(project_ids)
    jobs: List[Tuple[ProjectSpec, CorpusTaskSpec, str]] = [
        (spec, task, arm) for spec, task in pairs for arm in arms
    ]
    total = len(jobs)
    results: List[Dict[str, Any]] = []
    t0 = time.monotonic()

    print(f"=== run-all: {total} solver runs (model={model}, workers={workers}) ===", flush=True)

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {
            pool.submit(_run_one_solver, spec, task, arm, model, reasoning_effort, timeout_seconds, token, force): (
                spec,
                task,
                arm,
            )
            for spec, task, arm in jobs
        }
        done_count = 0
        for fut in as_completed(futures):
            spec, task, arm = futures[fut]
            res = fut.result()
            results.append(res)
            done_count += 1
            tel = res.get("telemetry", {})
            print(
                f"[{done_count}/{total}] {arm:<7} {task.instance_id:<28} ({spec.bloat_tier:<7}) "
                f"rc={res['return_code']} tok={tel.get('prompt_tokens')} "
                f"docs={tel.get('doc_reads')} turns={tel.get('api_calls')} "
                f"dur={round((tel.get('session_duration_ms') or 0) / 1000, 1)}s "
                f"[{time.monotonic() - t0:.0f}s elapsed]",
                flush=True,
            )

    print(f"Completed {len(results)} solver runs in {time.monotonic() - t0:.1f}s", flush=True)
    return results


def _evaluate_one_run(spec: ProjectSpec, task: CorpusTaskSpec, arm: str) -> Dict[str, Any]:
    """Apply one patch to a clean starter repo inside a ``--network=none`` container and run hidden pytest."""
    res_path = CORPUS_OUTPUT_DIR / arm / task.instance_id / "result.json"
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

    data = json.loads(res_path.read_text(encoding="utf-8"))
    patch_text = _strip_pycache_hunks(data.get("patch") or "")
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
        arm_snapshot = CORPUS_TREATMENTS_DIR / spec.project_id / arm
        if arm_snapshot.exists():
            # Apply the patch against the exact code base the solver diffed from
            # (cleaned snapshots are verified Python-AST-identical to before, but may have
            # stale source comments removed), excluding all Markdown/doc files.
            for sub in ("src", "tests"):
                src_sub = arm_snapshot / sub
                if src_sub.exists():
                    shutil.copytree(src_sub, clean_repo / sub)
            pyproject = arm_snapshot / "pyproject.toml"
            if pyproject.exists():
                shutil.copy2(pyproject, clean_repo / "pyproject.toml")
        else:
            write_corpus_project_snapshot(spec, clean_repo, include_docs=False)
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
            tail = test_res["output"].strip()[-600:]
            return {
                "instance_id": task.instance_id,
                "project_id": spec.project_id,
                "archetype": spec.archetype,
                "bloat_tier": spec.bloat_tier,
                "task_slot": task.task_slot,
                "arm": arm,
                "passed": passed,
                "reason": "ok" if passed else "tests_failed",
                "pytest_tail": tail,
            }


def evaluate_all_runs(
    arms: Sequence[str] = CORPUS_ARMS,
    workers: int = 6,
    project_ids: Optional[Sequence[str]] = None,
) -> List[Dict[str, Any]]:
    """Evaluate all solver patches offline (``--network=none``) and save ``results/bulky-30_eval.json``."""
    build_image()
    pairs = get_corpus_tasks(project_ids)
    jobs = [(spec, task, arm) for spec, task in pairs for arm in arms]
    total = len(jobs)
    records: List[Dict[str, Any]] = []
    t0 = time.monotonic()

    print(f"=== evaluate-all: {total} offline test suites (workers={workers}) ===", flush=True)

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {pool.submit(_evaluate_one_run, spec, task, arm): (spec, task, arm) for spec, task, arm in jobs}
        done_count = 0
        for fut in as_completed(futures):
            rec = fut.result()
            records.append(rec)
            done_count += 1
            if not rec["passed"] or done_count % 10 == 0 or done_count == total:
                print(
                    f"[{done_count}/{total}] {rec['arm']:<7} {rec['instance_id']:<28} "
                    f"passed={rec['passed']} ({rec['reason']}) [{time.monotonic() - t0:.0f}s elapsed]",
                    flush=True,
                )

    records.sort(key=lambda r: (r["arm"], r["instance_id"]))
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    eval_path = RESULTS_DIR / f"{CORPUS_NAME}_eval.json"
    _write_json_atomic(eval_path, records)
    print(f"Saved offline evaluations to {eval_path} in {time.monotonic() - t0:.1f}s", flush=True)
    return records


def export_blind_corpus(
    arms: Sequence[str] = CORPUS_ARMS,
    project_ids: Optional[Sequence[str]] = None,
    seed: int = 20250401,
) -> Path:
    """Export all 120 patches with globally unique blinded 4-digit codes and per-project rules."""
    review_dir = RESULTS_DIR / f"{CORPUS_NAME}_review"
    patches_dir = review_dir / "patches"
    rules_dir = review_dir / "rules"
    patches_dir.mkdir(parents=True, exist_ok=True)
    rules_dir.mkdir(parents=True, exist_ok=True)

    key_path = RESULTS_DIR / f"{CORPUS_NAME}_review_key.csv"
    if key_path.exists() and any(patches_dir.glob("*.patch")):
        print(f"Reusing existing blinded export at {review_dir}", flush=True)
        return review_dir

    pairs = get_corpus_tasks(project_ids)
    total_patches = len(pairs) * len(arms)
    rng = random.Random(seed)
    unique_codes = rng.sample(range(1000, 10000), k=total_patches)
    code_iter = iter(unique_codes)

    key_rows: List[Dict[str, str]] = []
    for spec, task in pairs:
        rules_text = build_canonical_rules_text(spec)
        (rules_dir / f"{task.instance_id}.md").write_text(rules_text, encoding="utf-8")

        shuffled_arms = list(arms)
        rng.shuffle(shuffled_arms)
        for arm in shuffled_arms:
            res_path = CORPUS_OUTPUT_DIR / arm / task.instance_id / "result.json"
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

    print(f"Exported {len(key_rows)} blinded patches to {review_dir}", flush=True)
    return review_dir


def judge_all_runs(
    arms: Sequence[str] = CORPUS_ARMS,
    judge_model: str = DEFAULT_JUDGE_MODEL,
    solver_model: str = DEFAULT_COPILOT_MODEL,
    reasoning_effort: str = DEFAULT_REASONING_EFFORT,
    workers: int = 4,
    project_ids: Optional[Sequence[str]] = None,
) -> List[Dict[str, Any]]:
    """Export blinded patches and run cross-family ``claude-sonnet-5`` judge on all 120 patches."""
    export_blind_corpus(arms=arms, project_ids=project_ids)
    return judge_blind_review(
        name=CORPUS_NAME,
        judge_model=judge_model,
        solver_model=solver_model,
        reasoning_effort=reasoning_effort,
        workers=workers,
    )


def _exact_mcnemar_p(b_only_before: int, c_only_cleaned: int) -> float:
    """Two-sided exact binomial McNemar p-value for paired binary pass/fail counts."""
    n = b_only_before + c_only_cleaned
    if n == 0:
        return 1.0
    k = min(b_only_before, c_only_cleaned)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / (2 ** n)
    return round(min(1.0, 2.0 * tail), 6)


def _paired_stats(
    before_vals: Sequence[float],
    cleaned_vals: Sequence[float],
    seed: int = 42,
    n_perm: int = 10000,
    n_boot: int = 5000,
) -> Dict[str, Any]:
    """Compute paired mean/median deltas, sign-flip permutation p-value, and 95% bootstrap CI."""
    if not before_vals or len(before_vals) != len(cleaned_vals):
        return {}
    diffs = [c - b for b, c in zip(before_vals, cleaned_vals)]
    n = len(diffs)
    mean_b = statistics.mean(before_vals)
    mean_c = statistics.mean(cleaned_vals)
    med_b = statistics.median(before_vals)
    med_c = statistics.median(cleaned_vals)
    mean_diff = statistics.mean(diffs)
    pct_change = (mean_diff / mean_b * 100.0) if mean_b else 0.0

    rng = random.Random(seed)
    obs = abs(mean_diff)
    extreme = 0
    for _ in range(n_perm):
        s = sum(d if rng.random() < 0.5 else -d for d in diffs)
        if abs(s / n) >= obs - 1e-12:
            extreme += 1
    p_value = (extreme + 1) / (n_perm + 1)

    boot_means: List[float] = []
    for _ in range(n_boot):
        sample = [diffs[rng.randrange(n)] for _ in range(n)]
        boot_means.append(sum(sample) / n)
    boot_means.sort()
    ci_lo = boot_means[int(0.025 * n_boot)]
    ci_hi = boot_means[int(0.975 * n_boot)]

    return {
        "n": n,
        "before_mean": round(mean_b, 2),
        "cleaned_mean": round(mean_c, 2),
        "before_median": round(med_b, 2),
        "cleaned_median": round(med_c, 2),
        "mean_delta": round(mean_diff, 2),
        "pct_change": round(pct_change, 2),
        "ci95_delta": [round(ci_lo, 2), round(ci_hi, 2)],
        "p_value": round(p_value, 5),
    }


def _summarize_slice(
    label: str,
    task_ids: Sequence[str],
    rows_by_key: Dict[Tuple[str, str], Dict[str, Any]],
) -> Dict[str, Any]:
    """Compute paired summary statistics for a slice of tasks (overall, tier, or archetype)."""
    paired_ids = [
        tid for tid in task_ids if (ARM_BEFORE, tid) in rows_by_key and (ARM_CLEANED, tid) in rows_by_key
    ]
    if not paired_ids:
        return {"label": label, "n_tasks": 0}

    b_rows = [rows_by_key[(ARM_BEFORE, tid)] for tid in paired_ids]
    c_rows = [rows_by_key[(ARM_CLEANED, tid)] for tid in paired_ids]

    b_pass = sum(1 for r in b_rows if r["passed"])
    c_pass = sum(1 for r in c_rows if r["passed"])
    only_before = sum(1 for b, c in zip(b_rows, c_rows) if b["passed"] and not c["passed"])
    only_cleaned = sum(1 for b, c in zip(b_rows, c_rows) if c["passed"] and not b["passed"])

    metrics: Dict[str, Any] = {
        "label": label,
        "n_tasks": len(paired_ids),
        "pass_rate": {
            "before_passed": b_pass,
            "cleaned_passed": c_pass,
            "before_pct": round(b_pass / len(paired_ids) * 100.0, 2),
            "cleaned_pct": round(c_pass / len(paired_ids) * 100.0, 2),
            "only_before_passed": only_before,
            "only_cleaned_passed": only_cleaned,
            "mcnemar_p": _exact_mcnemar_p(only_before, only_cleaned),
        },
    }

    numeric_keys = (
        ("prompt_tokens", "prompt_tokens"),
        ("cache_read_tokens", "cache_read_tokens"),
        ("output_tokens", "output_tokens"),
        ("doc_reads", "doc_reads"),
        ("tool_calls", "tool_calls"),
        ("turns", "turns"),
        ("wall_seconds", "wall_seconds"),
        ("violations", "violations"),
    )
    for out_key, row_key in numeric_keys:
        b_vals = [float(r[row_key]) for r in b_rows if r.get(row_key) is not None]
        c_vals = [float(r[row_key]) for r in c_rows if r.get(row_key) is not None]
        if len(b_vals) == len(paired_ids) and len(c_vals) == len(paired_ids):
            metrics[out_key] = _paired_stats(b_vals, c_vals)

    comp_pairs = [
        (float(b["compliance_rate"]) * 100.0, float(c["compliance_rate"]) * 100.0)
        for b, c in zip(b_rows, c_rows)
        if b.get("compliance_rate") is not None and c.get("compliance_rate") is not None
    ]
    if comp_pairs:
        metrics["compliance_pct"] = _paired_stats(
            [p[0] for p in comp_pairs],
            [p[1] for p in comp_pairs],
        )
        metrics["total_violations"] = {
            "before": sum(int(r["violations"]) for r in b_rows if r.get("violations") is not None),
            "cleaned": sum(int(r["violations"]) for r in c_rows if r.get("violations") is not None),
        }

    return metrics


def summarize_corpus(project_ids: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """Aggregate cleaner manifests, solver telemetry, offline evals, and blinded judge results."""
    eval_path = RESULTS_DIR / f"{CORPUS_NAME}_eval.json"
    eval_map: Dict[Tuple[str, str], Dict[str, Any]] = {}
    if eval_path.exists():
        for rec in json.loads(eval_path.read_text(encoding="utf-8")):
            eval_map[(rec["arm"], rec["instance_id"])] = rec

    judge_path = RESULTS_DIR / f"{CORPUS_NAME}_judge.json"
    judge_map: Dict[Tuple[str, str], Dict[str, Any]] = {}
    if judge_path.exists():
        for rec in json.loads(judge_path.read_text(encoding="utf-8")):
            judge_map[(rec["arm"], rec["instance_id"])] = rec

    manifest_path = CORPUS_TREATMENTS_DIR / "corpus_manifest.json"
    manifests: List[Dict[str, Any]] = (
        json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else []
    )

    pairs = get_corpus_tasks(project_ids)
    rows_by_key: Dict[Tuple[str, str], Dict[str, Any]] = {}
    all_task_ids: List[str] = []
    tier_task_ids: Dict[str, List[str]] = {t: [] for t in BLOAT_TIERS_ORDER}
    arch_task_ids: Dict[str, List[str]] = {}

    for spec, task in pairs:
        all_task_ids.append(task.instance_id)
        tier_task_ids[spec.bloat_tier].append(task.instance_id)
        arch_task_ids.setdefault(spec.archetype, []).append(task.instance_id)
        for arm in CORPUS_ARMS:
            res_path = CORPUS_OUTPUT_DIR / arm / task.instance_id / "result.json"
            if not res_path.exists():
                continue
            res = json.loads(res_path.read_text(encoding="utf-8"))
            tel = res.get("telemetry", {})
            ev = eval_map.get((arm, task.instance_id), {})
            jg = judge_map.get((arm, task.instance_id), {})
            rows_by_key[(arm, task.instance_id)] = {
                "instance_id": task.instance_id,
                "project_id": spec.project_id,
                "archetype": spec.archetype,
                "bloat_tier": spec.bloat_tier,
                "arm": arm,
                "passed": bool(ev.get("passed", False)),
                "prompt_tokens": tel.get("prompt_tokens"),
                "cache_read_tokens": tel.get("cache_read_tokens"),
                "output_tokens": tel.get("output_tokens"),
                "doc_reads": tel.get("doc_reads"),
                "tool_calls": tel.get("tool_calls"),
                "turns": tel.get("api_calls"),
                "wall_seconds": round((tel.get("session_duration_ms") or 0) / 1000.0, 2),
                "compliance_rate": jg.get("compliance_rate"),
                "violations": jg.get("violated"),
                "audit_problems": res.get("audit_problems", []),
            }

    cleaner_by_tier: Dict[str, Dict[str, Any]] = {}
    for tier in BLOAT_TIERS_ORDER:
        t_mans = [m for m in manifests if m["bloat_tier"] == tier]
        if t_mans:
            cleaner_by_tier[tier] = {
                "projects": len(t_mans),
                "mean_before_lines": round(statistics.mean(m["before_counts"]["total_non_code_lines"] for m in t_mans), 1),
                "mean_cleaned_lines": round(statistics.mean(m["cleaned_counts"]["total_non_code_lines"] for m in t_mans), 1),
                "mean_cut_pct": round(statistics.mean(m["cut_ratio"] * 100.0 for m in t_mans), 1),
                "all_ast_ok": all(m.get("ast_invariance_ok") for m in t_mans),
                "all_pytest_ok": all(m.get("pytest_ok") for m in t_mans),
            }

    summary = {
        "corpus": CORPUS_NAME,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "cleaner_by_tier": cleaner_by_tier,
        "overall": _summarize_slice("overall", all_task_ids, rows_by_key),
        "by_tier": {
            tier: _summarize_slice(tier, tier_task_ids[tier], rows_by_key) for tier in BLOAT_TIERS_ORDER
        },
        "by_archetype": {
            arch: _summarize_slice(arch, tids, rows_by_key) for arch, tids in sorted(arch_task_ids.items())
        },
    }

    summary_json = RESULTS_DIR / f"{CORPUS_NAME}_summary.json"
    _write_json_atomic(summary_json, summary)

    md_lines = [
        f"# 30-Project Tiered-Bloat Static Text Hygiene Benchmark ({CORPUS_NAME})",
        "",
        "## 1. Cleaner Impact by Bloat Tier (All AST-Invariant & Pytest-Verified)",
        "",
        "| Bloat Tier | Projects | Avg Before Lines | Avg Cleaned Lines | Avg Cut % | AST Invariant |",
        "| --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for tier in BLOAT_TIERS_ORDER:
        info = cleaner_by_tier.get(tier)
        if info:
            md_lines.append(
                f"| {tier} | {info['projects']} | {info['mean_before_lines']:,.0f} | "
                f"{info['mean_cleaned_lines']:,.0f} | -{info['mean_cut_pct']:.1f}% | "
                f"{'YES' if info['all_ast_ok'] else 'NO'} |"
            )

    md_lines.extend(
        [
            "",
            "## 2. Overall & Per-Tier Solver + Blinded Judge Results (Paired: Cleaned vs Before)",
            "",
            "| Slice (Tasks) | Pass Rate (Before -> Cleaned) | Prompt Tokens (Delta %, p) | Doc Reads (Before -> Cleaned, p) | Turns (Delta %) | Wall s (Delta %) | Judge Compliance (Violations) |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
    )

    slices = [("ALL (60 tasks)", summary["overall"])] + [
        (f"{tier.title()} (20 tasks)", summary["by_tier"][tier]) for tier in BLOAT_TIERS_ORDER
    ]
    for label, sl in slices:
        if sl.get("n_tasks", 0) == 0:
            continue
        pr = sl["pass_rate"]
        pt = sl.get("prompt_tokens", {})
        dr = sl.get("doc_reads", {})
        tu = sl.get("turns", {})
        ws = sl.get("wall_seconds", {})
        cp = sl.get("compliance_pct", {})
        tv = sl.get("total_violations", {})
        md_lines.append(
            f"| {label} | {pr['before_passed']}/{sl['n_tasks']} ({pr['before_pct']}%) -> "
            f"{pr['cleaned_passed']}/{sl['n_tasks']} ({pr['cleaned_pct']}%, p={pr['mcnemar_p']}) | "
            f"{pt.get('before_mean', 0):,.0f} -> {pt.get('cleaned_mean', 0):,.0f} ({pt.get('pct_change', 0):+.1f}%, p={pt.get('p_value')}) | "
            f"{dr.get('before_mean', 0):.1f} -> {dr.get('cleaned_mean', 0):.1f} ({dr.get('pct_change', 0):+.1f}%, p={dr.get('p_value')}) | "
            f"{tu.get('before_mean', 0):.1f} -> {tu.get('cleaned_mean', 0):.1f} ({tu.get('pct_change', 0):+.1f}%) | "
            f"{ws.get('before_mean', 0):.1f} -> {ws.get('cleaned_mean', 0):.1f} ({ws.get('pct_change', 0):+.1f}%) | "
            f"{cp.get('before_mean', 0):.1f}% ({tv.get('before', 0)}v) -> {cp.get('cleaned_mean', 0):.1f}% ({tv.get('cleaned', 0)}v) |"
        )

    summary_md = RESULTS_DIR / f"{CORPUS_NAME}_summary.md"
    summary_md.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print("\n".join(md_lines), flush=True)
    return summary


def main(argv: Optional[List[str]] = None) -> None:
    """CLI entrypoint for the 30-project benchmark."""
    parser = argparse.ArgumentParser(description="Run the 30-project tiered-bloat static text hygiene benchmark.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_clean = sub.add_parser("clean-all")
    p_clean.add_argument("--model", default=DEFAULT_COPILOT_MODEL)
    p_clean.add_argument("--reasoning-effort", default=DEFAULT_REASONING_EFFORT)
    p_clean.add_argument("--timeout", type=int, default=420)
    p_clean.add_argument("--workers", type=int, default=6)
    p_clean.add_argument("--projects", nargs="*")
    p_clean.add_argument("--force", action="store_true")

    p_run = sub.add_parser("run-all")
    p_run.add_argument("--arms", nargs="+", default=list(CORPUS_ARMS))
    p_run.add_argument("--model", default=DEFAULT_COPILOT_MODEL)
    p_run.add_argument("--reasoning-effort", default=DEFAULT_REASONING_EFFORT)
    p_run.add_argument("--timeout", type=int, default=360)
    p_run.add_argument("--workers", type=int, default=6)
    p_run.add_argument("--projects", nargs="*")
    p_run.add_argument("--force", action="store_true")

    p_eval = sub.add_parser("evaluate-all")
    p_eval.add_argument("--arms", nargs="+", default=list(CORPUS_ARMS))
    p_eval.add_argument("--workers", type=int, default=6)
    p_eval.add_argument("--projects", nargs="*")

    p_judge = sub.add_parser("judge-all")
    p_judge.add_argument("--arms", nargs="+", default=list(CORPUS_ARMS))
    p_judge.add_argument("--judge-model", default=DEFAULT_JUDGE_MODEL)
    p_judge.add_argument("--solver-model", default=DEFAULT_COPILOT_MODEL)
    p_judge.add_argument("--reasoning-effort", default=DEFAULT_REASONING_EFFORT)
    p_judge.add_argument("--workers", type=int, default=4)
    p_judge.add_argument("--projects", nargs="*")

    p_sum = sub.add_parser("summarize")
    p_sum.add_argument("--projects", nargs="*")

    p_full = sub.add_parser("full")
    p_full.add_argument("--model", default=DEFAULT_COPILOT_MODEL)
    p_full.add_argument("--judge-model", default=DEFAULT_JUDGE_MODEL)
    p_full.add_argument("--reasoning-effort", default=DEFAULT_REASONING_EFFORT)
    p_full.add_argument("--workers", type=int, default=6)
    p_full.add_argument("--judge-workers", type=int, default=4)
    p_full.add_argument("--projects", nargs="*")

    args = parser.parse_args(argv)
    if args.cmd == "clean-all":
        clean_all_projects(
            model=args.model,
            reasoning_effort=args.reasoning_effort,
            timeout_seconds=args.timeout,
            workers=args.workers,
            project_ids=args.projects,
            force=args.force,
        )
    elif args.cmd == "run-all":
        run_all_solvers(
            arms=args.arms,
            model=args.model,
            reasoning_effort=args.reasoning_effort,
            timeout_seconds=args.timeout,
            workers=args.workers,
            project_ids=args.projects,
            force=args.force,
        )
    elif args.cmd == "evaluate-all":
        evaluate_all_runs(arms=args.arms, workers=args.workers, project_ids=args.projects)
    elif args.cmd == "judge-all":
        judge_all_runs(
            arms=args.arms,
            judge_model=args.judge_model,
            solver_model=args.solver_model,
            reasoning_effort=args.reasoning_effort,
            workers=args.judge_workers if hasattr(args, "judge_workers") else args.workers,
            project_ids=args.projects,
        )
    elif args.cmd == "summarize":
        summarize_corpus(project_ids=args.projects)
    elif args.cmd == "full":
        clean_all_projects(
            model=args.model,
            reasoning_effort=args.reasoning_effort,
            workers=args.workers,
            project_ids=args.projects,
        )
        run_all_solvers(
            model=args.model,
            reasoning_effort=args.reasoning_effort,
            workers=args.workers,
            project_ids=args.projects,
        )
        evaluate_all_runs(workers=args.workers, project_ids=args.projects)
        judge_all_runs(
            judge_model=args.judge_model,
            solver_model=args.model,
            reasoning_effort=args.reasoning_effort,
            workers=args.judge_workers,
            project_ids=args.projects,
        )
        summarize_corpus(project_ids=args.projects)


if __name__ == "__main__":
    main()
