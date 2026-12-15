"""Run the pilot: every task in every arm, isolated, throttled and resumable.

Arm order is shuffled within each task with a fixed seed. Jobs run in that order on a
small worker pool; each worker gets its own LiteLLM port and a share of the RPM budget.
Rerunning skips finished jobs. A daily-quota error stops the run so you can resume later.
"""

import json
import os
import random
import re
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from queue import Queue
from typing import Dict, List, Optional

import fire

from experiment.budget import RunBudget, plan_budget
from experiment.constants import (
    ARM_PLAN_TYPES,
    ARMS,
    ATTEMPT_LOG_FILE,
    BASE_AGENT_PORT,
    BENCHMARK,
    DATASET_NAME,
    DEFAULT_MODEL,
    DEFAULT_PROFILE,
    DEFAULT_RPM,
    EVALUATE_SCRIPT,
    EVALUATION_WORKERS,
    GENERATE_SCRIPT,
    GENERATOR,
    ISOLATION_ENV,
    OUTPUT_DIR,
    PORT_STRIDE,
    RATE_LIMIT_MARKERS,
    SCHEDULE_FILE,
    SELECTION_SEED,
    TREATMENTS_DIR,
)
from experiment.treatments import load_manifest, load_tasks

_LOG_LOCK = threading.Lock()


def build_schedule(instance_ids: List[str], seed: int) -> List[Dict[str, str]]:
    """Order jobs task by task, with arm order shuffled within each task.

    Args:
        instance_ids: Pilot task ids.
        seed: Random seed recorded in the schedule.

    Returns:
        Jobs as ``{"instance_id", "arm"}`` in run order.
    """
    rng = random.Random(seed)
    jobs: List[Dict[str, str]] = []
    for instance_id in instance_ids:
        arms = list(ARMS)
        rng.shuffle(arms)
        jobs += [{"instance_id": instance_id, "arm": arm} for arm in arms]
    return jobs


def load_or_create_schedule(run_dir: Path, instance_ids: List[str], seed: int) -> List[Dict[str, str]]:
    """Reuse a saved schedule so resumed runs keep the original order.

    Args:
        run_dir: Run folder.
        instance_ids: Pilot task ids.
        seed: Random seed for a new schedule.

    Returns:
        The job list.
    """
    path = run_dir / SCHEDULE_FILE
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))["jobs"]
    jobs = build_schedule(instance_ids, seed)
    run_dir.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"seed": seed, "tasks": instance_ids, "jobs": jobs}, indent=2), encoding="utf-8")
    return jobs


def is_done(run_dir: Path, arm: str, instance_id: str) -> bool:
    """Return whether a job already has a prediction.

    Args:
        run_dir: Run folder.
        arm: Arm name.
        instance_id: Task instance id.

    Returns:
        True if any ``preds.json`` for the arm contains the task.
    """
    return any(instance_id in json.loads(p.read_text(encoding="utf-8")) for p in (run_dir / arm).rglob("preds.json"))


def harness_args(arm: str, model: str, run_dir: Path) -> List[str]:
    """Arguments shared by generate.py and evaluate.py for one arm.

    Args:
        arm: Arm name.
        model: Key in ``ALL_MODEL_CONFIGS``.
        run_dir: Run folder.

    Returns:
        Command-line arguments.
    """
    return [
        "--plan_type", ARM_PLAN_TYPES[arm],
        "--exec_model", model,
        "--generator", GENERATOR,
        "--benchmark", BENCHMARK,
        "--dataset_name", DATASET_NAME,
        "--output_dir", str(run_dir / arm),
    ]


def run_environment(budget: RunBudget) -> Dict[str, str]:
    """Build the environment for harness subprocesses.

    Args:
        budget: Run budget with step limit and call spacing.

    Returns:
        Environment variables.
    """
    return {
        **os.environ,
        **ISOLATION_ENV,
        "STH_STEP_LIMIT": str(budget.agent_step_limit),
        "STH_MIN_CALL_INTERVAL_S": str(budget.call_interval_s),
        "STH_TREATMENTS_DIR": str(TREATMENTS_DIR),
    }


def log_attempt(run_dir: Path, record: Dict[str, object]) -> None:
    """Append one job attempt to the attempt log.

    Args:
        run_dir: Run folder.
        record: Attempt details.
    """
    with _LOG_LOCK, open(run_dir / ATTEMPT_LOG_FILE, "a", encoding="utf-8") as log:
        log.write(json.dumps(record) + "\n")


def run_job(job: Dict[str, str], model: str, run_dir: Path, env: Dict[str, str], ports: "Queue[int]",
            stop: threading.Event) -> None:
    """Run one task in one arm through the patched harness.

    Args:
        job: ``{"instance_id", "arm"}``.
        model: Key in ``ALL_MODEL_CONFIGS``.
        run_dir: Run folder.
        env: Subprocess environment.
        ports: Free LiteLLM ports, one per worker.
        stop: Set when the daily quota runs out.
    """
    instance_id, arm = job["instance_id"], job["arm"]
    if stop.is_set() or is_done(run_dir, arm, instance_id):
        return
    port = ports.get()
    try:
        log_path = run_dir / "logs" / f"{instance_id}__{arm}.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        command = [sys.executable, str(GENERATE_SCRIPT), *harness_args(arm, model, run_dir),
                   "--filter_spec", f"^{re.escape(instance_id)}$", "--slice_spec", "",
                   "--workers", "1", "--progress", "tqdm", "--port", str(port)]
        started = datetime.now(timezone.utc).isoformat()
        with open(log_path, "w", encoding="utf-8") as log:
            completed = subprocess.run(command, env=env, stdout=log, stderr=subprocess.STDOUT)
        done = is_done(run_dir, arm, instance_id)
        output = log_path.read_text(encoding="utf-8", errors="ignore")
        rate_limited = not done and any(marker in output for marker in RATE_LIMIT_MARKERS)
        log_attempt(run_dir, {"instance_id": instance_id, "arm": arm, "started": started,
                              "returncode": completed.returncode, "done": done, "rate_limited": rate_limited})
        print(f"{instance_id} [{arm}]: {'done' if done else 'FAILED, see ' + str(log_path)}")
        if rate_limited:
            stop.set()
    finally:
        ports.put(port)


def run(name: str = DEFAULT_PROFILE, profile: str = DEFAULT_PROFILE, model: str = DEFAULT_MODEL,
        rpm: int = DEFAULT_RPM, seed: int = SELECTION_SEED) -> None:
    """Generate patches for every scheduled job.

    Args:
        name: Run name; output goes to ``output/<name>``.
        profile: Key in ``PROFILES``.
        model: Key in ``ALL_MODEL_CONFIGS``.
        rpm: Model requests per minute allowed by your free tier.
        seed: Random seed for a new schedule.
    """
    if not load_manifest().get("frozen"):
        sys.exit("Treatments are not frozen. Run `python -m experiment.treatments freeze` first.")
    budget = plan_budget(profile, rpm)
    run_dir = OUTPUT_DIR / name
    jobs = load_or_create_schedule(run_dir, [t["instance_id"] for t in load_tasks()], seed)
    print(f"{len(jobs)} jobs, step limit {budget.agent_step_limit}, {budget.workers} workers, "
          f"about {budget.estimated_minutes} minutes")
    ports: "Queue[int]" = Queue()
    for index in range(budget.workers):
        ports.put(BASE_AGENT_PORT + index * PORT_STRIDE)
    stop = threading.Event()
    env = run_environment(budget)
    with ThreadPoolExecutor(max_workers=budget.workers) as pool:
        for job in jobs:
            pool.submit(run_job, job, model, run_dir, env, ports, stop)
    if stop.is_set():
        sys.exit("Stopped: free-tier quota reached. Rerun the same command after the quota resets.")
    remaining = [j for j in jobs if not is_done(run_dir, j["arm"], j["instance_id"])]
    print(f"Finished. {len(remaining)} job(s) still failed; rerun to retry them." if remaining else "All jobs done.")


def evaluate(name: str = DEFAULT_PROFILE, model: str = DEFAULT_MODEL, workers: Optional[int] = None) -> None:
    """Score every arm's patches with the benchmark's tests. Makes no model calls.

    Args:
        name: Run name under ``output/``.
        model: Key in ``ALL_MODEL_CONFIGS`` used for the run.
        workers: Parallel evaluation containers per arm.
    """
    run_dir = OUTPUT_DIR / name
    env = {**os.environ, "AGENTBENCH_DOCKER_NETWORK": ISOLATION_ENV["AGENTBENCH_DOCKER_NETWORK"]}
    for arm in ARMS:
        command = [sys.executable, str(EVALUATE_SCRIPT), *harness_args(arm, model, run_dir),
                   "--workers", str(workers or EVALUATION_WORKERS)]
        subprocess.run(command, env=env, check=True)


if __name__ == "__main__":
    fire.Fire({"run": run, "evaluate": evaluate})
