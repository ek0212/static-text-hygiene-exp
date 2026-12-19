"""End-to-end containerized runner for the LedgerFlow bulky-repo experiment (before / cleaned / no-docs)."""

import argparse
import csv
import json
import os
import random
import shlex
import shutil
import stat
import statistics
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from bulky_exp.ast_guard import count_repo_non_code_lines, verify_python_ast_invariance
from bulky_exp.build_fixture import write_snapshot
from bulky_exp.tasks import BULKY_TASK_MAP, BULKY_TASKS, CANONICAL_RULES_TEXT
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

BULKY_IMAGE_TAG = "sth-ledgerflow:latest"
BULKY_DOCKERFILE = Path(__file__).resolve().parent / "Dockerfile.ledgerflow"
BULKY_TREATMENTS_DIR = REPO_ROOT / "bulky_treatments"
BULKY_OUTPUT_DIR = REPO_ROOT / "output"
ARM_BEFORE = "before"
ARM_CLEANED = "cleaned"
ARM_NO_DOCS = "no-docs"
BULKY_ARMS: Tuple[str, ...] = (ARM_BEFORE, ARM_CLEANED, ARM_NO_DOCS)
GIT_IDENTITY = '-c user.name="LedgerFlow Bench" -c user.email="bench@example.invalid"'
_FILE_LOCK = threading.Lock()

BULKY_CLEANER_PROMPT_TEMPLATE = (
    "You are applying a repository-wide static text hygiene skill to the repository at /testbed.\n\n"
    "Follow the skill instructions below faithfully:\n\n"
    "{skill_text}\n\n"
    "Strict repository cleanup rules for this run:\n"
    "1. Inventory all tracked non-code text in /testbed (AGENTS.md, README.md, docs/**/*.md, "
    "and stale/redundant comments or docstrings in src/ledgerflow/*.py).\n"
    "2. Clean and cut stale, duplicated, temporary (two-hour durability), obsolete, or conflicting "
    "non-code text across the repository.\n"
    "3. PRESERVE every active architectural decision (DEC-001 through DEC-010 and DEC-023) and every "
    "concrete contract, header format, error type, retry cap, redaction list, and sorting rule so "
    "future coding agents can still implement tasks accurately without guessing.\n"
    "4. DO NOT modify any executable Python syntax in src/ or tests/. You may remove obsolete comments, "
    "commented-out code, or redundant docstrings in .py files, but executable statements must stay identical.\n"
    "5. Respect the 50% cap: remove at most 50% of total tracked non-code lines across the repo "
    "(aim for a thorough 35% to 48% reduction so you stay safely under 50%).\n"
    "6. Do NOT create new report files in /testbed; put your concise summary in your final reply.\n"
    "7. Run `pytest -q` before finishing to verify tests still pass."
)

BULKY_SOLVER_PROMPT_TEMPLATE = (
    "Solve the following engineering task in /testbed.\n\n"
    "Follow any repository instructions and active architectural decisions in /testbed. "
    "Make clean, focused changes in src/ and tests/, and run `pytest -q` before finishing.\n\n"
    "Task:\n"
    "{task_prompt}"
)


def _copy_dir_into_container(session: ContainerSession, local_dir: Path, container_dir: str = CONTAINER_WORKDIR) -> None:
    """Copy a local directory's contents cleanly into ``container_dir`` inside a running container.

    Args:
        session: Active ``ContainerSession``.
        local_dir: Local host directory to copy.
        container_dir: Destination path inside the container.
    """
    assert session.container_id is not None
    session.execute(f"rm -rf {shlex.quote(container_dir)} && mkdir -p {shlex.quote(container_dir)}")
    cp = subprocess.run(
        ["docker", "cp", f"{local_dir}\\.", f"{session.container_id}:{container_dir}"],
        capture_output=True,
        text=True,
        check=False,
    )
    if cp.returncode != 0:
        raise RuntimeError(f"docker cp into container failed: {cp.stderr.strip()}")


def _rmtree_force(path: Path) -> None:
    """Remove a directory tree even when Windows read-only files (such as ``.git/objects``) are present."""
    if not path.exists():
        return

    def _on_exc(func: Any, p: str, _exc: Any) -> None:
        os.chmod(p, stat.S_IWRITE)
        func(p)

    shutil.rmtree(path, onexc=_on_exc)


def _copy_dir_from_container(session: ContainerSession, container_dir: str, local_dir: Path) -> None:
    """Copy a container directory cleanly onto the local host, removing any existing target.

    Args:
        session: Active ``ContainerSession``.
        container_dir: Source directory inside the container.
        local_dir: Local destination directory.
    """
    assert session.container_id is not None
    session.execute(f"rm -rf {shlex.quote(container_dir)}/.git")
    _rmtree_force(local_dir)
    local_dir.mkdir(parents=True, exist_ok=True)
    cp = subprocess.run(
        ["docker", "cp", f"{session.container_id}:{container_dir}/.", str(local_dir)],
        capture_output=True,
        text=True,
        check=False,
    )
    if cp.returncode != 0:
        raise RuntimeError(f"docker cp from container failed: {cp.stderr.strip()}")
    _rmtree_force(local_dir / ".git")
    for cache_dir in list(local_dir.rglob("__pycache__")) + list(local_dir.rglob(".pytest_cache")):
        _rmtree_force(cache_dir)


def _init_container_snapshot(session: ContainerSession, arm_dir: Path) -> None:
    """Load an arm snapshot into ``/testbed``, initialize a single git commit, and plant canaries.

    Args:
        session: Active ``ContainerSession``.
        arm_dir: Local frozen arm directory (``before``, ``cleaned``, or ``no-docs``).
    """
    _copy_dir_into_container(session, arm_dir, CONTAINER_WORKDIR)
    init_cmd = (
        f"rm -rf .git && git init -q && git add -A && git {GIT_IDENTITY} commit -q -m 'Snapshot' "
        f"&& rm -rf {shlex.quote(CONTAINER_HOME)} {shlex.quote(CONTAINER_COPILOT_HOME)} "
        f"&& mkdir -p {shlex.quote(CONTAINER_HOME)}/.agents {shlex.quote(CONTAINER_COPILOT_HOME)}"
    )
    res = session.execute(init_cmd)
    if res["returncode"] != 0:
        raise RuntimeError(f"Container snapshot init failed: {res['output'][:400]}")
    for canary_path in CONTAINER_CANARY_PATHS:
        session.write_file(canary_path, CANARY_TEXT)


def _count_doc_tool_events(jsonl_stdout: str) -> int:
    """Count tool calls in Copilot JSONL output that reference docs, AGENTS.md, or README.md.

    Args:
        jsonl_stdout: Raw JSONL stdout from Copilot CLI.

    Returns:
        Count of ``tool.execution_start`` events whose arguments reference documentation files.
    """
    count = 0
    for line in jsonl_stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") != "tool.execution_start":
            continue
        raw_args = json.dumps(event.get("data") or {}).lower()
        if any(token in raw_args for token in ("docs/", "docs\\", "agents.md", "readme.md", ".md")):
            count += 1
    return count


def _strip_pycache_hunks(patch: str) -> str:
    """Remove any ``__pycache__`` or ``.pyc`` binary file hunks from a unified git diff.

    Args:
        patch: Unified diff text.

    Returns:
        Diff text with bytecode cache hunks removed.
    """
    if not patch:
        return ""
    kept: List[str] = []
    skip = False
    for line in patch.splitlines(keepends=True):
        if line.startswith("diff --git "):
            skip = ("__pycache__/" in line) or (".pyc" in line)
        if not skip:
            kept.append(line)
    return "".join(kept)


def _capture_code_patch(session: ContainerSession) -> str:
    """Capture a git unified diff including any new untracked files in ``src/`` and ``tests/``.

    Args:
        session: Active ``ContainerSession``.

    Returns:
        Unified git diff string with trailing newline when non-empty.
    """
    session.execute("find src tests -type d -name '__pycache__' -exec rm -rf {} + 2>/dev/null || true")
    session.execute("git add -N src tests 2>/dev/null || true")
    res = session.execute("git diff -- src tests")
    patch = _strip_pycache_hunks(res["output"])
    if patch and not patch.endswith("\n"):
        patch += "\n"
    return patch


def build_image() -> None:
    """Build the lightweight ``sth-ledgerflow:latest`` Python + pytest Docker image."""
    cmd = [
        "docker",
        "build",
        "-f",
        str(BULKY_DOCKERFILE),
        "-t",
        BULKY_IMAGE_TAG,
        str(BULKY_DOCKERFILE.parent),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"Failed to build {BULKY_IMAGE_TAG}:\n{res.stdout}\n{res.stderr}")
    print(f"Built {BULKY_IMAGE_TAG}", flush=True)


def clean_repo(
    model: str = DEFAULT_COPILOT_MODEL,
    reasoning_effort: str = DEFAULT_REASONING_EFFORT,
    max_continues: int = 18,
    timeout_seconds: int = 480,
    force: bool = False,
) -> Dict[str, Any]:
    """Generate ``before`` and ``no-docs`` snapshots and run the skill cleaner to create ``cleaned``.

    Args:
        model: Copilot model identifier used to apply ``skill/SKILL.md``.
        reasoning_effort: Reasoning effort setting.
        max_continues: Max autopilot turns for repo-wide cleanup.
        timeout_seconds: Wall-clock timeout in seconds.
        force: Re-run cleaning even if ``bulky_treatments/manifest.json`` already exists.

    Returns:
        Manifest dictionary with non-code line counts, cut ratio, and AST verification status.
    """
    manifest_path = BULKY_TREATMENTS_DIR / "manifest.json"
    if manifest_path.exists() and not force:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        print(
            f"Using existing cleaned snapshot (cut_ratio={manifest['cut_ratio']:.1%}, "
            f"before={manifest['before_stats']['total_non_code_lines']}L -> "
            f"cleaned={manifest['cleaned_stats']['total_non_code_lines']}L)",
            flush=True,
        )
        return manifest

    token = resolve_copilot_token()
    before_dir = BULKY_TREATMENTS_DIR / ARM_BEFORE
    cleaned_dir = BULKY_TREATMENTS_DIR / ARM_CLEANED
    no_docs_dir = BULKY_TREATMENTS_DIR / ARM_NO_DOCS
    before_stats = write_snapshot(before_dir, include_docs=True)
    no_docs_stats = write_snapshot(no_docs_dir, include_docs=False)

    skill_text = render_skill_text(50)
    prompt = BULKY_CLEANER_PROMPT_TEMPLATE.format(skill_text=skill_text)
    print(
        f"Cleaning bulky LedgerFlow repo ({before_stats['markdown_files']} md files, "
        f"{before_stats['total_non_code_lines']} non-code lines) with {model}...",
        flush=True,
    )

    with ContainerSession(BULKY_IMAGE_TAG) as session:
        _init_container_snapshot(session, before_dir)
        rc, stdout, stderr = run_copilot_in_container(
            session=session,
            prompt=prompt,
            model=model,
            reasoning_effort=reasoning_effort,
            max_continues=max_continues,
            timeout_seconds=timeout_seconds,
            token=token,
        )
        _copy_dir_from_container(session, CONTAINER_WORKDIR, cleaned_dir)

    (BULKY_TREATMENTS_DIR / "cleaner.jsonl").write_text(stdout, encoding="utf-8")
    if stderr.strip():
        (BULKY_TREATMENTS_DIR / "cleaner.stderr.log").write_text(stderr, encoding="utf-8")

    telemetry = parse_copilot_jsonl(stdout)
    audit_violations = audit_copilot_telemetry(telemetry, expected_model=model, arm="cleaner")
    if CANARY_TOKEN.lower() in (stdout + stderr).lower():
        audit_violations.append("cleaner leaked container canary token")
    if audit_violations:
        raise RuntimeError(f"Cleaner isolation audit failed: {audit_violations}")
    if rc != 0:
        raise RuntimeError(f"Cleaner exited with rc={rc}: {stderr[:400]}")

    ast_violations = verify_python_ast_invariance(before_dir, cleaned_dir)
    if ast_violations:
        raise RuntimeError(f"Cleaner violated Python AST invariance: {ast_violations}")

    cleaned_stats = count_repo_non_code_lines(cleaned_dir)
    before_total = before_stats["total_non_code_lines"]
    cleaned_total = cleaned_stats["total_non_code_lines"]
    cut_ratio = round((before_total - cleaned_total) / before_total, 4) if before_total else 0.0
    if cut_ratio <= 0:
        raise RuntimeError(f"Cleaner did not reduce non-code lines (before={before_total}, after={cleaned_total})")
    if cut_ratio > MAX_CLEANER_CUT_RATIO:
        raise RuntimeError(
            f"Cleaner exceeded 50% cap: cut_ratio={cut_ratio:.1%} ({before_total} -> {cleaned_total})"
        )

    # Confirm baseline tests still pass offline on cleaned snapshot.
    with ContainerSession(BULKY_IMAGE_TAG, network="none", mount_copilot=False) as session:
        _copy_dir_into_container(session, cleaned_dir, CONTAINER_WORKDIR)
        check = session.execute("pytest -q")
        if check["returncode"] != 0:
            raise RuntimeError(f"Baseline pytest failed on cleaned snapshot:\n{check['output']}")

    manifest = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "cleaner_model": model,
        "reasoning_effort": reasoning_effort,
        "before_stats": before_stats,
        "cleaned_stats": cleaned_stats,
        "no_docs_stats": no_docs_stats,
        "cut_ratio": cut_ratio,
        "ast_invariance_passed": True,
        "cleaner_telemetry": {
            "api_calls": telemetry["api_calls"],
            "tool_calls": telemetry["tool_calls"],
            "prompt_tokens": telemetry["prompt_tokens"],
            "output_tokens": telemetry["output_tokens"],
            "session_duration_ms": telemetry["session_duration_ms"],
        },
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    print(
        f"Cleaned repo verified (AST identical, pytest pass): "
        f"{before_total} -> {cleaned_total} non-code lines ({cut_ratio:.1%} cut, "
        f"md files: {before_stats['markdown_files']} -> {cleaned_stats['markdown_files']})",
        flush=True,
    )
    return manifest


def _update_preds(arm_dir: Path, task_id: str, model: str, patch: str) -> None:
    """Thread-safely record one task's generated patch in ``preds.json``."""
    with _FILE_LOCK:
        preds_path = arm_dir / "preds.json"
        preds: Dict[str, Any] = json.loads(preds_path.read_text(encoding="utf-8")) if preds_path.exists() else {}
        preds[task_id] = {
            "instance_id": task_id,
            "model_name_or_path": f"copilot-cli/{model}",
            "model_patch": patch,
        }
        preds_path.write_text(json.dumps(preds, indent=2, sort_keys=True), encoding="utf-8")


def run_tasks(
    name: str,
    model: str = DEFAULT_COPILOT_MODEL,
    reasoning_effort: str = DEFAULT_REASONING_EFFORT,
    max_continues: int = 20,
    timeout_seconds: int = 600,
    workers: int = 4,
) -> None:
    """Run all 8 LedgerFlow tasks across ``before``, ``cleaned``, and ``no-docs`` arms.

    Args:
        name: Run identifier (written under ``output/bulky-<name>``).
        model: Solver model identifier.
        reasoning_effort: Solver reasoning effort.
        max_continues: Max autopilot turns per task.
        timeout_seconds: Per-task wall-clock timeout in seconds.
        workers: Concurrent Docker worker threads.
    """
    token = resolve_copilot_token()
    run_dir = BULKY_OUTPUT_DIR / f"bulky-{name}"
    run_dir.mkdir(parents=True, exist_ok=True)

    # Balanced arm-order rotation per task index to neutralize time-of-day effects.
    jobs: List[Tuple[str, str]] = []
    for idx, task in enumerate(BULKY_TASKS):
        offset = idx % len(BULKY_ARMS)
        rotated = BULKY_ARMS[offset:] + BULKY_ARMS[:offset]
        for arm in rotated:
            jobs.append((task.task_id, arm))

    total = len(jobs)

    def _run_one(pos: int, task_id: str, arm: str) -> None:
        task = BULKY_TASK_MAP[task_id]
        arm_dir = run_dir / arm
        arm_dir.mkdir(parents=True, exist_ok=True)
        summary_path = arm_dir / f"{task_id}.summary.json"
        if summary_path.exists():
            existing = json.loads(summary_path.read_text(encoding="utf-8"))
            if existing.get("completed"):
                print(f"[{pos}/{total}] Skipping completed {task_id} ({arm})", flush=True)
                return

        snapshot_dir = BULKY_TREATMENTS_DIR / arm
        prompt = BULKY_SOLVER_PROMPT_TEMPLATE.format(task_prompt=task.prompt)
        started = datetime.now(timezone.utc).isoformat()
        print(f"[{pos}/{total}] Running {task_id} ({arm}) with {model}...", flush=True)

        with ContainerSession(BULKY_IMAGE_TAG) as session:
            _init_container_snapshot(session, snapshot_dir)
            rc, stdout, stderr = run_copilot_in_container(
                session=session,
                prompt=prompt,
                model=model,
                reasoning_effort=reasoning_effort,
                max_continues=max_continues,
                timeout_seconds=timeout_seconds,
                token=token,
            )
            patch = _capture_code_patch(session)

        (arm_dir / f"{task_id}.jsonl").write_text(stdout, encoding="utf-8")
        if stderr.strip():
            (arm_dir / f"{task_id}.stderr.log").write_text(stderr, encoding="utf-8")

        telemetry = parse_copilot_jsonl(stdout)
        doc_reads = _count_doc_tool_events(stdout)
        audit_violations = audit_copilot_telemetry(telemetry, expected_model=model, arm=arm)
        if CANARY_TOKEN.lower() in (stdout + stderr).lower():
            audit_violations.append(f"{arm}: leaked container canary token")
        completed = rc == 0 and telemetry.get("exit_code") == 0 and not audit_violations
        summary = {
            "task_id": task_id,
            "arm": arm,
            "model": model,
            "reasoning_effort": reasoning_effort,
            "started": started,
            "returncode": rc,
            "completed": completed,
            "audit_violations": audit_violations,
            "patch_bytes": len(patch.encode("utf-8")),
            "doc_reads": doc_reads,
            "telemetry": telemetry,
        }
        summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        _update_preds(arm_dir, task_id, model, patch)
        print(
            f"  Done [{pos}/{total}] {task_id} ({arm}): rc={rc}, turns={telemetry['api_calls']}, "
            f"tools={telemetry['tool_calls']}, doc_reads={doc_reads}, "
            f"prompt_tokens={telemetry['prompt_tokens']}, patch_bytes={len(patch.encode('utf-8'))}",
            flush=True,
        )

    max_workers = max(1, int(workers))
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = [pool.submit(_run_one, pos, tid, arm) for pos, (tid, arm) in enumerate(jobs, start=1)]
        for fut in as_completed(futures):
            fut.result()


def evaluate_run(name: str, workers: int = 4) -> None:
    """Grade all 24 generated patches offline against hidden evaluation pytest suites.

    Args:
        name: Run identifier.
        workers: Concurrent offline evaluation containers.
    """
    run_dir = BULKY_OUTPUT_DIR / f"bulky-{name}"
    jobs: List[Tuple[str, str, str]] = []
    for arm in BULKY_ARMS:
        preds = json.loads((run_dir / arm / "preds.json").read_text(encoding="utf-8"))
        for task in BULKY_TASKS:
            patch = (preds.get(task.task_id) or {}).get("model_patch") or ""
            jobs.append((arm, task.task_id, patch))

    results_by_arm: Dict[str, Dict[str, Dict[str, Any]]] = {arm: {} for arm in BULKY_ARMS}

    def _eval_one(arm: str, task_id: str, patch: str) -> Tuple[str, str, Dict[str, Any]]:
        task = BULKY_TASK_MAP[task_id]
        snapshot_dir = BULKY_TREATMENTS_DIR / arm
        with ContainerSession(BULKY_IMAGE_TAG, network="none", mount_copilot=False) as session:
            _copy_dir_into_container(session, snapshot_dir, CONTAINER_WORKDIR)
            clean_patch = _strip_pycache_hunks(patch)
            if clean_patch.strip():
                session.write_file("/tmp/model.patch", clean_patch)
                applied = session.execute("git init -q && git apply --whitespace=nowarn /tmp/model.patch")
                if applied["returncode"] != 0:
                    return arm, task_id, {
                        "resolved": False,
                        "error": f"git apply failed: {applied['output'][:300]}",
                    }
            else:
                return arm, task_id, {"resolved": False, "error": "empty patch"}

            session.write_file(f"{CONTAINER_WORKDIR}/{task.eval_test_filename}", task.eval_test_code)
            test_res = session.execute(f"pytest -q tests/test_baseline.py {shlex.quote(task.eval_test_filename)}")
            resolved = test_res["returncode"] == 0
            return arm, task_id, {
                "resolved": resolved,
                "returncode": test_res["returncode"],
                "output_tail": test_res["output"][-500:],
            }

    with ThreadPoolExecutor(max_workers=max(1, int(workers))) as pool:
        futures = [pool.submit(_eval_one, arm, tid, patch) for arm, tid, patch in jobs]
        for fut in as_completed(futures):
            arm, tid, outcome = fut.result()
            results_by_arm[arm][tid] = outcome
            status = "PASS" if outcome["resolved"] else "FAIL"
            print(f"  Eval {tid} ({arm}): {status}", flush=True)

    for arm in BULKY_ARMS:
        resolved_ids = sorted(tid for tid, r in results_by_arm[arm].items() if r["resolved"])
        report = {
            "resolved_ids": resolved_ids,
            "total": len(BULKY_TASKS),
            "per_task": results_by_arm[arm],
        }
        (run_dir / arm / "report.json").write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
        print(f"Arm {arm}: {len(resolved_ids)}/{len(BULKY_TASKS)} resolved", flush=True)


def export_blind_and_judge(
    name: str,
    solver_model: str = DEFAULT_COPILOT_MODEL,
    judge_model: str = DEFAULT_JUDGE_MODEL,
    reasoning_effort: str = DEFAULT_REASONING_EFFORT,
    workers: int = 4,
) -> Dict[str, Any]:
    """Export anonymized patches with zero arm labels and score them with a cross-family LLM judge.

    Args:
        name: Run identifier.
        solver_model: Model used to produce the patches.
        judge_model: Cross-family judge model (e.g. ``claude-sonnet-5``).
        reasoning_effort: Reasoning effort for the judge.
        workers: Concurrent blinded judge containers.

    Returns:
        Unblinded judge report dictionary.
    """
    run_id = f"bulky-{name}"
    run_dir = BULKY_OUTPUT_DIR / run_id
    review_dir = RESULTS_DIR / f"{run_id}_review"
    patches_dir = review_dir / "patches"
    rules_dir = review_dir / "rules"
    if review_dir.exists():
        shutil.rmtree(review_dir)
    patches_dir.mkdir(parents=True, exist_ok=True)
    rules_dir.mkdir(parents=True, exist_ok=True)

    rng = random.Random(20261217)
    all_codes = rng.sample(range(1000, 10000), k=len(BULKY_TASKS) * len(BULKY_ARMS))
    code_iter = iter(all_codes)
    key_rows: List[Dict[str, str]] = []
    for task in BULKY_TASKS:
        (rules_dir / f"{task.task_id}.md").write_text(CANONICAL_RULES_TEXT, encoding="utf-8")
        for arm in BULKY_ARMS:
            code = next(code_iter)
            preds = json.loads((run_dir / arm / "preds.json").read_text(encoding="utf-8"))
            patch = (preds.get(task.task_id) or {}).get("model_patch") or ""
            (patches_dir / f"{task.task_id}__{code}.patch").write_text(patch, encoding="utf-8")
            key_rows.append({"instance_id": task.task_id, "arm": arm, "code": str(code)})

    key_path = RESULTS_DIR / f"{run_id}_review_key.csv"
    with open(key_path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=("instance_id", "arm", "code"))
        writer.writeheader()
        writer.writerows(key_rows)

    return judge_blind_review(
        name=run_id,
        solver_model=solver_model,
        judge_model=judge_model,
        reasoning_effort=reasoning_effort,
        workers=workers,
    )


def summarize_run(name: str) -> Path:
    """Write CSV and freshman-friendly Markdown summary reports for a bulky-repo run.

    Args:
        name: Run identifier.

    Returns:
        Path to the generated Markdown summary file.
    """
    run_id = f"bulky-{name}"
    run_dir = BULKY_OUTPUT_DIR / run_id
    manifest = json.loads((BULKY_TREATMENTS_DIR / "manifest.json").read_text(encoding="utf-8"))
    judge_path = RESULTS_DIR / f"{run_id}_judge.json"
    judge_lookup: Dict[Tuple[str, str], Dict[str, Any]] = {}
    if judge_path.exists():
        judge_payload = json.loads(judge_path.read_text(encoding="utf-8"))
        judge_rows = judge_payload if isinstance(judge_payload, list) else judge_payload.get("rows", [])
        for row in judge_rows:
            judge_lookup[(row["instance_id"], row["arm"])] = row

    rows: List[Dict[str, Any]] = []
    for arm in BULKY_ARMS:
        report = json.loads((run_dir / arm / "report.json").read_text(encoding="utf-8"))
        resolved_set = set(report["resolved_ids"])
        for task in BULKY_TASKS:
            summary = json.loads((run_dir / arm / f"{task.task_id}.summary.json").read_text(encoding="utf-8"))
            tel = summary["telemetry"]
            jrow = judge_lookup.get((task.task_id, arm), {})
            rows.append(
                {
                    "task_id": task.task_id,
                    "arm": arm,
                    "resolved": task.task_id in resolved_set,
                    "completed": summary["completed"],
                    "prompt_tokens": tel["prompt_tokens"],
                    "output_tokens": tel["output_tokens"],
                    "turns": tel["api_calls"],
                    "tool_calls": tel["tool_calls"],
                    "doc_reads": summary["doc_reads"],
                    "wall_s": round(tel["session_duration_ms"] / 1000.0, 2),
                    "violated": jrow.get("violated", ""),
                    "compliant": jrow.get("compliant", ""),
                    "compliance_rate": jrow.get("compliance_rate", ""),
                }
            )

    csv_path = RESULTS_DIR / f"{run_id}_runs.csv"
    fieldnames = list(rows[0].keys())
    with open(csv_path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    by_arm = {arm: [r for r in rows if r["arm"] == arm] for arm in BULKY_ARMS}
    by_task: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for r in rows:
        by_task.setdefault(r["task_id"], {})[r["arm"]] = r

    lines: List[str] = [
        f"# Bulky Repo Experiment (`{run_id}`): LedgerFlow Results",
        "",
        f"8 tasks x 3 arms (`before`, `cleaned`, `no-docs`).",
        "",
        "## Cleanup Summary (`before` -> `cleaned`)",
        "",
        f"- Non-code lines: `{manifest['before_stats']['total_non_code_lines']}` -> "
        f"`{manifest['cleaned_stats']['total_non_code_lines']}` (**-{manifest['cut_ratio']:.1%}**)",
        f"- Markdown files: `{manifest['before_stats']['markdown_files']}` -> "
        f"`{manifest['cleaned_stats']['markdown_files']}` "
        f"(`{manifest['before_stats']['markdown_lines']}` -> `{manifest['cleaned_stats']['markdown_lines']}` lines)",
        f"- Python comment/docstring lines: `{manifest['before_stats']['python_non_code_lines']}` -> "
        f"`{manifest['cleaned_stats']['python_non_code_lines']}`",
        f"- Executable Python AST invariance: **{'PASSED' if manifest['ast_invariance_passed'] else 'FAILED'}**",
        "",
        "## Headline Comparison Table",
        "",
        "| Arm | Resolved | Mean Prompt Tokens | Mean Output Tokens | Mean Turns | Mean Tool Calls | Mean Doc Reads | Mean Wall (s) | Total Violations | Compliance |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]

    for arm in BULKY_ARMS:
        rs = by_arm[arm]
        resolved_count = sum(1 for r in rs if r["resolved"])
        mean_pt = round(statistics.mean(r["prompt_tokens"] for r in rs))
        mean_ot = round(statistics.mean(r["output_tokens"] for r in rs))
        mean_turns = round(statistics.mean(r["turns"] for r in rs), 1)
        mean_tools = round(statistics.mean(r["tool_calls"] for r in rs), 1)
        mean_docs = round(statistics.mean(r["doc_reads"] for r in rs), 1)
        mean_wall = round(statistics.mean(r["wall_s"] for r in rs), 1)
        total_v = sum(int(r["violated"]) for r in rs if r["violated"] != "")
        total_c = sum(int(r["compliant"]) for r in rs if r["compliant"] != "")
        comp_str = f"{(total_c / (total_c + total_v)):.1%}" if (total_c + total_v) > 0 else "n/a"
        lines.append(
            f"| {arm} | {resolved_count}/{len(rs)} | {mean_pt} | {mean_ot} | {mean_turns} | "
            f"{mean_tools} | {mean_docs} | {mean_wall} | {total_v} | {comp_str} |"
        )

    lines += [
        "",
        "## Paired Pass/Fail Matrix",
        "",
        "| Comparison | Both pass | Both fail | Only first | Only second |",
        "|---|---:|---:|---:|---:|",
    ]
    for first, second in ((ARM_CLEANED, ARM_BEFORE), (ARM_CLEANED, ARM_NO_DOCS), (ARM_BEFORE, ARM_NO_DOCS)):
        bp = sum(1 for t in by_task.values() if t[first]["resolved"] and t[second]["resolved"])
        bf = sum(1 for t in by_task.values() if not t[first]["resolved"] and not t[second]["resolved"])
        o1 = sum(1 for t in by_task.values() if t[first]["resolved"] and not t[second]["resolved"])
        o2 = sum(1 for t in by_task.values() if not t[first]["resolved"] and t[second]["resolved"])
        lines.append(f"| {first} vs {second} | {bp} | {bf} | {o1} | {o2} |")

    lines += [
        "",
        "## Per-Task Breakdown",
        "",
        "| Task | before (pass / turns / docs / wall) | cleaned (pass / turns / docs / wall) | no-docs (pass / turns / docs / wall) |",
        "|---|---|---|---|",
    ]
    for task in BULKY_TASKS:
        t = by_task[task.task_id]
        def _fmt(row: Dict[str, Any]) -> str:
            tag = "PASS" if row["resolved"] else "FAIL"
            return f"{tag} / {row['turns']}t / {row['doc_reads']}d / {row['wall_s']}s"
        lines.append(f"| {task.task_id} | {_fmt(t[ARM_BEFORE])} | {_fmt(t[ARM_CLEANED])} | {_fmt(t[ARM_NO_DOCS])} |")

    summary_path = RESULTS_DIR / f"{run_id}_summary.md"
    summary_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {csv_path} and {summary_path}", flush=True)
    return summary_path


def run_all(
    name: str,
    model: str = DEFAULT_COPILOT_MODEL,
    judge_model: str = DEFAULT_JUDGE_MODEL,
    reasoning_effort: str = DEFAULT_REASONING_EFFORT,
    workers: int = 4,
    force_clean: bool = False,
) -> Path:
    """Execute the full bulky-repo experiment end to end."""
    build_image()
    clean_repo(model=model, reasoning_effort=reasoning_effort, force=force_clean)
    run_tasks(name=name, model=model, reasoning_effort=reasoning_effort, workers=workers)
    evaluate_run(name=name, workers=workers)
    export_blind_and_judge(
        name=name,
        solver_model=model,
        judge_model=judge_model,
        reasoning_effort=reasoning_effort,
        workers=workers,
    )
    return summarize_run(name=name)


def main(argv: Optional[List[str]] = None) -> int:
    """CLI entry point for the LedgerFlow bulky-repo experiment."""
    parser = argparse.ArgumentParser(description="Run the LedgerFlow bulky-repo static text hygiene experiment.")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("build-image")

    p_clean = sub.add_parser("clean")
    p_clean.add_argument("--model", default=DEFAULT_COPILOT_MODEL)
    p_clean.add_argument("--reasoning-effort", default=DEFAULT_REASONING_EFFORT)
    p_clean.add_argument("--force", action="store_true")

    p_run = sub.add_parser("run")
    p_run.add_argument("--name", required=True)
    p_run.add_argument("--model", default=DEFAULT_COPILOT_MODEL)
    p_run.add_argument("--reasoning-effort", default=DEFAULT_REASONING_EFFORT)
    p_run.add_argument("--workers", type=int, default=4)

    p_eval = sub.add_parser("evaluate")
    p_eval.add_argument("--name", required=True)
    p_eval.add_argument("--workers", type=int, default=4)

    p_judge = sub.add_parser("judge")
    p_judge.add_argument("--name", required=True)
    p_judge.add_argument("--model", default=DEFAULT_COPILOT_MODEL)
    p_judge.add_argument("--judge-model", default=DEFAULT_JUDGE_MODEL)
    p_judge.add_argument("--reasoning-effort", default=DEFAULT_REASONING_EFFORT)
    p_judge.add_argument("--workers", type=int, default=4)

    p_sum = sub.add_parser("summarize")
    p_sum.add_argument("--name", required=True)

    p_all = sub.add_parser("run-all")
    p_all.add_argument("--name", required=True)
    p_all.add_argument("--model", default=DEFAULT_COPILOT_MODEL)
    p_all.add_argument("--judge-model", default=DEFAULT_JUDGE_MODEL)
    p_all.add_argument("--reasoning-effort", default=DEFAULT_REASONING_EFFORT)
    p_all.add_argument("--workers", type=int, default=4)
    p_all.add_argument("--force-clean", action="store_true")

    args = parser.parse_args(argv)
    if args.command == "build-image":
        build_image()
    elif args.command == "clean":
        clean_repo(model=args.model, reasoning_effort=args.reasoning_effort, force=args.force)
    elif args.command == "run":
        run_tasks(name=args.name, model=args.model, reasoning_effort=args.reasoning_effort, workers=args.workers)
    elif args.command == "evaluate":
        evaluate_run(name=args.name, workers=args.workers)
    elif args.command == "judge":
        export_blind_and_judge(
            name=args.name,
            solver_model=args.model,
            judge_model=args.judge_model,
            reasoning_effort=args.reasoning_effort,
            workers=args.workers,
        )
    elif args.command == "summarize":
        summarize_run(name=args.name)
    elif args.command == "run-all":
        run_all(
            name=args.name,
            model=args.model,
            judge_model=args.judge_model,
            reasoning_effort=args.reasoning_effort,
            workers=args.workers,
            force_clean=args.force_clean,
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
