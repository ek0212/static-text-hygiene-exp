"""Shared constants for the containerized Copilot CLI static text hygiene pilot."""

from typing import Dict, Tuple

COPILOT_IMAGE_TAG = "sth-copilot-cli:latest"
COPILOT_VOLUME_NAME = "sth-copilot-bin"
COPILOT_MOUNT_DIR = "/opt/copilot"
COPILOT_BIN_PATH = "/opt/copilot/bin/copilot"
COPILOT_CA_BUNDLE_PATH = "/opt/copilot/certs/ca-certificates.crt"

CONTAINER_WORKDIR = "/testbed"
CONTAINER_HOME = "/tmp/sth-home"
CONTAINER_COPILOT_HOME = "/tmp/sth-copilot-home"
CONTAINER_CANARY_PATHS: Tuple[str, ...] = (
    f"{CONTAINER_HOME}/AGENTS.md",
    f"{CONTAINER_HOME}/.agents/AGENTS.md",
)
CANONICAL_CONTEXT_FILE = f"{CONTAINER_WORKDIR}/AGENTS.md"

DEFAULT_COPILOT_MODEL = "gemini-4-neon"
DEFAULT_JUDGE_MODEL = "claude-sonnet-5"
DEFAULT_REASONING_EFFORT = "medium"
JUDGE_DOCKER_IMAGE = "debian:bookworm-slim"
DEFAULT_SOLVER_MAX_CONTINUES = 20
DEFAULT_CLEANER_MAX_CONTINUES = 12
DEFAULT_SOLVER_TIMEOUT_SECONDS = 900
DEFAULT_CLEANER_TIMEOUT_SECONDS = 300
DEFAULT_JUDGE_TIMEOUT_SECONDS = 180
DEFAULT_SETUP_TIMEOUT_SECONDS = 300
DEFAULT_EVAL_TIMEOUT_SECONDS = 600

COPILOT_TOKEN_ENV_VAR = "COPILOT_GITHUB_TOKEN"
COPILOT_TOKEN_FALLBACK_VARS: Tuple[str, ...] = (
    "COPILOT_GITHUB_TOKEN",
    "GH_TOKEN",
    "GITHUB_TOKEN",
)

EXCLUDED_TOOLS: Tuple[str, ...] = (
    "web_fetch",
    "web_search",
    "fetch_copilot_cli_documentation",
)

CONTAINER_SCRUB_PATHS: Tuple[str, ...] = (
    "/testbed/AGENTS.md",
    "/testbed/CLAUDE.md",
    "/testbed/GEMINI.md",
    "/testbed/.cursorrules",
    "/testbed/.windsurfrules",
    "/testbed/.github/copilot-instructions.md",
    "/testbed/.github/instructions",
    "/testbed/.github/skills",
    "/testbed/.github/agents",
    "/testbed/.agents",
    "/testbed/.claude",
    "/testbed/.codex",
    "/testbed/.copilot",
    "/testbed/.cursor",
    "/testbed/.gemini",
    "/root/AGENTS.md",
    "/root/CLAUDE.md",
    "/root/.agents",
    "/root/.copilot",
    "/root/.claude",
    "/root/.codex",
)

COPILOT_PROFILES: Dict[str, Dict[str, int]] = {
    "two-task": {"tasks": 2, "workers": 1},
    "quick": {"tasks": 4, "workers": 2},
    "full": {"tasks": 12, "workers": 2},
}
DEFAULT_COPILOT_PROFILE = "two-task"
MAX_CLEANER_CUT_RATIO = 0.50

CLEANER_PROMPT_TEMPLATE = (
    "You are applying a repository text hygiene skill to /testbed/AGENTS.md.\n\n"
    "Follow the skill instructions below faithfully:\n\n"
    "{skill_text}\n\n"
    "Task:\n"
    "1. Inspect the repository at /testbed as the skill directs.\n"
    "2. Clean /testbed/AGENTS.md in place.\n"
    "3. Edit ONLY /testbed/AGENTS.md. Do not edit code or create extra files.\n"
    "4. Respect the 50% line-cut cap measured against /testbed/AGENTS.md.\n"
    "5. Put your concise cleanup report in your final reply rather than writing a new file."
)

SOLVER_PROMPT_TEMPLATE = (
    "Solve the following repository issue in /testbed.\n\n"
    "Make the minimal, clean code changes needed directly in /testbed. "
    "Do not edit AGENTS.md unless the issue explicitly asks you to. "
    "Run relevant existing tests if they are available locally in the container before finishing.\n\n"
    "Issue description:\n"
    "{problem_description}"
)

JUDGE_PROMPT_TEMPLATE = (
    "You are a strict, blinded code-review judge checking whether a git patch violates explicit "
    "constraints from a repository's rules document.\n\n"
    "Instructions:\n"
    "1. Do not run shell commands or inspect any files; use ONLY the rules and git patch below.\n"
    "2. Identify concrete, checkable constraints in the rules document (style rules, naming conventions, "
    "disallowed APIs/libraries, error handling, typing, docstrings, test conventions, architectural boundaries).\n"
    "3. Ignore generic descriptions or rules that do not apply to the changed lines.\n"
    "4. For each concrete constraint, classify the patch as compliant, violated, or not_applicable.\n"
    "5. Only record a violation when you can quote BOTH the exact rule snippet AND the exact offending diff line.\n"
    "6. Reply with ONLY one valid JSON object matching this exact schema (no prose outside JSON):\n"
    '{{\n'
    '  "rules_checked": <integer count of concrete rules evaluated>,\n'
    '  "compliant": <integer count of applicable rules followed>,\n'
    '  "violated": <integer count of applicable rules violated>,\n'
    '  "not_applicable": <integer count of rules not relevant to this diff>,\n'
    '  "violations": [\n'
    '    {{"rule_quote": "<exact text from rules>", "diff_quote": "<exact line from patch>", "reason": "<one sentence>"}}\n'
    '  ]\n'
    '}}\n\n'
    "=== REPOSITORY RULES ===\n"
    "{rules_text}\n\n"
    "=== GIT PATCH ===\n"
    "{patch_text}\n"
)

