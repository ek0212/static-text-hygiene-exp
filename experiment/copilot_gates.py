"""Post-run isolation and parity gates for the containerized Copilot CLI pilot."""

import json
import sys
from pathlib import Path
from typing import Any, Dict, List

from experiment.constants import ARM_NONE, ARM_ORIGINAL, ARMS, OUTPUT_DIR, SCHEDULE_FILE, TREATMENTS_DIR
from experiment.gates import find_sentinel_hits, load_sentinels


def audit_copilot_telemetry(telemetry: Dict[str, Any], expected_model: str, arm: str) -> List[str]:
    """Verify one Copilot CLI run's parsed JSONL telemetry against isolation invariants.

    Args:
        telemetry: Parsed dictionary from ``parse_copilot_jsonl``.
        expected_model: Model identifier required for the experiment.
        arm: Arm name (used in error messages).

    Returns:
        List of violation messages; empty when the run passes.
    """
    problems: List[str] = []
    actual_model = telemetry.get("selected_model")
    if actual_model != expected_model:
        problems.append(f"{arm}: selected_model={actual_model!r} does not match expected {expected_model!r}")

    for skill in telemetry.get("skills_loaded") or []:
        if skill.get("source") != "builtin":
            problems.append(f"{arm}: non-builtin skill loaded: {skill.get('name')} ({skill.get('source')})")

    for server in telemetry.get("mcp_servers") or []:
        if server.get("status") != "disabled":
            problems.append(f"{arm}: MCP server not disabled: {server.get('name')} ({server.get('status')})")

    return problems


def audit_cross_arm_instructions(task_telemetries: Dict[str, Dict[str, Any]]) -> List[str]:
    """Verify that Copilot CLI actually loaded differing custom instructions across arms.

    Args:
        task_telemetries: Mapping from arm name to parsed telemetry for one task.

    Returns:
        List of violation messages; empty when cross-arm instruction hashes differ as expected.
    """
    problems: List[str] = []
    orig_hashes = set((task_telemetries.get(ARM_ORIGINAL) or {}).get("custom_instructions_hashes") or [])
    none_hashes = set((task_telemetries.get(ARM_NONE) or {}).get("custom_instructions_hashes") or [])
    if orig_hashes and none_hashes and orig_hashes == none_hashes:
        problems.append("original and none arms reported identical customInstructions hashes")
    return problems


def check_run(name: str, expected_model: str) -> List[str]:
    """Run all post-run leak and telemetry isolation gates for a Copilot CLI pilot run.

    Args:
        name: Run folder name under ``output/``.
        expected_model: Model identifier required across all arms.

    Returns:
        List of all violations found; empty when all gates pass.
    """
    run_dir = OUTPUT_DIR / name
    problems: List[str] = [
        f"leak: {hit}" for hit in find_sentinel_hits([run_dir, TREATMENTS_DIR], load_sentinels())
    ]

    schedule_path = run_dir / SCHEDULE_FILE
    if not schedule_path.exists():
        return problems + [f"missing schedule file: {schedule_path}"]

    tasks: List[str] = json.loads(schedule_path.read_text(encoding="utf-8")).get("tasks", [])
    for instance_id in tasks:
        task_telemetries: Dict[str, Dict[str, Any]] = {}
        for arm in ARMS:
            summary_path = run_dir / arm / f"{instance_id}.summary.json"
            if not summary_path.exists():
                problems.append(f"{instance_id}/{arm}: missing summary telemetry")
                continue
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            isolation = summary.get("isolation") or {}
            if isolation.get("audit") != "passed":
                problems.append(f"{instance_id}/{arm}: pre-run isolation audit did not pass")
            telemetry = summary.get("telemetry") or {}
            task_telemetries[arm] = telemetry
            problems += [f"{instance_id}/{p}" for p in audit_copilot_telemetry(telemetry, expected_model, arm)]
        problems += [f"{instance_id}: {p}" for p in audit_cross_arm_instructions(task_telemetries)]

    return problems


def verify_or_exit(name: str, expected_model: str) -> None:
    """Run all post-run gates and exit non-zero on any failure.

    Args:
        name: Run folder name under ``output/``.
        expected_model: Model identifier required across all arms.
    """
    problems = check_run(name, expected_model)
    if problems:
        sys.exit("Copilot gates failed, results are invalid:\n  " + "\n  ".join(problems))
    print("Copilot gates passed: zero leaks, zero non-builtin skills, MCPs disabled, instruction parity verified.")
