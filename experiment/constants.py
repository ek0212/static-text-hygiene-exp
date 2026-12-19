"""Shared constants for the static text hygiene pilot."""

from pathlib import Path
from typing import Dict, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent

DATASET_NAME = "eth-sri/agentbench"
DATASET_SPLIT = "train"
BENCHMARK = "agentbench"
GENERATOR = "miniswe_agents"
DEFAULT_MODEL = "gemini-3.8-flash-free"
SELECTION_SEED = 20261215

TASKS_FILE = REPO_ROOT / "experiment" / "tasks.json"
SKILL_FILE = REPO_ROOT / "skill" / "SKILL.md"
SKILL_CAP_PLACEHOLDER = "X%"
DEFAULT_SKILL_CAP_PERCENT = 50
TREATMENTS_DIR = REPO_ROOT / "treatments"
MANIFEST_FILE = TREATMENTS_DIR / "manifest.json"
CLEANER_LOG_DIR = TREATMENTS_DIR / "cleaner_logs"
OUTPUT_DIR = REPO_ROOT / "output"
RESULTS_DIR = REPO_ROOT / "results"
GENERATE_SCRIPT = REPO_ROOT / "scripts" / "agentbench" / "run_harness" / "generate.py"
EVALUATE_SCRIPT = REPO_ROOT / "scripts" / "agentbench" / "run_harness" / "evaluate.py"
ATTEMPT_LOG_FILE = "attempts.jsonl"
SCHEDULE_FILE = "schedule.json"
LOCAL_SENTINELS_FILE = REPO_ROOT / "sentinels.local.txt"

ARM_ORIGINAL = "original"
ARM_CLEANED = "cleaned"
ARM_NONE = "none"
ARMS: Tuple[str, ...] = (ARM_ORIGINAL, ARM_CLEANED, ARM_NONE)
ARM_PLAN_TYPES: Dict[str, str] = {
    ARM_ORIGINAL: "frozen_original",
    ARM_CLEANED: "frozen_cleaned",
    ARM_NONE: "no_plan",
}

ISOLATION_ENV: Dict[str, str] = {
    "STH_ISOLATE": "1",
    "AGENTBENCH_DOCKER_NETWORK": "bridge",
}
RATE_LIMIT_MARKERS: Tuple[str, ...] = ("RateLimitError", "RESOURCE_EXHAUSTED", "429")

# A hit in any prompt, trajectory or patch means a personal setup leaked and invalidates the run.
# Add private phrases to sentinels.local.txt (gitignored), one per line.
DEFAULT_SENTINELS: Tuple[str, ...] = (
    "Eve Kazarian",
    "evekazarian",
    "RAI-Safety-Platform",
    "Agent Working Agreement",
)
CANARY_TOKEN = "STH-CANARY-7f3e9c21"
CANARY_FILE_NAME = "AGENTS.md"
CANARY_HOME_SKILL_DIR = ".agents"

HOST_INSTRUCTION_PATHS: Tuple[str, ...] = (
    ".agents",
    ".copilot",
    ".claude",
    ".codex",
    ".cursor",
    ".gemini",
    "AGENTS.md",
    "CLAUDE.md",
    ".config/github-copilot",
)
MINI_GLOBAL_ENV_FILE = ".config/mini-swe-agent/.env"
PARENT_INSTRUCTION_NAMES: Tuple[str, ...] = ("AGENTS.md", "CLAUDE.md", ".agents")
FORBIDDEN_ENV_VARS: Tuple[str, ...] = ("MSWEA_CONFIG_DIR", "MSWEA_MINI_CONFIG_PATH")
REPO_INSTRUCTION_NAMES: Tuple[str, ...] = ("AGENTS.md", "CLAUDE.md", "GEMINI.md", ".cursorrules")

CONTEXT_BLOCK_START = "----- Context from AGENTS.md -----"
CONTEXT_BLOCK_END = "----- End of AGENTS.md -----"

AGENT_STEP_LIMIT_MAX = 100
CLEANER_STEP_LIMIT_MAX = 60
CLEANER_PORT = 18180
BASE_AGENT_PORT = 18080
PORT_STRIDE = 10
EVALUATION_WORKERS = 4


def render_skill_text(cap_percent: int = DEFAULT_SKILL_CAP_PERCENT) -> str:
    """Load ``skill/SKILL.md`` and substitute ``X%`` with the run's cut-cap percentage.

    Args:
        cap_percent: Maximum percentage of tracked non-code lines permitted to be cut (1..99).

    Returns:
        Skill Markdown text with every ``X%`` placeholder replaced in memory.

    Raises:
        ValueError: If ``cap_percent`` is outside ``1..99`` or ``X%`` is missing from ``SKILL_FILE``.
    """
    if not isinstance(cap_percent, int) or isinstance(cap_percent, bool) or not (1 <= cap_percent <= 99):
        raise ValueError(f"cap_percent must be an int in 1..99, got {cap_percent!r}")
    raw = SKILL_FILE.read_text(encoding="utf-8")
    if SKILL_CAP_PLACEHOLDER not in raw:
        raise ValueError(f"Missing {SKILL_CAP_PLACEHOLDER!r} placeholder in {SKILL_FILE}")
    return raw.replace(SKILL_CAP_PLACEHOLDER, f"{cap_percent}%")
SETUP_OVERHEAD_MIN = 12

# Wall-clock profiles. Step limits come from your free-tier requests-per-minute (RPM) so every
# phase fits its window; the same limit applies to every arm.
PROFILES: Dict[str, Dict[str, int]] = {
    "two-task": {"tasks": 2, "workers": 1, "cleaner_minutes": 4, "agent_minutes": 18},
    "quick": {"tasks": 4, "workers": 3, "cleaner_minutes": 6, "agent_minutes": 30},
    "full": {"tasks": 12, "workers": 3, "cleaner_minutes": 30, "agent_minutes": 300},
}
DEFAULT_PROFILE = "quick"
DEFAULT_RPM = 10
SECONDS_PER_MINUTE = 60
CLEANER_INSTRUCTION = (
    "Apply the skill above to /testbed/AGENTS.md, the agent instruction file for this repository. "
    "Inspect the repository as the skill directs, edit only AGENTS.md, and put the skill's report in "
    "your final THOUGHT instead of a file. When finished, run `echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT` alone."
)
CLEANER_FORMAT_RULES = (
    "Every response must contain a THOUGHT section followed by exactly ONE bash code block "
    "with ONE command, formatted like this:\n\n"
    "THOUGHT: why this command helps.\n\n```bash\nls -la\n```\n\n"
    "Every command runs in a new subshell inside /testbed. There is no network access."
)
