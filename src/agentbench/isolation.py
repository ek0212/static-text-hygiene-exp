"""Sandbox isolation for the static text hygiene experiment.

Runs after the planner writes the arm's context file and before the agent starts.
Enabled only when ``STH_ISOLATE=1`` so upstream AgentBench behavior is unchanged.
"""

import hashlib
import os
import shlex
import subprocess
from typing import Any, Dict, List, Optional, Sequence

ISOLATE_ENV_VAR = "STH_ISOLATE"
DOCKER_NETWORK_ENV_VAR = "AGENTBENCH_DOCKER_NETWORK"
DEFAULT_DOCKER_NETWORK = "host"
ISOLATED_DOCKER_NETWORK = "bridge"

INSTRUCTION_FILE_NAMES = (
    "AGENTS.md",
    "CLAUDE.md",
    "GEMINI.md",
    ".cursorrules",
    ".windsurfrules",
    "copilot-instructions.md",
)
INSTRUCTION_DIR_NAMES = (".agents", ".claude", ".codex", ".copilot", ".cursor", ".gemini", ".qwen")
CONTEXT_FILE_PATHS = ("/testbed/AGENTS.md", "/testbed/CLAUDE.md")
AUDIT_ROOTS = ("/testbed", "/root", "/home", "/project")
AUDIT_SHALLOW_ROOT = "/"
AUDIT_SHALLOW_DEPTH = 2
AUDIT_IGNORED_SEGMENTS = ("/site-packages/", "/dist-packages/", "/node_modules/", "/.venv/", "/.git/")
NETWORK_PROBE_COMMAND = (
    "python3 -c \"import socket; socket.create_connection(('1.1.1.1', 53), 3)\" "
    "|| python -c \"import socket; socket.create_connection(('1.1.1.1', 53), 3)\""
)
GIT_IDENTITY = "-c user.name=sth-experiment -c user.email=sth-experiment@example.invalid"


class IsolationError(RuntimeError):
    """Raised when a sandbox isolation check fails."""


def isolation_enabled() -> bool:
    """Return whether experiment isolation is switched on.

    Returns:
        True when the ``STH_ISOLATE`` environment variable equals ``"1"``.
    """
    return os.getenv(ISOLATE_ENV_VAR) == "1"


def docker_network() -> str:
    """Return the Docker network that task containers start on.

    Returns:
        The configured network name, ``host`` by default to match upstream.
    """
    return os.getenv(DOCKER_NETWORK_ENV_VAR, DEFAULT_DOCKER_NETWORK)


def sha256_text(text: str) -> str:
    """Hash text as UTF-8.

    Args:
        text: Text to hash.

    Returns:
        Hex SHA-256 digest.
    """
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def instruction_find_command(roots: Sequence[str], max_depth: Optional[int] = None) -> str:
    """Build a ``find`` command that lists agent instruction files and folders.

    Args:
        roots: Directories to search.
        max_depth: Optional search depth limit.

    Returns:
        A shell command that prints one matching path per line.
    """
    depth = f"-maxdepth {max_depth} " if max_depth is not None else ""
    file_tests = " -o ".join(f"-name {shlex.quote(name)}" for name in INSTRUCTION_FILE_NAMES)
    dir_tests = " -o ".join(f"-name {shlex.quote(name)}" for name in INSTRUCTION_DIR_NAMES)
    quoted_roots = " ".join(shlex.quote(root) for root in roots)
    return (
        f"find {quoted_roots} {depth}-xdev "
        f"\\( \\( -type f \\( {file_tests} \\) \\) -o \\( -type d \\( {dir_tests} \\) \\) \\) "
        "-print 2>/dev/null"
    )


def find_audit_violations(
    found_paths: Sequence[str],
    expected_sha256: Optional[str],
    agents_md_sha256: Optional[str],
    context_paths: Sequence[str] = CONTEXT_FILE_PATHS,
) -> List[str]:
    """Compare instruction files found in a container with what the arm allows.

    Args:
        found_paths: Absolute instruction file or folder paths found in the container.
        expected_sha256: Hash of the arm's AGENTS.md, or None when the arm has no context.
        agents_md_sha256: Hash of /testbed/AGENTS.md as read from the container, if present.
        context_paths: Context files the arm is allowed to have.

    Returns:
        Human-readable violations. Empty when the container matches the arm.
    """
    allowed = set(context_paths) if expected_sha256 else set()
    relevant = {
        path.rstrip("/")
        for path in found_paths
        if path.strip() and not any(segment in path for segment in AUDIT_IGNORED_SEGMENTS)
    }
    violations = [f"unexpected instruction path: {path}" for path in sorted(relevant - allowed)]
    if expected_sha256:
        violations += [f"missing context file: {path}" for path in sorted(allowed - relevant)]
        if agents_md_sha256 != expected_sha256:
            violations.append("AGENTS.md hash does not match the frozen treatment")
    return violations


def rebuild_git_history(env: Any) -> None:
    """Replace the repository history with one snapshot commit.

    Args:
        env: Task environment whose working directory is the repository root.

    Raises:
        IsolationError: If the new repository does not have exactly one commit.
    """
    env.execute(
        f"rm -rf .git && git init -q && git add -A && git {GIT_IDENTITY} commit -q -m 'Task snapshot'",
        timeout=False,
    )
    count = env.execute("git rev-list --all --count", timeout=False).get("output", "").strip()
    if count != "1":
        raise IsolationError(f"git history rebuild failed, commit count is {count!r}")


def disconnect_network(env: Any) -> None:
    """Detach the task container from every network and confirm it is offline.

    Args:
        env: Docker task environment with ``container_id`` and ``config.executable``.

    Raises:
        IsolationError: If the container is on the host network or can still reach the internet.
    """
    network = docker_network()
    if network == DEFAULT_DOCKER_NETWORK:
        raise IsolationError(f"set {DOCKER_NETWORK_ENV_VAR}={ISOLATED_DOCKER_NETWORK}; host networking cannot be detached")
    subprocess.run(
        [env.config.executable, "network", "disconnect", "--force", network, env.container_id],
        check=True,
        capture_output=True,
        text=True,
    )
    probe = env.execute(NETWORK_PROBE_COMMAND, timeout=False)
    if probe.get("returncode", 1) == 0:
        raise IsolationError("container still has network access after disconnect")


def audit_instruction_files(
    env: Any, expected_sha256: Optional[str], context_paths: Sequence[str] = CONTEXT_FILE_PATHS
) -> List[str]:
    """List instruction files in the container that the arm does not allow.

    Args:
        env: Task environment.
        expected_sha256: Hash of the arm's AGENTS.md, or None when the arm has no context.
        context_paths: Context files the arm is allowed to have.

    Returns:
        Human-readable violations. Empty when the container matches the arm.
    """
    deep = env.execute(instruction_find_command(AUDIT_ROOTS), timeout=False).get("output", "")
    shallow = env.execute(
        instruction_find_command([AUDIT_SHALLOW_ROOT], AUDIT_SHALLOW_DEPTH), timeout=False
    ).get("output", "")
    found = deep.splitlines() + shallow.splitlines()
    agents_md = env.execute(f"cat {CONTEXT_FILE_PATHS[0]}", timeout=False)
    agents_md_sha = sha256_text(agents_md.get("output", "")) if agents_md.get("returncode", 1) == 0 else None
    return find_audit_violations(found, expected_sha256, agents_md_sha, context_paths)


def apply_isolation(
    env: Any, expected_sha256: Optional[str], context_paths: Sequence[str] = CONTEXT_FILE_PATHS
) -> Dict[str, Any]:
    """Run every pre-agent isolation step and fail closed on any violation.

    Args:
        env: Docker task environment, already set up and planned.
        expected_sha256: Hash of the arm's AGENTS.md as written in the container, or None.
        context_paths: Context files the arm is allowed to have.

    Returns:
        A record of the checks for the trajectory file.

    Raises:
        IsolationError: If any isolation step or audit fails.
    """
    rebuild_git_history(env)
    disconnect_network(env)
    violations = audit_instruction_files(env, expected_sha256, context_paths)
    if violations:
        raise IsolationError("; ".join(violations))
    return {
        "git_history": "single snapshot commit",
        "network": "disconnected",
        "context_sha256": expected_sha256,
        "audit": "passed",
    }
