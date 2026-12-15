"""Recover each pilot task's developer-written context file as the Original treatment.

Uses the upstream human planner, which reads AGENTS.md or CLAUDE.md from the task
repository's git history. Runs before any model call; no model is used here.
"""

import json
from typing import Any, Dict, List

import fire

from agentbench.benchmarks.agentbench import AgentbenchBenchmark
from agentbench.planners.human_planner import HumanPlanner
from experiment.constants import (
    ARM_ORIGINAL,
    DATASET_NAME,
    DATASET_SPLIT,
    DEFAULT_PROFILE,
    OUTPUT_DIR,
    PROFILES,
    TASKS_FILE,
)
from experiment.select_tasks import CANDIDATES_FILE
from experiment.treatments import ensure_not_frozen, load_manifest, record_treatment, save_manifest


def extract_one(benchmark: AgentbenchBenchmark, instance_id: str) -> str:
    """Return the developer-written context file for one task.

    Args:
        benchmark: Loaded CTXbench benchmark.
        instance_id: Task instance id.

    Returns:
        The context file text.
    """
    instance = benchmark.get_single_instance(instance_id)
    env = instance.setup({}, setup_repo=False)
    try:
        planner = HumanPlanner(storage_dir=str(OUTPUT_DIR / "plans"))
        return planner._fetch_plan_or_load(env, instance.repo, instance.instance_id)
    finally:
        env.cleanup()


def main(profile: str = DEFAULT_PROFILE) -> None:
    """Extract originals for the first candidates until the profile's task count is reached.

    Args:
        profile: Key in ``PROFILES``; sets how many tasks the pilot uses.
    """
    manifest = load_manifest()
    ensure_not_frozen(manifest)
    target = PROFILES[profile]["tasks"]
    candidates: List[Dict[str, Any]] = json.loads(CANDIDATES_FILE.read_text(encoding="utf-8"))["candidates"]
    benchmark = AgentbenchBenchmark(dataset_name=DATASET_NAME, split=DATASET_SPLIT)
    tasks: List[Dict[str, Any]] = []
    skipped: List[Dict[str, str]] = []
    for candidate in candidates:
        if len(tasks) == target:
            break
        instance_id = candidate["instance_id"]
        try:
            text = extract_one(benchmark, instance_id)
        except Exception as error:  # Any extraction failure only skips this candidate
            skipped.append({"instance_id": instance_id, "reason": f"{type(error).__name__}: {error}"})
            continue
        if not text.strip():
            skipped.append({"instance_id": instance_id, "reason": "empty context file"})
            continue
        digest = record_treatment(manifest, ARM_ORIGINAL, instance_id, text)
        tasks.append({**candidate, "original_sha256": digest})
        print(f"[{len(tasks)}/{target}] {instance_id}")
    save_manifest(manifest)
    TASKS_FILE.write_text(json.dumps({"profile": profile, "tasks": tasks, "skipped": skipped}, indent=2), encoding="utf-8")
    print(f"Wrote {len(tasks)} tasks to {TASKS_FILE}; skipped {len(skipped)}")


if __name__ == "__main__":
    fire.Fire(main)
