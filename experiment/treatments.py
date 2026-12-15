"""Store, hash and freeze the per-task treatment files.

``treatments/manifest.json`` maps each arm and task to the SHA-256 of its text.
The frozen planner refuses to run until ``freeze`` marks the manifest frozen.
"""

import json
import sys
from datetime import datetime, timezone
from typing import Any, Dict, List

import fire

from agentbench.isolation import sha256_text
from experiment.constants import (
    ARM_CLEANED,
    ARM_ORIGINAL,
    CLEANER_FORMAT_RULES,
    CLEANER_INSTRUCTION,
    MANIFEST_FILE,
    SKILL_FILE,
    TASKS_FILE,
    TREATMENTS_DIR,
)


class FrozenManifestError(RuntimeError):
    """Raised when code tries to change treatments after they were frozen."""


def load_manifest() -> Dict[str, Any]:
    """Load the treatment manifest, or an empty one.

    Returns:
        The manifest dictionary.
    """
    if MANIFEST_FILE.exists():
        return json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))
    return {"frozen": False, "arms": {}, "cleanup": {}}


def save_manifest(manifest: Dict[str, Any]) -> None:
    """Write the treatment manifest.

    Args:
        manifest: Manifest dictionary to write.
    """
    MANIFEST_FILE.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST_FILE.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")


def ensure_not_frozen(manifest: Dict[str, Any]) -> None:
    """Stop any edit to frozen treatments.

    Args:
        manifest: Current manifest.

    Raises:
        FrozenManifestError: If the manifest is frozen.
    """
    if manifest.get("frozen"):
        raise FrozenManifestError("treatments are frozen; start a new experiment folder to change them")


def record_treatment(manifest: Dict[str, Any], arm: str, instance_id: str, text: str) -> str:
    """Write a treatment file and its hash into the manifest.

    Args:
        manifest: Manifest to update in memory.
        arm: Treatment arm name.
        instance_id: Task instance id.
        text: Treatment text.

    Returns:
        SHA-256 of the text.
    """
    ensure_not_frozen(manifest)
    path = TREATMENTS_DIR / arm / f"{instance_id}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    digest = sha256_text(text)
    manifest.setdefault("arms", {}).setdefault(arm, {})[instance_id] = digest
    return digest


def load_tasks() -> List[Dict[str, Any]]:
    """Load the final pilot task list.

    Returns:
        Task records written by ``extract_originals``.
    """
    return json.loads(TASKS_FILE.read_text(encoding="utf-8"))["tasks"]


def missing_treatments(manifest: Dict[str, Any], tasks: List[Dict[str, Any]]) -> List[str]:
    """List tasks that lack an original or cleaned treatment.

    Args:
        manifest: Current manifest.
        tasks: Pilot tasks.

    Returns:
        ``"<arm>:<instance_id>"`` entries for every missing treatment.
    """
    arms = manifest.get("arms", {})
    return [
        f"{arm}:{task['instance_id']}"
        for task in tasks
        for arm in (ARM_ORIGINAL, ARM_CLEANED)
        if task["instance_id"] not in arms.get(arm, {})
    ]


def freeze() -> None:
    """Freeze the treatments so no agent run can start until they are fixed.

    Raises:
        SystemExit: If any task lacks a treatment.
    """
    manifest = load_manifest()
    ensure_not_frozen(manifest)
    missing = missing_treatments(manifest, load_tasks())
    if missing:
        sys.exit(f"Cannot freeze, missing treatments: {', '.join(missing)}")
    manifest.update(
        {
            "frozen": True,
            "frozen_at": datetime.now(timezone.utc).isoformat(),
            "skill_sha256": sha256_text(SKILL_FILE.read_text(encoding="utf-8")),
            "cleaner_prompt_sha256": sha256_text(CLEANER_INSTRUCTION + CLEANER_FORMAT_RULES),
        }
    )
    save_manifest(manifest)
    print(f"Frozen. Commit {TREATMENTS_DIR.name}/ before any agent run.")


def status() -> None:
    """Print how many treatments exist per arm and whether they are frozen."""
    manifest = load_manifest()
    for arm, entries in sorted(manifest.get("arms", {}).items()):
        print(f"{arm}: {len(entries)} treatments")
    print(f"frozen: {manifest.get('frozen', False)}")


if __name__ == "__main__":
    fire.Fire({"freeze": freeze, "status": status})
