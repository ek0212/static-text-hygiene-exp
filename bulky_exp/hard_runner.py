"""Runner and granular pytest evaluator for the unified hard stress-test suite (`t3_hard`).

Runs `t3_hard` across any subset of the 30 frozen `bulky_v2_treatments/` snapshots
(`before`, `cleaned_2x`, `cleaned_5x`, `cleaned_10x`) for any supported Copilot CLI model
and reasoning effort, then evaluates every generated patch offline (`--network=none`)
with per-contract test breakdown and paired statistical tests.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
from pathlib import Path
import re
import statistics
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

from bulky_exp.corpus_runner import _write_json_atomic
from bulky_exp.corpus_specs import CorpusTaskSpec, ProjectSpec
from bulky_exp.hard_tasks import get_hard_tasks
from bulky_exp.runner import (
    BULKY_IMAGE_TAG,
    GIT_IDENTITY,
    _copy_dir_into_container,
    _count_doc_tool_events,
    _strip_pycache_hunks,
    build_image,
)
from bulky_exp.v2_runner import (
    V2_TREATMENTS_DIR,
    model_slug,
)
from experiment.constants import RESULTS_DIR
from experiment.copilot_constants import (
    CONTAINER_CANARY_PATHS,
    CONTAINER_WORKDIR,
    DEFAULT_SOLVER_MAX_CONTINUES,
    DEFAULT_SOLVER_TIMEOUT_SECONDS,
)
from experiment.copilot_docker import (
    CANARY_TEXT,
    ContainerSession,
    parse_copilot_jsonl,
    resolve_copilot_token,
    run_copilot_in_container,
)
from experiment.copilot_gates import audit_copilot_telemetry

HARD_OUTPUT_ROOT = RESULTS_DIR / "bulky_v2_hard"
PYTEST_NODE_RE = re.compile(r"(test_eval_[^\s]+::test_[a-zA-Z0-9_]+)\s+(PASSED|FAILED|ERROR)")


def _run_one_hard_solver(
    spec: ProjectSpec,
    task: CorpusTaskSpec,
    arm: str,
    model: str,
    reasoning_effort: Optional[str],
    token: str,
    out_root: Path,
    timeout: int = DEFAULT_SOLVER_TIMEOUT_SECONDS,
    force: bool = False,
) -> Dict[str, Any]:
    """Run one Copilot CLI solver inside Docker for ``(spec, task, arm)``."""
    run_dir = out_root / arm / task.instance_id
    res_path = run_dir / "result.json"
    if not force and res_path.exists():
        existing = json.loads(res_path.read_text(encoding="utf-8"))
        if existing.get("returncode") == 0 and existing.get("patch"):
            return existing

    snapshot_dir = V2_TREATMENTS_DIR / spec.project_id / arm
    if not snapshot_dir.exists():
        raise FileNotFoundError(f"Missing frozen snapshot {snapshot_dir}")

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

        (run_dir / "copilot_events.jsonl").write_text(stdout, encoding="utf-8")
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
            "reasoning_effort": reasoning_effort or "default",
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


def _evaluate_one_hard_run(
    spec: ProjectSpec,
    task: CorpusTaskSpec,
    arm: str,
    out_root: Path,
) -> Dict[str, Any]:
    """Apply one hard solver patch offline (`--network=none`) and record per-contract test outcomes."""
    res_path = out_root / arm / task.instance_id / "result.json"
    if not res_path.exists():
        return {
            "instance_id": task.instance_id,
            "project_id": spec.project_id,
            "archetype": spec.archetype,
            "bloat_tier": spec.bloat_tier,
            "arm": arm,
            "passed": False,
            "tests_passed": 0,
            "tests_total": 8,
            "failed_tests": ["missing_result"],
            "reason": "missing_result",
        }
    rec = json.loads(res_path.read_text(encoding="utf-8"))
    patch_text = rec.get("patch", "")
    if not patch_text.strip():
        return {
            "instance_id": task.instance_id,
            "project_id": spec.project_id,
            "archetype": spec.archetype,
            "bloat_tier": spec.bloat_tier,
            "arm": arm,
            "passed": False,
            "tests_passed": 0,
            "tests_total": 8,
            "failed_tests": ["empty_patch"],
            "reason": "empty_patch",
        }

    snapshot_dir = V2_TREATMENTS_DIR / spec.project_id / arm
    with ContainerSession(BULKY_IMAGE_TAG, network="none", mount_copilot=False) as session:
        _copy_dir_into_container(session, snapshot_dir, CONTAINER_WORKDIR)
        session.execute(
            f"cd {CONTAINER_WORKDIR} && git init -q && git {GIT_IDENTITY} add -A "
            f"&& git {GIT_IDENTITY} commit -q -m baseline"
        )
        session.write_file("/tmp/solver.patch", patch_text)
        apply_res = session.execute(f"cd {CONTAINER_WORKDIR} && git apply --whitespace=nowarn /tmp/solver.patch")
        if apply_res["returncode"] != 0:
            return {
                "instance_id": task.instance_id,
                "project_id": spec.project_id,
                "archetype": spec.archetype,
                "bloat_tier": spec.bloat_tier,
                "arm": arm,
                "passed": False,
                "tests_passed": 0,
                "tests_total": 8,
                "failed_tests": ["git_apply_failed"],
                "reason": f"git_apply_failed: {apply_res['output'][-300:]}",
            }
        eval_path = f"{CONTAINER_WORKDIR}/tests/{task.eval_test_filename}"
        session.write_file(eval_path, task.eval_test_source)
        test_res = session.execute(
            f"cd {CONTAINER_WORKDIR} && PYTHONPATH={CONTAINER_WORKDIR}/src "
            f"pytest -v --tb=short {eval_path}",
            timeout=120,
        )
        output = test_res["output"]
        per_test: Dict[str, str] = {}
        for m in PYTEST_NODE_RE.finditer(output):
            short_name = m.group(1).split("::")[-1]
            per_test[short_name] = m.group(2)

        tests_total = len(per_test) if per_test else 8
        tests_passed = sum(1 for v in per_test.values() if v == "PASSED")
        failed_tests = sorted(k for k, v in per_test.items() if v != "PASSED")
        passed = test_res["returncode"] == 0 and tests_passed == tests_total and tests_total > 0

        return {
            "instance_id": task.instance_id,
            "project_id": spec.project_id,
            "archetype": spec.archetype,
            "bloat_tier": spec.bloat_tier,
            "arm": arm,
            "passed": passed,
            "tests_passed": tests_passed,
            "tests_total": tests_total,
            "failed_tests": failed_tests,
            "per_test": per_test,
            "prompt_tokens": rec.get("prompt_tokens", 0),
            "output_tokens": rec.get("output_tokens", 0),
            "turns": rec.get("turns", 0),
            "doc_reads": rec.get("doc_reads", 0),
            "wall_seconds": rec.get("wall_seconds", 0.0),
            "output_tail": output[-1200:] if not passed else "",
        }


def run_hard_suite(
    model: str,
    reasoning_effort: Optional[str],
    arms: Sequence[str],
    workers: int = 6,
    project_ids: Optional[Sequence[str]] = None,
    pilot: bool = False,
    force: bool = False,
) -> List[Dict[str, Any]]:
    """Run paired `t3_hard` solver jobs in parallel across Docker containers."""
    build_image()
    token = resolve_copilot_token()
    slug = model_slug(model, reasoning_effort or "default")
    out_root = HARD_OUTPUT_ROOT / slug
    pairs = get_hard_tasks(project_ids=project_ids, pilot=pilot)
    jobs = [(spec, task, arm) for spec, task in pairs for arm in arms]
    total = len(jobs)
    records: List[Dict[str, Any]] = []
    t0 = time.monotonic()

    print(
        f"=== hard run-all: {total} runs (model={model}, effort={reasoning_effort or 'default'}, workers={workers}) ===",
        flush=True,
    )
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {
            pool.submit(
                _run_one_hard_solver,
                spec,
                task,
                arm,
                model,
                reasoning_effort,
                token,
                out_root,
                DEFAULT_SOLVER_TIMEOUT_SECONDS,
                force,
            ): (spec, task, arm)
            for spec, task, arm in jobs
        }
        done = 0
        for fut in as_completed(futures):
            rec = fut.result()
            records.append(rec)
            done += 1
            print(
                f"[{done}/{total}] {rec['arm']:<11} {rec['instance_id']:<26} rc={rec['returncode']} "
                f"tok={rec['prompt_tokens']} turns={rec['turns']} docs={rec['doc_reads']} "
                f"t={rec['wall_seconds']}s [{time.monotonic() - t0:.0f}s elapsed]",
                flush=True,
            )
    return records


def evaluate_hard_suite(
    model: str,
    reasoning_effort: Optional[str],
    arms: Sequence[str],
    workers: int = 8,
    project_ids: Optional[Sequence[str]] = None,
    pilot: bool = False,
) -> Dict[str, Any]:
    """Evaluate all `t3_hard` runs offline and write a structured summary JSON."""
    slug = model_slug(model, reasoning_effort or "default")
    out_root = HARD_OUTPUT_ROOT / slug
    pairs = get_hard_tasks(project_ids=project_ids, pilot=pilot)
    jobs = [(spec, task, arm) for spec, task in pairs for arm in arms]
    evals: List[Dict[str, Any]] = []

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futs = [pool.submit(_evaluate_one_hard_run, spec, task, arm, out_root) for spec, task, arm in jobs]
        for fut in as_completed(futs):
            evals.append(fut.result())

    evals.sort(key=lambda r: (r["arm"], r["instance_id"]))
    by_arm: Dict[str, Dict[str, Any]] = {}
    for arm in arms:
        rows = [r for r in evals if r["arm"] == arm]
        n = len(rows)
        n_pass = sum(1 for r in rows if r["passed"])
        sub_pass = sum(r["tests_passed"] for r in rows)
        sub_total = sum(r["tests_total"] for r in rows)
        fail_counts: Dict[str, int] = {}
        for r in rows:
            for ft in r["failed_tests"]:
                fail_counts[ft] = fail_counts.get(ft, 0) + 1
        by_arm[arm] = {
            "n_repos": n,
            "full_pass": n_pass,
            "full_pass_rate": round(100.0 * n_pass / n, 1) if n else 0.0,
            "contract_pass": sub_pass,
            "contract_total": sub_total,
            "contract_pass_rate": round(100.0 * sub_pass / sub_total, 1) if sub_total else 0.0,
            "mean_prompt_tokens": round(statistics.mean(r.get("prompt_tokens", 0) for r in rows), 1) if n else 0.0,
            "mean_output_tokens": round(statistics.mean(r.get("output_tokens", 0) for r in rows), 1) if n else 0.0,
            "mean_turns": round(statistics.mean(r.get("turns", 0) for r in rows), 2) if n else 0.0,
            "mean_doc_reads": round(statistics.mean(r.get("doc_reads", 0) for r in rows), 2) if n else 0.0,
            "failure_breakdown": dict(sorted(fail_counts.items(), key=lambda kv: (-kv[1], kv[0]))),
        }

    summary = {
        "model": model,
        "reasoning_effort": reasoning_effort or "default",
        "arms": list(arms),
        "by_arm": by_arm,
        "runs": evals,
    }
    summary_path = out_root / ("eval_pilot.json" if pilot else "eval_full.json")
    _write_json_atomic(summary_path, summary)
    print(f"\n=== Hard Suite Summary ({model} / {reasoning_effort or 'default'}) ===", flush=True)
    for arm in arms:
        s = by_arm[arm]
        print(
            f"  {arm:<11}: full={s['full_pass']}/{s['n_repos']} ({s['full_pass_rate']:5.1f}%) | "
            f"contracts={s['contract_pass']}/{s['contract_total']} ({s['contract_pass_rate']:5.1f}%) | "
            f"tok={s['mean_prompt_tokens']:,.0f} | turns={s['mean_turns']:.1f} | docs={s['mean_doc_reads']:.1f} | "
            f"fails={s['failure_breakdown']}",
            flush=True,
        )
    return summary


def main() -> None:
    """CLI entry point for running and evaluating the `t3_hard` stress-test suite."""
    parser = argparse.ArgumentParser(description="Hard unified cross-module stress test runner (`t3_hard`).")
    sub = parser.add_subparsers(dest="cmd", required=True)

    for name in ("run", "eval", "run-and-eval"):
        p = sub.add_parser(name)
        p.add_argument("--model", required=True)
        p.add_argument("--effort", default=None)
        p.add_argument("--arms", default="before,cleaned_2x,cleaned_5x,cleaned_10x")
        p.add_argument("--workers", type=int, default=6)
        p.add_argument("--pilot", action="store_true")
        p.add_argument("--projects", default=None)
        p.add_argument("--force", action="store_true")

    args = parser.parse_args()
    arms = [a.strip() for a in args.arms.split(",") if a.strip()]
    project_ids = [p.strip() for p in args.projects.split(",") if p.strip()] if args.projects else None
    eff = args.effort if args.effort and args.effort.lower() != "none" else None

    if args.cmd in ("run", "run-and-eval"):
        run_hard_suite(
            model=args.model,
            reasoning_effort=eff,
            arms=arms,
            workers=args.workers,
            project_ids=project_ids,
            pilot=args.pilot,
            force=args.force,
        )
    if args.cmd in ("eval", "run-and-eval"):
        evaluate_hard_suite(
            model=args.model,
            reasoning_effort=eff,
            arms=arms,
            workers=max(6, args.workers),
            project_ids=project_ids,
            pilot=args.pilot,
        )


if __name__ == "__main__":
    main()
