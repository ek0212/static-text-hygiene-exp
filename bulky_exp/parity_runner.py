"""Unified fault-tolerant 3-model parity runner and aggregator (`t1 + t2 + t3_hard`).

Runs the complete symmetric benchmark across all 30 repositories, all 4 frozen
documentation arms (`before`, `cleaned_2x`, `cleaned_5x`, `cleaned_10x`), and
all 3 task slots (`t1`, `t2`, `t3_hard` = 90 tasks x 4 arms = 360 runs/model,
1,080 runs total) at uniform `medium` reasoning effort across three model
families (`gpt-5.3-codex`, `claude-opus-5.5`, `gemini-4-neon`).
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import math
from pathlib import Path
import random
import statistics
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

from bulky_exp.corpus_runner import _write_json_atomic
from bulky_exp.corpus_specs import CORPUS_30_SPECS, CorpusTaskSpec, ProjectSpec
from bulky_exp.hard_runner import (
    HARD_OUTPUT_ROOT,
    _run_one_hard_solver,
    evaluate_hard_suite,
)
from bulky_exp.hard_tasks import get_hard_tasks
from bulky_exp.runner import build_image
from bulky_exp.v2_runner import (
    V2_OUTPUT_ROOT,
    _run_one_v2_solver,
    evaluate_all_v2,
    get_v2_tasks,
    model_slug,
    run_namespace,
)
from experiment.constants import RESULTS_DIR
from experiment.copilot_constants import DEFAULT_SOLVER_TIMEOUT_SECONDS
from experiment.copilot_docker import resolve_copilot_token

PARITY_MODELS: Tuple[str, ...] = (
    "gpt-5.3-codex",
    "claude-opus-5.5",
    "gemini-4-neon",
)
PARITY_EFFORT: str = "medium"
PARITY_ARMS: Tuple[str, ...] = ("before", "cleaned_2x", "cleaned_5x", "cleaned_10x")
MAX_JOB_ATTEMPTS: int = 3
RETRY_BACKOFF_SECONDS: Tuple[int, ...] = (15, 45)
PARITY_SUMMARY_PATH: Path = RESULTS_DIR / "parity_3model_medium_summary.json"
PARITY_ERROR_DIR: Path = RESULTS_DIR / "parity_errors"


def _mcnemar_exact(before_only: int, cleaned_only: int) -> float:
    """Compute a two-sided exact McNemar p-value for discordant paired outcomes.

    Args:
        before_only: Count where baseline passed and treatment failed.
        cleaned_only: Count where treatment passed and baseline failed.

    Returns:
        Two-sided exact binomial p-value bounded by 1.0.
    """
    n = before_only + cleaned_only
    if n == 0:
        return 1.0
    k = min(before_only, cleaned_only)
    return min(1.0, 2.0 * sum(math.comb(n, i) for i in range(k + 1)) / (2**n))


def _paired_sign_flip_p(
    differences: Sequence[float],
    seed: int = 42,
    draws: int = 10000,
) -> float:
    """Compute a two-sided paired sign-flip permutation p-value.

    Args:
        differences: Paired per-task differences (treatment minus baseline).
        seed: Random seed for reproducible draws.
        draws: Number of Monte Carlo sign-flip permutations.

    Returns:
        Estimated two-sided p-value.
    """
    if not differences:
        return 1.0
    rng = random.Random(seed)
    observed = abs(statistics.mean(differences))
    exceed = sum(
        abs(statistics.mean(val if rng.random() < 0.5 else -val for val in differences))
        >= observed - 1e-12
        for _ in range(draws)
    )
    return (exceed + 1) / (draws + 1)


def _bootstrap_ci_mean(
    differences: Sequence[float],
    seed: int = 42,
    draws: int = 5000,
) -> Tuple[float, float]:
    """Compute a percentile 95% bootstrap confidence interval for a mean difference.

    Args:
        differences: Paired per-task differences.
        seed: Random seed for reproducible resampling.
        draws: Number of bootstrap resamples.

    Returns:
        Tuple of ``(lower_95, upper_95)``.
    """
    if not differences:
        return 0.0, 0.0
    rng = random.Random(seed)
    n = len(differences)
    means = sorted(
        statistics.mean(differences[rng.randrange(n)] for _ in range(n))
        for _ in range(draws)
    )
    return round(means[int(0.025 * draws)], 4), round(means[min(draws - 1, int(0.975 * draws))], 4)


def _is_run_complete(res_path: Path) -> bool:
    """Return True if a solver ``result.json`` exists with exit code 0 and a patch.

    Args:
        res_path: Path to the run's ``result.json``.

    Returns:
        Whether the run is already completed and usable.
    """
    if not res_path.exists():
        return False
    try:
        data = json.loads(res_path.read_text(encoding="utf-8"))
        return data.get("returncode") == 0 and bool((data.get("patch") or "").strip())
    except Exception:
        return False


def _run_job_with_retries(
    suite: str,
    spec: ProjectSpec,
    task: CorpusTaskSpec,
    arm: str,
    model: str,
    effort: str,
    token: str,
    out_root: Path,
    timeout: int = DEFAULT_SOLVER_TIMEOUT_SECONDS,
) -> Tuple[str, Optional[Dict[str, Any]], Optional[str]]:
    """Run one solver job with bounded retries and non-fatal error reporting.

    Args:
        suite: Either ``"v2"`` (for ``t1``/``t2``) or ``"hard"`` (for ``t3_hard``).
        spec: Repository project specification.
        task: Task specification to solve.
        arm: Documentation treatment arm name.
        model: Copilot CLI model identifier.
        effort: Copilot CLI reasoning effort.
        token: GitHub Copilot auth token.
        out_root: Output directory for this suite and model slug.
        timeout: Per-attempt timeout in seconds.

    Returns:
        Tuple of ``(status, record_or_none, error_or_none)`` where status is
        ``"skipped"``, ``"ok"``, or ``"failed"``.
    """
    res_path = out_root / arm / task.instance_id / "result.json"
    if _is_run_complete(res_path):
        return "skipped", json.loads(res_path.read_text(encoding="utf-8")), None

    last_err = ""
    for attempt in range(1, MAX_JOB_ATTEMPTS + 1):
        try:
            if suite == "v2":
                rec = _run_one_v2_solver(
                    spec=spec,
                    task=task,
                    arm=arm,
                    model=model,
                    reasoning_effort=effort,
                    token=token,
                    out_root=out_root,
                    timeout=timeout,
                    force=True,
                )
            else:
                rec = _run_one_hard_solver(
                    spec=spec,
                    task=task,
                    arm=arm,
                    model=model,
                    reasoning_effort=effort,
                    token=token,
                    out_root=out_root,
                    timeout=timeout,
                    force=True,
                )
            return "ok", rec, None
        except Exception as exc:
            last_err = f"attempt {attempt}/{MAX_JOB_ATTEMPTS}: {exc}"
            if attempt < MAX_JOB_ATTEMPTS:
                delay = RETRY_BACKOFF_SECONDS[min(attempt - 1, len(RETRY_BACKOFF_SECONDS) - 1)]
                print(
                    f"  [retry {attempt}/{MAX_JOB_ATTEMPTS}] {model} {suite} {arm} "
                    f"{task.instance_id} failed ({str(exc)[:180]}), sleeping {delay}s",
                    flush=True,
                )
                time.sleep(delay)

    return "failed", None, last_err


def run_model_parity(
    model: str,
    effort: str = PARITY_EFFORT,
    workers: int = 4,
    arms: Sequence[str] = PARITY_ARMS,
    suites: Sequence[str] = ("hard", "v2"),
    skip_build: bool = False,
    skip_eval: bool = False,
) -> Dict[str, Any]:
    """Run all missing parity jobs and offline evaluations for one model.

    Args:
        model: Copilot CLI model identifier.
        effort: Reasoning effort level (default ``"medium"``).
        workers: Maximum parallel Docker containers for this model.
        arms: Ordered documentation treatment arms to run.
        suites: Subset of ``("hard", "v2")`` to execute in order.
        skip_build: Skip ``docker build`` when the image is already built.
        skip_eval: Skip offline pytest evaluation after solver runs.

    Returns:
        Summary dictionary of completed, skipped, and failed job counts.
    """
    if not skip_build:
        build_image()
    token = resolve_copilot_token()
    slug = model_slug(model, effort)
    v2_root = V2_OUTPUT_ROOT / slug
    hard_root = HARD_OUTPUT_ROOT / slug

    jobs: List[Tuple[str, ProjectSpec, CorpusTaskSpec, str, Path]] = []
    if "hard" in suites:
        for spec, task in get_hard_tasks():
            for arm in arms:
                jobs.append(("hard", spec, task, arm, hard_root))
    if "v2" in suites:
        for spec, task in get_v2_tasks():
            for arm in arms:
                jobs.append(("v2", spec, task, arm, v2_root))

    pending = [j for j in jobs if not _is_run_complete(j[4] / j[3] / j[2].instance_id / "result.json")]
    skipped_initial = len(jobs) - len(pending)
    t0 = time.monotonic()
    ok_count = 0
    failures: List[Dict[str, str]] = []

    print(
        f"=== parity run-model: {model} ({effort}) | total={len(jobs)} "
        f"cached={skipped_initial} pending={len(pending)} workers={workers} ===",
        flush=True,
    )

    if pending:
        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            futs = {
                pool.submit(
                    _run_job_with_retries,
                    suite,
                    spec,
                    task,
                    arm,
                    model,
                    effort,
                    token,
                    out_root,
                ): (suite, spec.project_id, task.instance_id, arm)
                for suite, spec, task, arm, out_root in pending
            }
            done = 0
            for fut in as_completed(futs):
                suite, pid, iid, arm = futs[fut]
                status, rec, err = fut.result()
                done += 1
                if status in ("ok", "skipped") and rec is not None:
                    ok_count += 1
                    print(
                        f"[{done}/{len(pending)}] {model} {suite:<4} {arm:<11} {iid:<26} "
                        f"tok={rec.get('prompt_tokens', 0):>6} turns={rec.get('turns', 0):>2} "
                        f"docs={rec.get('doc_reads', 0):>2} t={rec.get('wall_seconds', 0):>5.1f}s "
                        f"[{time.monotonic() - t0:.0f}s]",
                        flush=True,
                    )
                else:
                    failures.append(
                        {
                            "model": model,
                            "effort": effort,
                            "suite": suite,
                            "project_id": pid,
                            "instance_id": iid,
                            "arm": arm,
                            "error": err or "unknown",
                        }
                    )
                    print(
                        f"[{done}/{len(pending)}] FAILED {model} {suite:<4} {arm:<11} {iid:<26} "
                        f"{(err or '')[:160]}",
                        flush=True,
                    )

    if failures:
        PARITY_ERROR_DIR.mkdir(parents=True, exist_ok=True)
        _write_json_atomic(PARITY_ERROR_DIR / f"{slug}_errors.json", failures)
        print(f"WARNING: {len(failures)} failures logged to {PARITY_ERROR_DIR / f'{slug}_errors.json'}", flush=True)

    if not skip_eval:
        if "hard" in suites:
            evaluate_hard_suite(
                model=model,
                reasoning_effort=effort,
                arms=arms,
                workers=max(6, workers),
            )
        if "v2" in suites:
            evaluate_all_v2(
                model=model,
                reasoning_effort=effort,
                arms=arms,
                workers=max(6, workers),
            )

    return {
        "model": model,
        "effort": effort,
        "total_jobs": len(jobs),
        "cached": skipped_initial,
        "ran_ok": ok_count,
        "failed": len(failures),
        "elapsed_seconds": round(time.monotonic() - t0, 1),
    }


def print_status(effort: str = PARITY_EFFORT) -> None:
    """Print live completion counts for all three parity models across all suites.

    Args:
        effort: Reasoning effort level to inspect.
    """
    print(f"=== Unified 3-Model Parity Status (effort={effort}) ===")
    grand_done = 0
    grand_total = 0
    for model in PARITY_MODELS:
        slug = model_slug(model, effort)
        v2_root = V2_OUTPUT_ROOT / slug
        hard_root = HARD_OUTPUT_ROOT / slug
        v2_counts = {
            arm: sum(1 for _, t in get_v2_tasks() if _is_run_complete(v2_root / arm / t.instance_id / "result.json"))
            for arm in PARITY_ARMS
        }
        hard_counts = {
            arm: sum(1 for _, t in get_hard_tasks() if _is_run_complete(hard_root / arm / t.instance_id / "result.json"))
            for arm in PARITY_ARMS
        }
        v2_sum = sum(v2_counts.values())
        hard_sum = sum(hard_counts.values())
        grand_done += v2_sum + hard_sum
        grand_total += 360
        print(
            f"  {model:<18} | t1+t2: {v2_sum:>3}/240 {v2_counts} | "
            f"t3_hard: {hard_sum:>3}/120 {hard_counts} | total: {v2_sum + hard_sum:>3}/360"
        )
    print(f"  TOTAL: {grand_done}/{grand_total} ({100.0 * grand_done / grand_total:.1f}%)")


def build_parity_summary(effort: str = PARITY_EFFORT) -> Dict[str, Any]:
    """Aggregate all 1,080 parity evaluations into one authoritative JSON file.

    Args:
        effort: Reasoning effort level shared by all three models.

    Returns:
        Structured summary dictionary written to ``PARITY_SUMMARY_PATH``.
    """
    v2_tasks = get_v2_tasks()
    hard_tasks = get_hard_tasks()
    all_models_out: Dict[str, Any] = {}
    pooled_runs: List[Dict[str, Any]] = []

    for model in PARITY_MODELS:
        slug = model_slug(model, effort)
        ns = run_namespace(model, effort, pilot=False)
        v2_eval_path = RESULTS_DIR / f"{ns}_eval.json"
        hard_eval_path = HARD_OUTPUT_ROOT / slug / "eval_full.json"

        v2_rows = json.loads(v2_eval_path.read_text(encoding="utf-8")) if v2_eval_path.exists() else []
        hard_data = json.loads(hard_eval_path.read_text(encoding="utf-8")) if hard_eval_path.exists() else {"runs": []}
        hard_rows = hard_data.get("runs", [])

        v2_map = {(r["arm"], r["instance_id"]): r for r in v2_rows}
        hard_map = {(r["arm"], r["instance_id"]): r for r in hard_rows}

        model_runs: List[Dict[str, Any]] = []
        v2_root = V2_OUTPUT_ROOT / slug
        hard_root = HARD_OUTPUT_ROOT / slug

        for spec, task in v2_tasks:
            for arm in PARITY_ARMS:
                ev = v2_map.get((arm, task.instance_id), {})
                res_p = v2_root / arm / task.instance_id / "result.json"
                rec = json.loads(res_p.read_text(encoding="utf-8")) if res_p.exists() else {}
                row = {
                    "model": model,
                    "effort": effort,
                    "suite": "standard",
                    "task_slot": task.task_slot,
                    "project_id": spec.project_id,
                    "archetype": spec.archetype,
                    "bloat_tier": spec.bloat_tier,
                    "instance_id": task.instance_id,
                    "arm": arm,
                    "passed": bool(ev.get("passed", False)),
                    "prompt_tokens": int(rec.get("prompt_tokens", 0)),
                    "output_tokens": int(rec.get("output_tokens", 0)),
                    "turns": int(rec.get("turns", 0)),
                    "doc_reads": int(rec.get("doc_reads", 0)),
                    "wall_seconds": float(rec.get("wall_seconds", 0.0)),
                }
                model_runs.append(row)
                pooled_runs.append(row)

        for spec, task in hard_tasks:
            for arm in PARITY_ARMS:
                ev = hard_map.get((arm, task.instance_id), {})
                res_p = hard_root / arm / task.instance_id / "result.json"
                rec = json.loads(res_p.read_text(encoding="utf-8")) if res_p.exists() else {}
                row = {
                    "model": model,
                    "effort": effort,
                    "suite": "hard",
                    "task_slot": task.task_slot,
                    "project_id": spec.project_id,
                    "archetype": spec.archetype,
                    "bloat_tier": spec.bloat_tier,
                    "instance_id": task.instance_id,
                    "arm": arm,
                    "passed": bool(ev.get("passed", False)),
                    "tests_passed": int(ev.get("tests_passed", 0)),
                    "tests_total": int(ev.get("tests_total", 8)),
                    "failed_tests": list(ev.get("failed_tests", [])),
                    "prompt_tokens": int(rec.get("prompt_tokens", 0)),
                    "output_tokens": int(rec.get("output_tokens", 0)),
                    "turns": int(rec.get("turns", 0)),
                    "doc_reads": int(rec.get("doc_reads", 0)),
                    "wall_seconds": float(rec.get("wall_seconds", 0.0)),
                }
                model_runs.append(row)
                pooled_runs.append(row)

        all_models_out[model] = _summarize_slice_set(model_runs)

    summary = {
        "schema_version": "parity_3model_v1",
        "models": list(PARITY_MODELS),
        "reasoning_effort": effort,
        "arms": list(PARITY_ARMS),
        "n_repos": len(CORPUS_30_SPECS),
        "tasks_per_repo": 3,
        "total_runs": len(pooled_runs),
        "pooled": _summarize_slice_set(pooled_runs),
        "by_model": all_models_out,
        "runs": pooled_runs,
    }
    _write_json_atomic(PARITY_SUMMARY_PATH, summary)
    print(f"Wrote unified 3-model parity summary to {PARITY_SUMMARY_PATH} ({len(pooled_runs)} runs)", flush=True)
    return summary


def _summarize_slice_set(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Compute per-arm and paired-delta metrics for all, standard, and hard slices.

    Args:
        rows: Flat list of normalized run records.

    Returns:
        Dictionary keyed by ``"all"``, ``"standard"``, and ``"hard"``.
    """
    out: Dict[str, Any] = {}
    for label, subset in (
        ("all", list(rows)),
        ("standard", [r for r in rows if r["suite"] == "standard"]),
        ("hard", [r for r in rows if r["suite"] == "hard"]),
    ):
        by_arm: Dict[str, Any] = {}
        for arm in PARITY_ARMS:
            arows = [r for r in subset if r["arm"] == arm]
            n = len(arows)
            n_pass = sum(1 for r in arows if r["passed"])
            arm_rec: Dict[str, Any] = {
                "n": n,
                "passed": n_pass,
                "pass_rate_pct": round(100.0 * n_pass / n, 2) if n else 0.0,
                "mean_prompt_tokens": round(statistics.mean(r["prompt_tokens"] for r in arows), 1) if n else 0.0,
                "median_prompt_tokens": round(statistics.median(r["prompt_tokens"] for r in arows), 1) if n else 0.0,
                "mean_output_tokens": round(statistics.mean(r["output_tokens"] for r in arows), 1) if n else 0.0,
                "mean_turns": round(statistics.mean(r["turns"] for r in arows), 2) if n else 0.0,
                "mean_doc_reads": round(statistics.mean(r["doc_reads"] for r in arows), 2) if n else 0.0,
                "mean_wall_seconds": round(statistics.mean(r["wall_seconds"] for r in arows), 2) if n else 0.0,
            }
            if label == "hard" and n:
                cp = sum(r.get("tests_passed", 0) for r in arows)
                ct = sum(r.get("tests_total", 8) for r in arows)
                fail_counts: Dict[str, int] = {}
                for r in arows:
                    for ft in r.get("failed_tests", []):
                        fail_counts[ft] = fail_counts.get(ft, 0) + 1
                arm_rec["contract_pass"] = cp
                arm_rec["contract_total"] = ct
                arm_rec["contract_pass_rate_pct"] = round(100.0 * cp / ct, 2) if ct else 0.0
                arm_rec["failure_breakdown"] = dict(sorted(fail_counts.items(), key=lambda kv: (-kv[1], kv[0])))
            by_arm[arm] = arm_rec

        paired: Dict[str, Any] = {}
        base_map = {(r["model"], r["instance_id"]): r for r in subset if r["arm"] == "before"}
        for arm in PARITY_ARMS[1:]:
            arm_map = {(r["model"], r["instance_id"]): r for r in subset if r["arm"] == arm}
            keys = sorted(set(base_map) & set(arm_map))
            tok_diffs = [float(arm_map[k]["prompt_tokens"] - base_map[k]["prompt_tokens"]) for k in keys]
            turn_diffs = [float(arm_map[k]["turns"] - base_map[k]["turns"]) for k in keys]
            doc_diffs = [float(arm_map[k]["doc_reads"] - base_map[k]["doc_reads"]) for k in keys]
            wall_diffs = [float(arm_map[k]["wall_seconds"] - base_map[k]["wall_seconds"]) for k in keys]
            b_only = sum(1 for k in keys if base_map[k]["passed"] and not arm_map[k]["passed"])
            c_only = sum(1 for k in keys if arm_map[k]["passed"] and not base_map[k]["passed"])
            b_mean_tok = statistics.mean(base_map[k]["prompt_tokens"] for k in keys) if keys else 0.0
            paired[arm] = {
                "n_pairs": len(keys),
                "before_only_pass": b_only,
                "cleaned_only_pass": c_only,
                "mcnemar_p": round(_mcnemar_exact(b_only, c_only), 6),
                "mean_token_delta": round(statistics.mean(tok_diffs), 1) if tok_diffs else 0.0,
                "token_delta_pct": round(100.0 * statistics.mean(tok_diffs) / b_mean_tok, 2) if b_mean_tok else 0.0,
                "token_delta_ci95": _bootstrap_ci_mean(tok_diffs),
                "token_delta_p": round(_paired_sign_flip_p(tok_diffs), 6),
                "mean_turn_delta": round(statistics.mean(turn_diffs), 2) if turn_diffs else 0.0,
                "turn_delta_p": round(_paired_sign_flip_p(turn_diffs), 6),
                "mean_doc_read_delta": round(statistics.mean(doc_diffs), 2) if doc_diffs else 0.0,
                "mean_wall_delta": round(statistics.mean(wall_diffs), 2) if wall_diffs else 0.0,
            }

        out[label] = {"by_arm": by_arm, "paired_vs_before": paired}
    return out


def main() -> None:
    """CLI entry point for the unified 3-model parity runner."""
    parser = argparse.ArgumentParser(description="Unified 3-model parity runner (`t1 + t2 + t3_hard`).")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_run = sub.add_parser("run-model")
    p_run.add_argument("--model", required=True, choices=PARITY_MODELS)
    p_run.add_argument("--effort", default=PARITY_EFFORT)
    p_run.add_argument("--workers", type=int, default=4)
    p_run.add_argument("--suites", default="hard,v2")
    p_run.add_argument("--skip-build", action="store_true")
    p_run.add_argument("--skip-eval", action="store_true")

    p_stat = sub.add_parser("status")
    p_stat.add_argument("--effort", default=PARITY_EFFORT)

    p_sum = sub.add_parser("summarize")
    p_sum.add_argument("--effort", default=PARITY_EFFORT)

    args = parser.parse_args()
    if args.cmd == "run-model":
        suites = tuple(s.strip() for s in args.suites.split(",") if s.strip())
        res = run_model_parity(
            model=args.model,
            effort=args.effort,
            workers=args.workers,
            suites=suites,
            skip_build=args.skip_build,
            skip_eval=args.skip_eval,
        )
        print("DONE:", json.dumps(res), flush=True)
    elif args.cmd == "status":
        print_status(effort=args.effort)
    elif args.cmd == "summarize":
        build_parity_summary(effort=args.effort)


if __name__ == "__main__":
    main()
