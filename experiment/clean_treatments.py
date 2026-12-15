"""Apply the static text hygiene skill to each Original treatment in a sandboxed container.

The cleaner is mini-SWE-agent with the skill text as its system prompt and one fixed
instruction. It sees only the repository at the task's base revision: no issue text,
reference patch or tests, no network, no git history, and no personal instruction files.
"""

import os
from collections import defaultdict
from copy import deepcopy
from typing import Any, Dict, List

import fire

from agentbench.benchmarks.agentbench import AgentbenchBenchmark
from agentbench.generators.miniswe_agents import DefaultAgent
from agentbench.isolation import apply_isolation
from agentbench.model import get_model
from agentbench.planners.frozen_planner import write_context_file
from agentbench.utils.io_utils import save_traj
from configs import ALL_MODEL_CONFIGS
from experiment.budget import plan_budget
from experiment.constants import (
    ARM_CLEANED,
    ARM_ORIGINAL,
    CLEANER_FORMAT_RULES,
    CLEANER_INSTRUCTION,
    CLEANER_LOG_DIR,
    CLEANER_PORT,
    DATASET_NAME,
    DATASET_SPLIT,
    DEFAULT_MODEL,
    DEFAULT_PROFILE,
    DEFAULT_RPM,
    ISOLATION_ENV,
    SECONDS_PER_MINUTE,
    SKILL_FILE,
    TREATMENTS_DIR,
)
from experiment.treatments import ensure_not_frozen, load_manifest, load_tasks, record_treatment, save_manifest

AGENTS_MD_PATH = "/testbed/AGENTS.md"
SUBMITTED_STATUS = "Submitted"


def cleaner_system_template(skill_text: str) -> str:
    """Build the cleaner's system prompt: the skill verbatim, then the output format.

    Args:
        skill_text: Contents of SKILL.md.

    Returns:
        A Jinja template that renders the skill text unchanged.
    """
    return "{% raw %}" + skill_text + "{% endraw %}\n\n" + CLEANER_FORMAT_RULES


def group_by_original(tasks: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """Group tasks that share an identical original context file, earliest task first.

    Args:
        tasks: Pilot tasks with ``original_sha256`` and ``created_at``.

    Returns:
        Tasks keyed by original hash. The first task's revision is used for cleanup,
        so the cleaner never sees code newer than any task that reuses its output.
    """
    groups: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for task in sorted(tasks, key=lambda t: t["created_at"]):
        groups[task["original_sha256"]].append(task)
    return dict(groups)


def line_count(text: str) -> int:
    """Count non-blank lines.

    Args:
        text: Text to count.

    Returns:
        Number of lines with any non-whitespace character.
    """
    return sum(1 for line in text.splitlines() if line.strip())


def clean_one(benchmark: AgentbenchBenchmark, model_config: Dict[str, Any], instance_id: str,
              original: str, skill_text: str, step_limit: int) -> Dict[str, Any]:
    """Run the cleaner on one original context file.

    Args:
        benchmark: Loaded CTXbench benchmark.
        model_config: Model config pointing at the running LiteLLM proxy.
        instance_id: Task whose base revision the cleaner inspects.
        original: Original context file text.
        skill_text: Contents of SKILL.md.
        step_limit: Maximum cleaner steps.

    Returns:
        Exit status, cleaned text (None unless submitted) and the trajectory owner.
    """
    instance = benchmark.get_single_instance(instance_id)
    env = instance.setup({}, setup_repo=True)
    try:
        instance.remove_agents_md_files(env)
        expected = write_context_file(env, original, file_names=("AGENTS.md",))
        isolation = apply_isolation(env, expected, context_paths=(AGENTS_MD_PATH,))
        agent = DefaultAgent(
            model=get_model(config=model_config),
            env=env,
            system_template=cleaner_system_template(skill_text),
            instance_template=CLEANER_INSTRUCTION,
            step_limit=step_limit,
        )
        exit_status, result = agent.run("")
        exists = env.execute(f"test -f {AGENTS_MD_PATH}", timeout=False).get("returncode", 1) == 0
        cleaned = env.read_file("AGENTS.md") if exists else ""
        return {"exit_status": exit_status, "result": result, "cleaned": cleaned,
                "agent": agent, "isolation": isolation}
    finally:
        env.cleanup()


def main(model: str = DEFAULT_MODEL, profile: str = DEFAULT_PROFILE, rpm: int = DEFAULT_RPM) -> None:
    """Clean every unique original treatment and record the cleaned treatments.

    Args:
        model: Key in ``ALL_MODEL_CONFIGS``.
        profile: Key in ``PROFILES``; sets the cleaner step limit with ``rpm``.
        rpm: Model requests per minute allowed by your free tier.
    """
    os.environ.update(ISOLATION_ENV)
    os.environ["STH_MIN_CALL_INTERVAL_S"] = str(SECONDS_PER_MINUTE / rpm)
    manifest = load_manifest()
    ensure_not_frozen(manifest)
    budget = plan_budget(profile, rpm)
    skill_text = SKILL_FILE.read_text(encoding="utf-8")
    model_config = {**deepcopy(ALL_MODEL_CONFIGS[model]), "model_class": "litellm_server", "port": CLEANER_PORT}
    server = get_model(config=model_config)
    server.serve()
    benchmark = AgentbenchBenchmark(dataset_name=DATASET_NAME, split=DATASET_SPLIT)
    CLEANER_LOG_DIR.mkdir(parents=True, exist_ok=True)
    try:
        for digest, group in group_by_original(load_tasks()).items():
            if all(task["instance_id"] in manifest.get("arms", {}).get(ARM_CLEANED, {}) for task in group):
                continue
            source = group[0]["instance_id"]
            original = (TREATMENTS_DIR / ARM_ORIGINAL / f"{source}.md").read_text(encoding="utf-8")
            outcome = clean_one(benchmark, model_config, source, original, skill_text, budget.cleaner_step_limit)
            save_traj(
                generator=outcome["agent"],
                path=CLEANER_LOG_DIR / f"{digest[:12]}.traj.json",
                exit_status=outcome["exit_status"],
                result=outcome["result"],
                extra_info={"isolation": outcome["isolation"], "source_task": source},
            )
            if outcome["exit_status"] != SUBMITTED_STATUS:
                print(f"Cleaner did not finish for {source} ({outcome['exit_status']}); rerun to retry")
                continue
            cleaned = outcome["cleaned"]
            for task in group:
                record_treatment(manifest, ARM_CLEANED, task["instance_id"], cleaned)
            before, after = line_count(original), line_count(cleaned)
            manifest.setdefault("cleanup", {})[digest] = {
                "source_task": source,
                "tasks": [task["instance_id"] for task in group],
                "lines_before": before,
                "lines_after": after,
                "percent_cut": round(100 * (before - after) / before, 1) if before else 0.0,
                "step_limit": budget.cleaner_step_limit,
                "model": model,
            }
            save_manifest(manifest)
            print(f"Cleaned {source}: {before} -> {after} lines")
    finally:
        server.stop()


if __name__ == "__main__":
    fire.Fire(main)
