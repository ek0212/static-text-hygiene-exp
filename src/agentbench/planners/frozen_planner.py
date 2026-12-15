"""Planner that writes a frozen, hash-checked treatment file as the repository context.

Used by the static text hygiene experiment for the Original and Skill-cleaned arms.
Treatments live in ``<treatments_dir>/<arm>/<instance_id>.md`` and their hashes in
``<treatments_dir>/manifest.json``.
"""

import json
import os
import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional

from agentbench import Environment, Instance, Model
from agentbench.isolation import sha256_text

TREATMENTS_DIR_ENV_VAR = "STH_TREATMENTS_DIR"
DEFAULT_TREATMENTS_DIR = "treatments"
MANIFEST_FILE_NAME = "manifest.json"
CONTEXT_FILE_NAMES = ("AGENTS.md", "CLAUDE.md")


class TreatmentError(RuntimeError):
    """Raised when a frozen treatment is missing, unfrozen, or altered."""


@dataclass
class FrozenPlannerConfig:
    """Configuration for the frozen planner.

    Attributes:
        arm: Treatment folder name, for example ``original`` or ``cleaned``.
        storage_dir: Unused; accepted for harness compatibility.
        plan_model: Unused; accepted for harness compatibility.
        generator_config: Unused; accepted for harness compatibility.
        model_config: Unused; accepted for harness compatibility.
    """

    arm: str
    storage_dir: str = "output/plans"
    plan_model: str = "dummy"
    generator_config: Optional[Dict[str, Any]] = None
    model_config: Optional[Dict[str, Any]] = None


def load_treatment(treatments_dir: Path, arm: str, instance_id: str) -> str:
    """Load a frozen treatment and verify it against the manifest.

    Args:
        treatments_dir: Root folder holding arm folders and ``manifest.json``.
        arm: Treatment arm name.
        instance_id: Task instance id.

    Returns:
        The treatment text.

    Raises:
        TreatmentError: If the manifest is not frozen, or the file is missing or altered.
    """
    manifest = json.loads((treatments_dir / MANIFEST_FILE_NAME).read_text(encoding="utf-8"))
    if not manifest.get("frozen"):
        raise TreatmentError("treatments are not frozen; run experiment.freeze before any agent run")
    expected = manifest.get("arms", {}).get(arm, {}).get(instance_id)
    path = treatments_dir / arm / f"{instance_id}.md"
    if expected is None or not path.exists():
        raise TreatmentError(f"no frozen {arm} treatment for {instance_id}")
    text = path.read_text(encoding="utf-8")
    if sha256_text(text) != expected:
        raise TreatmentError(f"{path} does not match its manifest hash")
    return text


def write_context_file(env: Environment, text: str, file_names: tuple = CONTEXT_FILE_NAMES) -> str:
    """Write context text into the repository root and return the in-container hash.

    Args:
        env: Task environment.
        text: Context text to write.
        file_names: Root-level files to write the same text into.

    Returns:
        SHA-256 of AGENTS.md as read back from the container.

    Raises:
        TreatmentError: If the read-back content differs from the treatment.
    """
    for name in file_names:
        env.execute(f"echo {shlex.quote(text)} > {name}", timeout=False)
    written = env.read_file(file_names[0])
    if written.strip() != text.strip():
        raise TreatmentError("context file read back from the container differs from the treatment")
    return sha256_text(written)


class FrozenPlanner:
    """Writes one arm's frozen treatment as AGENTS.md and CLAUDE.md."""

    def __init__(self, **kwargs: Any) -> None:
        """Create the planner.

        Args:
            **kwargs: Fields of ``FrozenPlannerConfig``.
        """
        self.config = FrozenPlannerConfig(**kwargs)
        self.treatments_dir = Path(os.getenv(TREATMENTS_DIR_ENV_VAR, DEFAULT_TREATMENTS_DIR))

    def plan(self, env: Environment, model: Model, instance: Instance) -> None:
        """Remove existing instruction files and write the frozen treatment.

        Args:
            env: Task environment.
            model: Unused.
            instance: Task instance.
        """
        text = load_treatment(self.treatments_dir, self.config.arm, instance.instance_id)
        if hasattr(instance, "remove_agents_md_files"):
            instance.remove_agents_md_files(env)
        env.expected_context_sha256 = write_context_file(env, text)

    def update_plan(self, **kwargs: Any) -> None:
        """No-op; frozen treatments never change during a run."""
