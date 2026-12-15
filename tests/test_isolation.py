"""Tests for the container instruction-file audit."""

from agentbench.isolation import CONTEXT_FILE_PATHS, find_audit_violations


def test_find_audit_violations_stray_instruction_file_is_reported() -> None:
    """A personal instruction folder in the container fails the audit even when the arm's files are right."""
    found = [*CONTEXT_FILE_PATHS, "/root/.agents"]

    violations = find_audit_violations(found, expected_sha256="abc", agents_md_sha256="abc")

    assert violations == ["unexpected instruction path: /root/.agents"]


def test_find_audit_violations_no_context_arm_rejects_context_files() -> None:
    """The no-context arm fails if any context file is present, and ignores installed packages."""
    found = ["/testbed/AGENTS.md", "/testbed/.venv/lib/site-packages/pkg/AGENTS.md"]

    violations = find_audit_violations(found, expected_sha256=None, agents_md_sha256="abc")

    assert violations == ["unexpected instruction path: /testbed/AGENTS.md"]
