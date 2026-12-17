"""Unit tests for the containerized Copilot CLI runner and isolation gates."""

import json
from unittest.mock import Mock

import pytest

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
from experiment.copilot_judge import assert_cross_family, build_judge_prompt, parse_judge_json
from experiment.copilot_pilot import _build_setup_script, _eval_image_tag, _join_shell_commands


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


def test_build_copilot_exec_command_single_turn_omits_autopilot_flags() -> None:
    """Single-turn judge invocations omit --autopilot and --max-autopilot-continues."""
    cmd = build_copilot_exec_command(
        container_id="cid123",
        prompt="Grade patch",
        model="claude-sonnet-5",
        reasoning_effort="medium",
        max_continues=1,
        autopilot=False,
    )

    assert "--autopilot" not in cmd
    assert "--max-autopilot-continues" not in cmd


def test_assert_cross_family_same_family_raises_error() -> None:
    """Cross-family guard rejects judging a Gemini solver with a Gemini judge."""
    assert_cross_family("gemini-4-neon", "claude-sonnet-5")
    with pytest.raises(ValueError, match="shares family"):
        assert_cross_family("gemini-4-neon", "gemini-4-carbon")


def test_parse_judge_json_fenced_response_computes_compliance_rate() -> None:
    """Judge parser reads fenced JSON, validates violation quotes, and calculates compliance."""
    reply = (
        "```json\n"
        '{"rules_checked": 4, "compliant": 2, "violated": 1, "not_applicable": 1, '
        '"violations": [{"rule_quote": "Use specific types", "diff_quote": "+def f(x: list):", '
        '"reason": "Used bare list instead of List[str]."}]}\n'
        "```"
    )

    verdict = parse_judge_json(reply)

    assert verdict["violated"] == 1
    assert verdict["compliance_rate"] == 0.6667
    assert verdict["violations"][0]["diff_quote"] == "+def f(x: list):"


def test_parse_judge_json_missing_evidence_quotes_raises_error() -> None:
    """Violations without both rule_quote and diff_quote are rejected."""
    reply = (
        '{"rules_checked": 1, "compliant": 0, "violated": 1, "not_applicable": 0, '
        '"violations": [{"rule_quote": "No print", "diff_quote": "", "reason": "bad"}]}'
    )

    with pytest.raises(ValueError, match="diff_quote"):
        parse_judge_json(reply)


def test_build_judge_prompt_includes_rules_and_patch_without_arm_labels() -> None:
    """Blinded judge prompt contains rules and patch text and no arm identifiers."""
    prompt = build_judge_prompt("Always add type hints.", "+def add(a: int, b: int) -> int:")

    assert "Always add type hints." in prompt
    assert "+def add(a: int, b: int) -> int:" in prompt
    assert ARM_ORIGINAL not in prompt
    assert ARM_CLEANED not in prompt


def test_eval_image_tag_normalizes_instance_id_and_truncates_sha() -> None:
    """Cached evaluation image tag is lowercase Docker-safe with a 12-char commit tag."""
    tag = _eval_image_tag("GetZep_Graphiti-843", "1abb4b0fa316abcdef9999")
    assert tag == "sth-eval-getzep_graphiti-843:1abb4b0fa316"


def test_build_setup_script_with_proxy_uses_shim_and_uv() -> None:
    """Custom PyPI index rewrites pip upgrade/install commands to uv via the metadata shim."""
    script = _build_setup_script(
        ["python3 -m venv .venv", "source .venv/bin/activate", "pip install --upgrade pip", "pip install -e .[dev]"],
        pip_index_url="https://proxy.example/pypi/simple/",
    )
    assert "export PIP_INDEX_URL=https://proxy.example/pypi/simple/;" in script
    assert "pip install --quiet uv" in script
    assert "uv pip install -e .[dev]" in script
    assert "UV_DEFAULT_INDEX=http://127.0.0.1:" in script


def test_build_setup_script_uv_sync_exports_frozen_lock_via_shim() -> None:
    """Custom PyPI index rewrites uv sync to uv export --frozen + uv pip install."""
    script = _build_setup_script(["uv sync"], pip_index_url="https://proxy.example/pypi/simple/")
    assert 'export PATH="/root/.local/bin:$PATH"' in script
    assert "uv export --frozen --no-hashes --no-emit-project --all-groups -o /tmp/req.txt" in script
    assert "uv pip install --python .venv/bin/python --no-deps -e ." in script


def test_join_shell_commands_activate_venv_exports_uv_offline_flags() -> None:
    """Offline evaluation shell script exports PATH and UV_OFFLINE/UV_NO_SYNC."""
    script = _join_shell_commands(["uv run python run_pr_tests.py"], activate_venv=True)
    assert 'export PATH="/root/.local/bin:$PATH"' in script
    assert "unset UV_PROJECT_ENVIRONMENT" in script
    assert "export UV_OFFLINE=1 UV_NO_SYNC=1" in script


def test_build_copilot_exec_command_prompt_file_keeps_windows_argv_short() -> None:
    """Passing prompt_file reads the prompt inside Linux instead of embedding huge text in argv."""
    huge_prompt = "x" * 50000
    cmd = build_copilot_exec_command(
        container_id="cid123",
        prompt=huge_prompt,
        model="claude-sonnet-5",
        reasoning_effort="medium",
        max_continues=1,
        autopilot=False,
        prompt_file="/tmp/sth-prompt.txt",
    )
    assert huge_prompt not in " ".join(cmd)
    assert "/tmp/sth-prompt.txt" in " ".join(cmd)


def test_update_preds_concurrent_writes_preserve_all_tasks(tmp_path: Path) -> None:
    """Concurrent _update_preds calls under _FILE_LOCK keep every task entry intact."""
    from concurrent.futures import ThreadPoolExecutor
    from experiment.copilot_pilot import _update_preds

    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(_update_preds, tmp_path, f"task-{i}", "gemini-4-neon", f"diff-{i}") for i in range(12)]
        for fut in futures:
            fut.result()

    saved = json.loads((tmp_path / "preds.json").read_text(encoding="utf-8"))
    assert len(saved) == 12
    assert all(saved[f"task-{i}"]["model_patch"] == f"diff-{i}" for i in range(12))





