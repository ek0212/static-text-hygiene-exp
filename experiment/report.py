"""Summarize a pilot run and export blinded patches for constraint review.

Results are exploratory. The summary reports paired outcomes per task and never
claims statistical significance.
"""

import csv
import json
import random
from pathlib import Path
from typing import Any, Dict, List, Optional

import fire

from experiment.constants import (
    ARM_CLEANED,
    ARM_NONE,
    ARM_ORIGINAL,
    ARMS,
    ATTEMPT_LOG_FILE,
    OUTPUT_DIR,
    RESULTS_DIR,
    SELECTION_SEED,
    TREATMENTS_DIR,
)
from experiment.gates import find_trajectory

PAIRS = ((ARM_CLEANED, ARM_ORIGINAL), (ARM_CLEANED, ARM_NONE), (ARM_ORIGINAL, ARM_NONE))
RUN_FIELDS = ("instance_id", "arm", "resolved", "exit_status", "api_calls", "prompt_tokens",
              "completion_tokens", "attempts", "isolation")


def read_resolved(run_dir: Path, arm: str, instance_id: str) -> Optional[bool]:
    """Read the evaluator verdict for one run.

    Args:
        run_dir: Run folder.
        arm: Arm name.
        instance_id: Task instance id.

    Returns:
        True or False once evaluated, otherwise None.
    """
    for report in (run_dir / arm).rglob("report.json"):
        data = json.loads(report.read_text(encoding="utf-8"))
        if instance_id in data:
            return bool(data[instance_id]["resolved"])
    return None


def run_row(run_dir: Path, arm: str, instance_id: str, attempts: int) -> Dict[str, Any]:
    """Collect outcome and cost fields for one run.

    Args:
        run_dir: Run folder.
        arm: Arm name.
        instance_id: Task instance id.
        attempts: Number of logged attempts.

    Returns:
        One CSV row.
    """
    row: Dict[str, Any] = {"instance_id": instance_id, "arm": arm, "attempts": attempts,
                           "resolved": read_resolved(run_dir, arm, instance_id)}
    traj = find_trajectory(run_dir, arm, instance_id)
    if traj is not None:
        data = json.loads(traj.read_text(encoding="utf-8"))
        usages = [r.get("usage") or {} for r in data.get("responses", [])]
        row.update({
            "exit_status": data["info"].get("exit_status"),
            "api_calls": data["info"]["model_stats"].get("api_calls"),
            "prompt_tokens": sum(u.get("prompt_tokens") or 0 for u in usages),
            "completion_tokens": sum(u.get("completion_tokens") or 0 for u in usages),
            "isolation": (data["info"].get("isolation") or {}).get("audit"),
        })
    return row


def paired_counts(rows: List[Dict[str, Any]], first: str, second: str) -> Dict[str, int]:
    """Count paired outcomes for two arms on the same tasks.

    Args:
        rows: Run rows.
        first: Arm compared.
        second: Arm compared against.

    Returns:
        Counts of both pass, both fail, only first passes, only second passes, and unscored.
    """
    by_task: Dict[str, Dict[str, Optional[bool]]] = {}
    for row in rows:
        by_task.setdefault(row["instance_id"], {})[row["arm"]] = row["resolved"]
    counts = {"both_pass": 0, "both_fail": 0, f"only_{first}": 0, f"only_{second}": 0, "unscored": 0}
    for outcomes in by_task.values():
        a, b = outcomes.get(first), outcomes.get(second)
        if a is None or b is None:
            counts["unscored"] += 1
        elif a and b:
            counts["both_pass"] += 1
        elif not a and not b:
            counts["both_fail"] += 1
        else:
            counts[f"only_{first}" if a else f"only_{second}"] += 1
    return counts


def summarize(name: str) -> None:
    """Write per-run CSV and a paired summary for a run.

    Args:
        name: Run name under ``output/``.
    """
    run_dir = OUTPUT_DIR / name
    schedule = json.loads((run_dir / "schedule.json").read_text(encoding="utf-8"))
    attempts: Dict[str, int] = {}
    log = run_dir / ATTEMPT_LOG_FILE
    for line in log.read_text(encoding="utf-8").splitlines() if log.exists() else []:
        record = json.loads(line)
        key = f"{record['instance_id']}|{record['arm']}"
        attempts[key] = attempts.get(key, 0) + 1
    rows = [run_row(run_dir, arm, task, attempts.get(f"{task}|{arm}", 0)) for task in schedule["tasks"] for arm in ARMS]
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    with open(RESULTS_DIR / f"{name}_runs.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=RUN_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    lines = [f"# Pilot `{name}`: exploratory results", "", f"{len(schedule['tasks'])} tasks x {len(ARMS)} arms.", ""]
    lines += ["| Comparison | Both pass | Both fail | Only first | Only second | Unscored |", "|---|---|---|---|---|---|"]
    for first, second in PAIRS:
        c = paired_counts(rows, first, second)
        lines.append(f"| {first} vs {second} | {c['both_pass']} | {c['both_fail']} | "
                     f"{c[f'only_{first}']} | {c[f'only_{second}']} | {c['unscored']} |")
    lines += ["", "| Arm | Resolved | Mean prompt tokens | Mean steps |", "|---|---|---|---|"]
    for arm in ARMS:
        arm_rows = [r for r in rows if r["arm"] == arm and r.get("api_calls") is not None]
        resolved = sum(1 for r in arm_rows if r["resolved"])
        mean_tokens = round(sum(r["prompt_tokens"] for r in arm_rows) / len(arm_rows)) if arm_rows else "n/a"
        mean_steps = round(sum(r["api_calls"] for r in arm_rows) / len(arm_rows), 1) if arm_rows else "n/a"
        lines.append(f"| {arm} | {resolved}/{len(arm_rows)} | {mean_tokens} | {mean_steps} |")
    lines += ["", "Small pilot: use these counts to find failure modes and size a larger study, not to claim an effect."]
    (RESULTS_DIR / f"{name}_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


def export_blind(name: str, seed: int = SELECTION_SEED) -> None:
    """Export patches under random codes for reviewers who must not know the arm.

    Reviewers get ``patches/`` and ``rules/`` (each task's original context file as the
    reference rule set). Keep ``key.csv`` away from reviewers until scoring is done.

    Args:
        name: Run name under ``output/``.
        seed: Seed for code assignment.
    """
    run_dir = OUTPUT_DIR / name
    tasks = json.loads((run_dir / "schedule.json").read_text(encoding="utf-8"))["tasks"]
    out = RESULTS_DIR / f"{name}_review"
    (out / "patches").mkdir(parents=True, exist_ok=True)
    (out / "rules").mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    pairs = [(task, arm) for task in tasks for arm in ARMS]
    codes = rng.sample(range(1000, 9999), len(pairs))
    key_rows = []
    for (task, arm), code in zip(pairs, codes):
        traj = find_trajectory(run_dir, arm, task)
        patch = json.loads(traj.read_text(encoding="utf-8"))["info"].get("submission", "") if traj else ""
        (out / "patches" / f"{task}__{code}.patch").write_text(patch or "", encoding="utf-8")
        key_rows.append({"code": code, "instance_id": task, "arm": arm})
        rules = TREATMENTS_DIR / ARM_ORIGINAL / f"{task}.md"
        (out / "rules" / f"{task}.md").write_text(rules.read_text(encoding="utf-8"), encoding="utf-8")
    with open(RESULTS_DIR / f"{name}_review_key.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=("code", "instance_id", "arm"))
        writer.writeheader()
        writer.writerows(key_rows)
    print(f"Blinded patches in {out}; key in {RESULTS_DIR / f'{name}_review_key.csv'}")


if __name__ == "__main__":
    fire.Fire({"summarize": summarize, "export_blind": export_blind})
