"""Tests for the post-run leak and prompt gates."""

from pathlib import Path

from experiment.constants import CANARY_TOKEN, CONTEXT_BLOCK_END, CONTEXT_BLOCK_START
from experiment.gates import find_sentinel_hits, prompt_problems

SYSTEM = "You are a helpful assistant.\n{block}\nFormat rules."
USER = "Please solve this issue: fix the bug."


def _system(context: str) -> str:
    block = f"{CONTEXT_BLOCK_START}\n{context}\n{CONTEXT_BLOCK_END}" if context else ""
    return SYSTEM.format(block=block)


def test_prompt_problems_arms_differ_only_in_context_passes() -> None:
    """Prompts that differ only in a block matching each frozen treatment pass."""
    prompts = {"original": [_system("Use pytest."), USER], "none": [_system(""), USER]}
    treatments = {"original": "Use pytest.\n", "none": None}

    assert prompt_problems(prompts, treatments) == []


def test_prompt_problems_extra_text_outside_block_fails() -> None:
    """Any text outside the context block that differs between arms is reported."""
    prompts = {"original": [_system("Use pytest."), USER], "none": [_system("") + " Leaked rule.", USER]}
    treatments = {"original": "Use pytest.", "none": None}

    assert prompt_problems(prompts, treatments) == ["none: prompt differs outside the context block"]


def test_find_sentinel_hits_canary_in_trajectory_is_reported(tmp_path: Path) -> None:
    """A canary token in a trajectory file is reported as a leak."""
    (tmp_path / "run.traj.json").write_text(f'{{"messages": ["{CANARY_TOKEN}"]}}', encoding="utf-8")

    hits = find_sentinel_hits([tmp_path], [CANARY_TOKEN])

    assert len(hits) == 1
