"""Unit tests for the containerized Copilot CLI runner and isolation gates."""

import json
from unittest.mock import Mock

from experiment.constants import ARM_CLEANED, ARM_NONE, ARM_ORIGINAL
from experiment.copilot_constants import (
    CONTAINER_COPILOT_HOME,
    CONTAINER_HOME,
    COPILOT_BIN_PATH,
    COPILOT_CA_BUNDLE_PATH,
    COPILOT_MOUNT_DIR,
    COPILOT_VOLUME_NAME,
    EXCLUDED_TOOLS,
)
from experiment.copilot_docker import (
    ContainerSession,
    build_copilot_exec_command,
    build_docker_run_command,
    capture_git_diff,
    parse_copilot_jsonl,
)
from experiment.copilot_gates import audit_copilot_telemetry, audit_cross_arm_instructions


def test_build_docker_run_command_default_args_mounts_no_host_paths() -> None:
    """Task containers mount only the named read-only Copilot volume and zero host directories."""
    cmd = build_docker_run_command("example/task:latest")

    volume_specs = [cmd[i + 1] for i, token in enumerate(cmd) if token == "-v"]
    assert volume_specs == [f"{COPILOT_VOLUME_NAME}:{COPILOT_MOUNT_DIR}:ro"]
    assert "--network=bridge" in cmd
    assert not any("\\" in arg or "C:" in arg or "/Users/" in arg for arg in cmd)


def test_build_copilot_exec_command_token_env_never_exposes_secret_value() -> None:
    """Auth token is passed by env var name only, with empty home and web tools excluded."""
    cmd = build_copilot_exec_command(
        container_id="cid123",
        prompt="Fix bug",
        model="gemini-4-neon",
        reasoning_effort="medium",
        max_continues=15,
    )

    assert f"HOME={CONTAINER_HOME}" in cmd
    assert f"COPILOT_HOME={CONTAINER_COPILOT_HOME}" in cmd
    assert "COPILOT_PLUGIN_DIR_ONLY=true" in cmd
    assert f"SSL_CERT_FILE={COPILOT_CA_BUNDLE_PATH}" in cmd
    assert "COPILOT_GITHUB_TOKEN" in cmd
    assert not any(arg.startswith("COPILOT_GITHUB_TOKEN=") for arg in cmd)
    assert COPILOT_BIN_PATH in cmd
    assert "--disable-builtin-mcps" in cmd
    assert "--no-ask-user" in cmd
    assert "--allow-all-urls" not in cmd
    for tool in EXCLUDED_TOOLS:
        assert tool in cmd


def test_parse_copilot_jsonl_multi_turn_extracts_tokens_calls_and_isolation_fields() -> None:
    """Multi-turn JSONL events aggregate prompt/output tokens, API/tool calls, and hashes."""
    events = [
        {"type": "session.start", "data": {"selectedModel": "gemini-4-neon", "copilotVersion": "1.0.128", "reasoningEffort": "medium", "sessionId": "s1"}},
        {"type": "session.skills_loaded", "data": {"skills": [{"name": "pr-stack", "source": "builtin", "enabled": True}]}},
        {"type": "session.mcp_servers_loaded", "data": {"servers": [{"name": "github-mcp-server", "status": "disabled"}]}},
        {"type": "model.call_finished", "data": {"turnId": "0", "outcome": "success"}},
        {"type": "assistant.message", "data": {"content": "Working", "outputTokens": 40, "toolRequests": [{"name": "bash"}, {"name": "view"}]}},
        {
            "type": "session.usage_checkpoint",
            "data": {
                "totalPremiumRequests": 1,
                "promptCacheBreakState": [
                    {
                        "models": {"gemini-4-neon": {"model_call_id": "c1", "prompt_tokens": 1000, "cache_read": 200, "cache_write": 0}},
                        "prefixes": {"p": {"semantic_inputs": {"customInstructions": "hash-orig"}}},
                    }
                ],
            },
        },
        {"type": "model.call_finished", "data": {"turnId": "1", "outcome": "success"}},
        {"type": "assistant.message", "data": {"content": "Done", "outputTokens": 60, "toolRequests": []}},
        {
            "type": "session.usage_checkpoint",
            "data": {
                "totalPremiumRequests": 1,
                "promptCacheBreakState": [
                    {
                        "models": {"gemini-4-neon": {"model_call_id": "c2", "prompt_tokens": 1500, "cache_read": 900, "cache_write": 0}},
                        "prefixes": {"p": {"semantic_inputs": {"customInstructions": "hash-orig"}}},
                    }
                ],
            },
        },
        {"type": "result", "exitCode": 0, "usage": {"premiumRequests": 1, "totalApiDurationMs": 3200, "sessionDurationMs": 5400}},
    ]
    raw = "\n".join(json.dumps(e) for e in events)

    parsed = parse_copilot_jsonl(raw)

    assert parsed["selected_model"] == "gemini-4-neon"
    assert parsed["api_calls"] == 2
    assert parsed["tool_calls"] == 2
    assert parsed["prompt_tokens"] == 2500
    assert parsed["cache_read_tokens"] == 1100
    assert parsed["output_tokens"] == 100
    assert parsed["premium_requests"] == 1
    assert parsed["exit_code"] == 0
    assert parsed["custom_instructions_hashes"] == ["hash-orig"]
    assert parsed["final_message"] == "Done"


def test_audit_copilot_telemetry_non_builtin_skill_fails_gate() -> None:
    """Any user or project skill loaded during a run invalidates the isolation gate."""
    telemetry = {
        "selected_model": "gemini-4-neon",
        "skills_loaded": [{"name": "personal-skill", "source": "user"}],
        "mcp_servers": [{"name": "github-mcp-server", "status": "disabled"}],
    }

    problems = audit_copilot_telemetry(telemetry, expected_model="gemini-4-neon", arm=ARM_CLEANED)

    assert len(problems) == 1
    assert "personal-skill" in problems[0]


def test_audit_copilot_telemetry_clean_run_passes_gate() -> None:
    """A run with expected model, builtin-only skills, and disabled MCPs passes."""
    telemetry = {
        "selected_model": "gemini-4-neon",
        "skills_loaded": [{"name": "pr-stack", "source": "builtin"}],
        "mcp_servers": [{"name": "github-mcp-server", "status": "disabled"}],
    }

    assert audit_copilot_telemetry(telemetry, expected_model="gemini-4-neon", arm=ARM_ORIGINAL) == []


def test_audit_cross_arm_instructions_same_hash_as_none_fails_gate() -> None:
    """Identical customInstructions hashes between original and none arms fail parity."""
    task_telemetries = {
        ARM_ORIGINAL: {"custom_instructions_hashes": ["same-hash"]},
        ARM_NONE: {"custom_instructions_hashes": ["same-hash"]},
    }

    problems = audit_cross_arm_instructions(task_telemetries)

    assert len(problems) == 1
    assert "identical customInstructions" in problems[0]


def test_capture_git_diff_excludes_agents_md_when_requested() -> None:
    """Patch capture stages untracked files and excludes AGENTS.md by default."""
    mock_session = Mock(spec=ContainerSession)
    mock_session.execute.side_effect = [
        {"returncode": 0, "output": ""},
        {"returncode": 0, "output": "diff --git a/app.py b/app.py\n"},
    ]

    diff = capture_git_diff(mock_session, exclude_agents_md=True)

    assert diff == "diff --git a/app.py b/app.py\n"
    assert mock_session.execute.call_args_list[0].args == ("git add -N .",)
    assert "':!AGENTS.md'" in mock_session.execute.call_args_list[1].args[0]
