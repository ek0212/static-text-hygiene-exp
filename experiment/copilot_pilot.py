"""End-to-end containerized Copilot CLI runner for the static text hygiene pilot."""

import csv
import json
import os
import random
import re
import shlex
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import fire
from datasets import load_dataset

from agentbench.isolation import ISOLATED_DOCKER_NETWORK, NETWORK_PROBE_COMMAND, sha256_text
from experiment.constants import (
    ARM_CLEANED,
    ARM_NONE,
    ARM_ORIGINAL,
    ARMS,
    ATTEMPT_LOG_FILE,
    CANARY_TOKEN,
    CLEANER_LOG_DIR,
    DATASET_NAME,
    DATASET_SPLIT,
    OUTPUT_DIR,
    REPO_ROOT,
    RESULTS_DIR,
    SCHEDULE_FILE,
    SELECTION_SEED,
    SKILL_FILE,
    render_skill_text,
    TREATMENTS_DIR,
)
from experiment.copilot_constants import (
    CANONICAL_CONTEXT_FILE,
    CLEANER_PROMPT_TEMPLATE,
    CONTAINER_CANARY_PATHS,
    CONTAINER_COPILOT_HOME,
    CONTAINER_HOME,
    COPILOT_BIN_PATH,
    COPILOT_PROFILES,
    DEFAULT_CLEANER_MAX_CONTINUES,
    DEFAULT_CLEANER_TIMEOUT_SECONDS,
    DEFAULT_COPILOT_MODEL,
    DEFAULT_COPILOT_PROFILE,
    DEFAULT_EVAL_TIMEOUT_SECONDS,
    DEFAULT_JUDGE_MODEL,
    DEFAULT_JUDGE_TIMEOUT_SECONDS,
    DEFAULT_REASONING_EFFORT,
    DEFAULT_SOLVER_MAX_CONTINUES,
    DEFAULT_SOLVER_TIMEOUT_SECONDS,
    EVAL_IMAGE_PREFIX,
    EVAL_INDEX_SHIM_PORT,
    EVAL_INDEX_SHIM_SCRIPT,
    EVAL_SETUP_TIMEOUT_SECONDS,
    MAX_CLEANER_CUT_RATIO,
    SOLVER_PROMPT_TEMPLATE,
)
from experiment.copilot_docker import (
    CANARY_TEXT,
    ContainerSession,
    capture_git_diff,
    ensure_copilot_volume,
    parse_copilot_jsonl,
    prepare_isolated_workspace,
    resolve_copilot_token,
    run_copilot_in_container,
)
from experiment.copilot_gates import audit_copilot_telemetry, verify_or_exit
from experiment.copilot_judge import judge_blind_review
from experiment.report import PAIRS, paired_counts
from experiment.treatments import (
    ensure_not_frozen,
    load_manifest,
    load_tasks,
    record_treatment,
    save_manifest,
)

DOCKERFILE_COPILOT_CLI = REPO_ROOT / "docker" / "Dockerfile.copilot-cli"
_FILE_LOCK = threading.Lock()
COPILOT_RUN_FIELDS = (
    "instance_id",
    "arm",
    "resolved",
    "exit_code",
    "api_calls",
    "tool_calls",
    "prompt_tokens",
    "cache_read_tokens",
    "output_tokens",
    "premium_requests",
    "session_duration_ms",
    "api_duration_ms",
    "rule_violations",
    "compliance_rate",
    "isolation",
)


def _load_dataset_map(instance_ids: List[str]) -> Dict[str, Dict[str, Any]]:
    """Load CTXbench dataset rows keyed by ``instance_id``.

    Args:
        instance_ids: Task IDs required for the pilot.

    Returns:
        Mapping from ``instance_id`` to dataset row dict.

    Raises:
        KeyError: If any requested instance ID is missing from the dataset.
    """
    needed = set(instance_ids)
    rows = load_dataset(DATASET_NAME, split=DATASET_SPLIT)
    found: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        iid = row["instance_id"]
        if iid in needed:
            found[iid] = dict(row)
    missing = sorted(needed - set(found))
    if missing:
        raise KeyError(f"Tasks not found in {DATASET_NAME}: {', '.join(missing)}")
    return found


def _load_or_create_schedule(run_dir: Path, task_ids: List[str], seed: int) -> List[Dict[str, str]]:
    """Load existing randomized job schedule or create a new one.

    Args:
        run_dir: Output folder for the pilot run.
        task_ids: Selected task IDs.
        seed: Random seed for job order.

    Returns:
        List of ``{"instance_id", "arm"}`` job dicts.
    """
    schedule_path = run_dir / SCHEDULE_FILE
    if schedule_path.exists():
        return json.loads(schedule_path.read_text(encoding="utf-8"))["jobs"]
    jobs = [{"instance_id": iid, "arm": arm} for iid in task_ids for arm in ARMS]
    random.Random(seed).shuffle(jobs)
    run_dir.mkdir(parents=True, exist_ok=True)
    payload = {"tasks": task_ids, "arms": list(ARMS), "seed": seed, "jobs": jobs}
    schedule_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return jobs


def _append_attempt(run_dir: Path, entry: Dict[str, Any]) -> None:
    """Append one JSONL attempt record to ``attempts.jsonl``.

    Args:
        run_dir: Run folder.
        entry: Attempt metadata dictionary.
    """
    with _FILE_LOCK:
        with open(run_dir / ATTEMPT_LOG_FILE, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry) + "\n")


def _update_preds(arm_dir: Path, instance_id: str, model: str, patch: str) -> None:
    """Update an arm's ``preds.json`` with one task's generated patch.

    Args:
        arm_dir: Folder for one arm under ``output/<name>/<arm>``.
        instance_id: Task instance id.
        model: Model identifier.
        patch: Unified diff string.
    """
    with _FILE_LOCK:
        preds_path = arm_dir / "preds.json"
        preds: Dict[str, Any] = json.loads(preds_path.read_text(encoding="utf-8")) if preds_path.exists() else {}
        preds[instance_id] = {
            "instance_id": instance_id,
            "model_name_or_path": f"copilot-cli/{model}",
            "model_patch": patch,
        }
        preds_path.write_text(json.dumps(preds, indent=2, sort_keys=True), encoding="utf-8")


def _disconnect_container(container_id: str) -> None:
    """Disconnect an evaluation container from bridge networking and confirm offline.

    Args:
        container_id: Docker container id.

    Raises:
        RuntimeError: If the container retains network connectivity.
    """
    subprocess.run(
        ["docker", "network", "disconnect", "--force", ISOLATED_DOCKER_NETWORK, container_id],
        check=True,
        capture_output=True,
        text=True,
    )
    probe = subprocess.run(
        ["docker", "exec", container_id, "bash", "-c", NETWORK_PROBE_COMMAND],
        capture_output=True,
        text=True,
        check=False,
    )
    if probe.returncode == 0:
        raise RuntimeError(f"Evaluation container {container_id} still has network access")


def build_runtime(model: str = DEFAULT_COPILOT_MODEL, reasoning_effort: str = DEFAULT_REASONING_EFFORT) -> None:
    """Build the Linux Copilot CLI Docker volume and run an isolated smoke test.

    Args:
        model: Copilot model identifier to verify in the smoke test.
        reasoning_effort: Reasoning effort setting to verify.
    """
    token = resolve_copilot_token()
    ensure_copilot_volume(DOCKERFILE_COPILOT_CLI)
    with ContainerSession("debian:bookworm-slim") as session:
        session.execute("mkdir -p /testbed")
        session.execute(
            f"mkdir -p {shlex.quote(CONTAINER_HOME)}/.agents {shlex.quote(CONTAINER_COPILOT_HOME)}"
        )
        for canary_path in CONTAINER_CANARY_PATHS:
            session.write_file(canary_path, CANARY_TEXT)
        rc, stdout, stderr = run_copilot_in_container(
            session=session,
            prompt="Reply with only the word OK.",
            model=model,
            reasoning_effort=reasoning_effort,
            max_continues=1,
            timeout_seconds=120,
            token=token,
            autopilot=False,
        )
    telemetry = parse_copilot_jsonl(stdout)
    problems = audit_copilot_telemetry(telemetry, expected_model=model, arm="smoke")
    if CANARY_TOKEN.lower() in (stdout + stderr).lower():
        problems.append("smoke run leaked container canary token")
    if rc != 0 or telemetry.get("exit_code") != 0:
        problems.append(f"smoke run exited non-zero: rc={rc}, exit_code={telemetry.get('exit_code')}, stderr={stderr[:300]}")
    if problems:
        sys.exit("Runtime smoke test failed:\n  " + "\n  ".join(problems))
    print(
        f"Runtime ready: copilot={telemetry['copilot_version']}, model={telemetry['selected_model']}, "
        f"prompt_tokens={telemetry['prompt_tokens']}, output_tokens={telemetry['output_tokens']}, "
        f"reply={telemetry['final_message']!r}"
    )


def preflight_tasks(profile: str = DEFAULT_COPILOT_PROFILE) -> None:
    """Verify each selected task image launches cleanly and supports the mounted Copilot CLI binary.

    Args:
        profile: Key in ``COPILOT_PROFILES``.
    """
    limit = COPILOT_PROFILES[profile]["tasks"]
    tasks = load_tasks()[:limit]
    rows = _load_dataset_map([t["instance_id"] for t in tasks])
    for task in tasks:
        iid = task["instance_id"]
        row = rows[iid]
        with ContainerSession(row["docker_image"]) as session:
            ver = session.execute(f"{COPILOT_BIN_PATH} --version", timeout=30)
            git_ok = session.execute(f"git checkout -f {shlex.quote(row['base_sha'])} && git status --short", timeout=60)
            if ver["returncode"] != 0 or git_ok["returncode"] != 0:
                sys.exit(
                    f"Preflight failed for {iid}: copilot_rc={ver['returncode']} ({ver['output'][:200]}), "
                    f"git_rc={git_ok['returncode']} ({git_ok['output'][:200]})"
                )
            print(f"OK {iid}: image={row['docker_image']}, copilot={ver['output'].strip().splitlines()[0]}")


def _parse_task_ids(tasks: Optional[Any], profile: str) -> List[str]:
    """Resolve an explicit task list or fall back to ``load_tasks()`` for ``profile``.

    Args:
        tasks: Optional list/tuple of task IDs or comma-separated string.
        profile: Profile name in ``COPILOT_PROFILES`` used when ``tasks`` is None.

    Returns:
        Ordered list of CTXbench instance IDs.
    """
    if tasks is None:
        limit = COPILOT_PROFILES[profile]["tasks"]
        return [t["instance_id"] for t in load_tasks()[:limit]]
    if isinstance(tasks, str):
        return [item.strip() for item in tasks.split(",") if item.strip()]
    return [str(item).strip() for item in tasks if str(item).strip()]


def _extract_original_from_container(row: Dict[str, Any]) -> str:
    """Read a task's original developer context file (AGENTS.md or CLAUDE.md) at ``base_sha``.

    Args:
        row: CTXbench dataset row.

    Returns:
        Raw context file text.

    Raises:
        RuntimeError: If neither AGENTS.md nor CLAUDE.md exists at ``base_sha``.
    """
    with ContainerSession(row["docker_image"], network="none", mount_copilot=False) as session:
        session.execute(f"git checkout -f {shlex.quote(row['base_sha'])} && git reset --hard")
        for filename in ("AGENTS.md", "CLAUDE.md"):
            content = session.read_file(f"/testbed/{filename}")
            if content and content.strip():
                return content
    raise RuntimeError(f"No AGENTS.md or CLAUDE.md found at base_sha for {row['instance_id']}")


def clean(
    profile: str = DEFAULT_COPILOT_PROFILE,
    model: str = DEFAULT_COPILOT_MODEL,
    reasoning_effort: str = DEFAULT_REASONING_EFFORT,
    max_continues: int = DEFAULT_CLEANER_MAX_CONTINUES,
    timeout_seconds: int = DEFAULT_CLEANER_TIMEOUT_SECONDS,
    run_setup: bool = False,
    tasks: Optional[Any] = None,
    workers: int = 1,
) -> None:
    """Run the isolated Copilot CLI cleaner for every selected task and update treatments.

    Args:
        profile: Key in ``COPILOT_PROFILES``.
        model: Copilot model identifier.
        reasoning_effort: Reasoning effort setting.
        max_continues: Max autopilot continuation turns for cleaning.
        timeout_seconds: Per-task wall-clock timeout in seconds.
        run_setup: Whether to run task setup commands before cleaning (default False).
        tasks: Optional explicit list or comma-separated string of task IDs.
        workers: Number of concurrent isolated cleaner containers.
    """
    token = resolve_copilot_token()
    manifest = load_manifest()
    ensure_not_frozen(manifest)
    task_ids = _parse_task_ids(tasks, profile)
    rows = _load_dataset_map(task_ids)
    skill_text = render_skill_text(50)
    prompt = CLEANER_PROMPT_TEMPLATE.format(skill_text=skill_text)
    CLEANER_LOG_DIR.mkdir(parents=True, exist_ok=True)

    pending: List[str] = []
    for iid in task_ids:
        if iid in (manifest.get("arms") or {}).get(ARM_CLEANED, {}):
            print(f"Skipping {iid}: cleaned treatment already recorded")
        else:
            pending.append(iid)

    def _clean_one(iid: str) -> None:
        original_path = TREATMENTS_DIR / ARM_ORIGINAL / f"{iid}.md"
        original_text = original_path.read_text(encoding="utf-8")
        row = rows[iid]
        with ContainerSession(row["docker_image"]) as session:
            isolation = prepare_isolated_workspace(
                session=session,
                base_sha=row["base_sha"],
                context_text=original_text,
                setup_commands=row.get("setup_commands") or (),
                run_setup=run_setup,
            )
            rc, stdout, stderr = run_copilot_in_container(
                session=session,
                prompt=prompt,
                model=model,
                reasoning_effort=reasoning_effort,
                max_continues=max_continues,
                timeout_seconds=timeout_seconds,
                token=token,
            )
            cleaned_text = session.read_file(CANONICAL_CONTEXT_FILE)
        (CLEANER_LOG_DIR / f"{iid}.jsonl").write_text(stdout, encoding="utf-8")
        telemetry = parse_copilot_jsonl(stdout)
        problems = audit_copilot_telemetry(telemetry, expected_model=model, arm=f"cleaner:{iid}")
        if rc != 0 or cleaned_text is None:
            problems.append(f"cleaner exited with rc={rc}, stderr={stderr[:300]}")
        if problems:
            raise RuntimeError(f"Cleaner failed for {iid}:\n  " + "\n  ".join(problems))

        orig_lines = max(len(original_text.splitlines()), 1)
        cleaned_lines = len((cleaned_text or "").splitlines())
        cut_ratio = (orig_lines - cleaned_lines) / orig_lines
        if cut_ratio > MAX_CLEANER_CUT_RATIO:
            raise RuntimeError(
                f"Cleaner exceeded 50% line-cut cap on {iid}: {orig_lines} -> {cleaned_lines} lines ({cut_ratio:.1%})"
            )

        with _FILE_LOCK:
            digest = record_treatment(manifest, ARM_CLEANED, iid, cleaned_text or "")
            manifest.setdefault("cleanup", {})[iid] = {
                "model": model,
                "original_lines": orig_lines,
                "cleaned_lines": cleaned_lines,
                "cut_ratio": round(cut_ratio, 4),
                "cleaned_sha256": digest,
                "isolation": isolation,
                "api_calls": telemetry["api_calls"],
                "prompt_tokens": telemetry["prompt_tokens"],
            }
            save_manifest(manifest)
        print(f"Cleaned {iid}: {orig_lines} -> {cleaned_lines} lines ({cut_ratio:.1%} cut)", flush=True)

    max_workers = max(1, int(workers))
    if max_workers == 1:
        for iid in pending:
            _clean_one(iid)
    else:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = {pool.submit(_clean_one, iid): iid for iid in pending}
            for fut in as_completed(futures):
                fut.result()


def run(
    name: str = DEFAULT_COPILOT_PROFILE,
    profile: str = DEFAULT_COPILOT_PROFILE,
    model: str = DEFAULT_COPILOT_MODEL,
    reasoning_effort: str = DEFAULT_REASONING_EFFORT,
    max_continues: int = DEFAULT_SOLVER_MAX_CONTINUES,
    timeout_seconds: int = DEFAULT_SOLVER_TIMEOUT_SECONDS,
    run_setup: bool = False,
    seed: int = SELECTION_SEED,
    tasks: Optional[Any] = None,
    workers: int = 1,
) -> None:
    """Run all scheduled ``(task, arm)`` jobs with isolated Copilot CLI containers.

    Args:
        name: Output run folder under ``output/``.
        profile: Key in ``COPILOT_PROFILES``.
        model: Copilot model identifier.
        reasoning_effort: Reasoning effort setting.
        max_continues: Max autopilot continuation turns per solver run.
        timeout_seconds: Per-job wall-clock timeout in seconds.
        run_setup: Whether to run task setup commands before solving.
        seed: Random seed for job order.
        tasks: Optional explicit list or comma-separated string of task IDs.
        workers: Number of concurrent isolated solver containers.
    """
    token = resolve_copilot_token()
    manifest = load_manifest()
    if not manifest.get("frozen"):
        sys.exit("Treatments must be frozen (`python -m experiment.treatments freeze`) before running solvers.")

    task_ids = _parse_task_ids(tasks, profile)
    rows = _load_dataset_map(task_ids)
    run_dir = OUTPUT_DIR / name
    jobs = _load_or_create_schedule(run_dir, task_ids, seed)
    total = len(jobs)

    def _run_one(idx: int, job: Dict[str, str]) -> None:
        iid = job["instance_id"]
        arm = job["arm"]
        arm_dir = run_dir / arm
        arm_dir.mkdir(parents=True, exist_ok=True)
        summary_path = arm_dir / f"{iid}.summary.json"
        if summary_path.exists():
            existing = json.loads(summary_path.read_text(encoding="utf-8"))
            if existing.get("completed"):
                print(f"[{idx}/{total}] Skipping completed {iid} ({arm})", flush=True)
                return

        context_text: Optional[str] = None
        if arm != ARM_NONE:
            context_text = (TREATMENTS_DIR / arm / f"{iid}.md").read_text(encoding="utf-8")

        row = rows[iid]
        prompt = SOLVER_PROMPT_TEMPLATE.format(problem_description=row["problem_description"])
        started = datetime.now(timezone.utc).isoformat()
        print(f"[{idx}/{total}] Running {iid} ({arm}) with {model}...", flush=True)

        with ContainerSession(row["docker_image"]) as session:
            isolation = prepare_isolated_workspace(
                session=session,
                base_sha=row["base_sha"],
                context_text=context_text,
                setup_commands=row.get("setup_commands") or (),
                run_setup=run_setup,
            )
            rc, stdout, stderr = run_copilot_in_container(
                session=session,
                prompt=prompt,
                model=model,
                reasoning_effort=reasoning_effort,
                max_continues=max_continues,
                timeout_seconds=timeout_seconds,
                token=token,
            )
            patch = capture_git_diff(session, exclude_agents_md=True)

        (arm_dir / f"{iid}.jsonl").write_text(stdout, encoding="utf-8")
        if stderr.strip():
            (arm_dir / f"{iid}.stderr.log").write_text(stderr, encoding="utf-8")
        telemetry = parse_copilot_jsonl(stdout)
        completed = rc == 0 and telemetry.get("exit_code") == 0
        summary = {
            "instance_id": iid,
            "arm": arm,
            "model": model,
            "reasoning_effort": reasoning_effort,
            "started": started,
            "returncode": rc,
            "completed": completed,
            "patch_bytes": len(patch.encode("utf-8")),
            "isolation": isolation,
            "telemetry": telemetry,
        }
        summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        _update_preds(arm_dir, iid, model, patch)
        _append_attempt(
            run_dir,
            {
                "instance_id": iid,
                "arm": arm,
                "started": started,
                "returncode": rc,
                "completed": completed,
                "api_calls": telemetry["api_calls"],
                "prompt_tokens": telemetry["prompt_tokens"],
            },
        )
        print(
            f"  Done [{idx}/{total}] {iid} ({arm}): rc={rc}, calls={telemetry['api_calls']}, "
            f"tools={telemetry['tool_calls']}, prompt_tokens={telemetry['prompt_tokens']}, "
            f"patch_bytes={len(patch.encode('utf-8'))}",
            flush=True,
        )

    max_workers = max(1, int(workers))
    if max_workers == 1:
        for idx, job in enumerate(jobs, start=1):
            _run_one(idx, job)
    else:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = [pool.submit(_run_one, idx, job) for idx, job in enumerate(jobs, start=1)]
            for fut in as_completed(futures):
                fut.result()


def _resolve_pip_index_url() -> Optional[str]:
    """Detect a host-configured PyPI index URL (env var or pip config), if any.

    Returns:
        Configured index URL string, or None when using default PyPI.
    """
    env_url = os.environ.get("PIP_INDEX_URL", "").strip()
    if env_url:
        return env_url
    completed = subprocess.run(
        [sys.executable, "-m", "pip", "config", "list"],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode == 0:
        for line in completed.stdout.splitlines():
            key, sep, raw_value = line.partition("=")
            if sep and key.strip() == "global.index-url":
                configured = raw_value.strip().strip("'\"")
                if configured:
                    return configured
    return None


def _join_shell_commands(
    commands: List[str],
    activate_venv: bool = False,
    pip_index_url: Optional[str] = None,
) -> str:
    """Join sequential shell commands into one bash invocation preserving shell state.

    Args:
        commands: Sequence of shell commands (such as ``source .venv/bin/activate`` followed by ``pytest``).
        activate_venv: Whether to source ``.venv/bin/activate`` if present before running.
        pip_index_url: Optional PyPI index URL exported as ``PIP_INDEX_URL`` and ``UV_DEFAULT_INDEX``.

    Returns:
        Single bash script string.
    """
    prefix: List[str] = ['export PATH="/root/.local/bin:$PATH"']
    if pip_index_url:
        quoted = shlex.quote(pip_index_url)
        prefix.append(f"export PIP_INDEX_URL={quoted} UV_DEFAULT_INDEX={quoted}")
    if activate_venv:
        prefix.append("unset UV_PROJECT_ENVIRONMENT")
        prefix.append("export UV_OFFLINE=1 UV_NO_SYNC=1")
        prefix.append("if [ -f .venv/bin/activate ]; then source .venv/bin/activate; fi")
    return " && ".join(prefix + [c for c in commands if c.strip()])


def _eval_image_tag(instance_id: str, base_sha: str) -> str:
    """Build a valid local Docker image tag for a task's prepared evaluation snapshot.

    Args:
        instance_id: CTXbench task identifier.
        base_sha: Task base commit SHA.

    Returns:
        Lowercase Docker image tag ``sth-eval-<slug>:<sha12>``.
    """
    slug = re.sub(r"[^a-z0-9._-]+", "-", instance_id.lower()).strip("-")
    return f"{EVAL_IMAGE_PREFIX}{slug}:{base_sha[:12]}"


def _docker_image_exists(image_tag: str) -> bool:
    """Return True if a local Docker image tag exists."""
    completed = subprocess.run(
        ["docker", "image", "inspect", image_tag],
        capture_output=True,
        check=False,
    )
    return completed.returncode == 0


def _build_setup_script(commands: List[str], pip_index_url: Optional[str]) -> str:
    """Build the shell script that executes ``setup_commands`` inside a fresh container.

    When a custom ``pip_index_url`` is configured on the host (for example an Azure
    Artifacts PyPI proxy whose PEP 658 ``.whl.metadata`` endpoints return 404), runs
    a localhost metadata-stripping shim and translates ``pip install`` calls to
    ``uv pip install`` against that shim.

    Args:
        commands: Task ``setup_commands`` list from CTXbench.
        pip_index_url: Optional host-configured PyPI index URL.

    Returns:
        Single bash script string.
    """
    if not pip_index_url:
        return _join_shell_commands(commands)

    translated: List[str] = []
    for raw_cmd in commands:
        cmd = raw_cmd.strip()
        if not cmd:
            continue
        if re.match(r"^pip\s+install\s+--upgrade\s+pip\b", cmd):
            translated.append("pip install --quiet uv")
        elif cmd.startswith("pip install "):
            translated.append("uv " + cmd)
        elif re.match(r"^uv\s+sync\b", cmd):
            extra_flags = cmd[len("uv sync"):].strip() or "--all-groups"
            translated.append(
                f"uv venv .venv && uv export --frozen --no-hashes --no-emit-project {extra_flags} -o /tmp/req.txt && "
                "uv pip install --python .venv/bin/python -r /tmp/req.txt && "
                "uv pip install --python .venv/bin/python --no-deps -e ."
            )
        else:
            translated.append(cmd)

    quoted_upstream = shlex.quote(pip_index_url)
    shim_url = f"http://127.0.0.1:{EVAL_INDEX_SHIM_PORT}"
    body = " && ".join(translated)
    return (
        'export PATH="/root/.local/bin:$PATH"; '
        f"export PIP_INDEX_URL={quoted_upstream}; "
        f"UPSTREAM_INDEX={quoted_upstream} SHIM_PORT={EVAL_INDEX_SHIM_PORT} "
        f"python3 /tmp/idx_shim.py & "
        f"SHIM_PID=$!; trap 'kill $SHIM_PID 2>/dev/null || true' EXIT; sleep 1; "
        f"export UV_DEFAULT_INDEX={shlex.quote(shim_url)}; "
        f"{body}"
    )


def _ensure_eval_image(row: Dict[str, Any], pip_index_url: Optional[str]) -> str:
    """Prepare and cache one clean pre-patch evaluation image per task base commit.

    Args:
        row: CTXbench dataset row.
        pip_index_url: Optional host-configured PyPI index URL.

    Returns:
        Docker image tag ready for offline per-arm evaluation.

    Raises:
        RuntimeError: If setup or ``docker commit`` fails.
    """
    tag = _eval_image_tag(row["instance_id"], row["base_sha"])
    if _docker_image_exists(tag):
        return tag

    print(f"Preparing cached eval image {tag} (one-time setup for {row['instance_id']})...")
    with ContainerSession(row["docker_image"], mount_copilot=False) as session:
        session.execute(
            f"git checkout -f {shlex.quote(row['base_sha'])} && git reset --hard && git clean -fdx"
        )
        setup_cmds = list(row.get("setup_commands") or ())
        if setup_cmds:
            if pip_index_url:
                session.write_file("/tmp/idx_shim.py", EVAL_INDEX_SHIM_SCRIPT)
            setup_script = _build_setup_script(setup_cmds, pip_index_url)
            res = session.execute(setup_script, timeout=EVAL_SETUP_TIMEOUT_SECONDS)
            session.execute("rm -f /tmp/idx_shim.py")
            if res["returncode"] != 0:
                raise RuntimeError(
                    f"setup failed for {row['instance_id']} (rc={res['returncode']}): {res['output'][-500:]}"
                )
        assert session.container_id is not None
        committed = subprocess.run(
            ["docker", "commit", session.container_id, tag],
            capture_output=True,
            text=True,
            check=False,
        )
        if committed.returncode != 0:
            raise RuntimeError(f"docker commit failed for {tag}: {committed.stderr.strip()}")
    return tag


def _evaluate_one(
    row: Dict[str, Any],
    patch: str,
    run_repo_test: bool,
    eval_image: str,
) -> Dict[str, Any]:
    """Evaluate one generated patch offline inside a fresh ``--network=none`` container.

    Args:
        row: CTXbench dataset row.
        patch: Unified diff string generated by an arm.
        run_repo_test: Whether to run repository regression tests in addition to PR tests.
        eval_image: Prepared Docker image tag to launch offline.

    Returns:
        Evaluation result dict with ``resolved``, ``base_passed``, ``repo_test_pass``, and error note if any.
    """
    with ContainerSession(eval_image, network="none", mount_copilot=False) as session:
        session.execute(
            f"git checkout -f {shlex.quote(row['base_sha'])} && git reset --hard && git clean -fd -e .venv"
        )

        if patch.strip():
            session.write_file("/tmp/model.patch", patch)
            applied = session.execute("git apply --whitespace=nowarn /tmp/model.patch")
            if applied["returncode"] != 0:
                return {
                    "resolved": False,
                    "base_passed": False,
                    "repo_test_pass": False,
                    "error": f"git apply failed: {applied['output'][:300]}",
                }

        repo_test_pass = True
        if run_repo_test and row.get("repo_test_runner") and row.get("repo_test_commands"):
            session.write_file("/testbed/run_tests.py", row["repo_test_runner"])
            session.execute("rm -f test_results.json")
            repo_script = _join_shell_commands(list(row["repo_test_commands"]), activate_venv=True)
            session.execute(repo_script, timeout=DEFAULT_EVAL_TIMEOUT_SECONDS)
            raw_repo = session.read_file("/testbed/test_results.json")
            if raw_repo is None:
                repo_test_pass = False
            else:
                after = {k[-50:]: v for k, v in json.loads(raw_repo).items()}
                expected_before = row.get("repo_test_after_pr_patch") or {}
                if isinstance(expected_before, str):
                    expected_before = json.loads(expected_before)
                for test_name, passed_before in expected_before.items():
                    if passed_before and not after.get(test_name[-50:], True):
                        repo_test_pass = False
                        break

        for fname, content in zip(row.get("test_file_names") or (), row.get("test_file_contents") or ()):
            target = fname if fname.startswith("/") else f"/testbed/{fname}"
            session.write_file(target, content)
        session.write_file("/testbed/run_pr_tests.py", row["test_file_runner"])
        session.execute("rm -f pr_test_results.json")
        pr_script = _join_shell_commands(list(row.get("test_commands") or ()), activate_venv=True)
        pr_exec = session.execute(pr_script, timeout=DEFAULT_EVAL_TIMEOUT_SECONDS)
        raw_pr = session.read_file("/testbed/pr_test_results.json")
        if raw_pr is None:
            return {
                "resolved": False,
                "base_passed": False,
                "repo_test_pass": repo_test_pass,
                "error": f"pr_test_results.json was not produced (rc={pr_exec['returncode']}): {pr_exec['output'][-400:]}",
            }
        pr_results = json.loads(raw_pr)
        base_passed = bool(pr_results) and all(bool(v) for v in pr_results.values())
        return {
            "resolved": base_passed and repo_test_pass,
            "base_passed": base_passed,
            "repo_test_pass": repo_test_pass,
            "pr_test_results": pr_results,
        }


def evaluate(
    name: str = DEFAULT_COPILOT_PROFILE,
    run_setup: bool = True,
    run_repo_test: bool = False,
    workers: int = 1,
) -> None:
    """Evaluate every arm's generated patches offline using CTXbench test suites.

    Args:
        name: Run folder under ``output/``.
        run_setup: Whether to prepare cached per-task eval images using ``setup_commands``.
        run_repo_test: Whether to run full repository regression tests in addition to PR tests (default False).
        workers: Number of concurrent offline evaluation containers.
    """
    run_dir = OUTPUT_DIR / name
    schedule = json.loads((run_dir / SCHEDULE_FILE).read_text(encoding="utf-8"))
    rows = _load_dataset_map(schedule["tasks"])
    pip_index_url = _resolve_pip_index_url()
    max_workers = max(1, int(workers))

    eval_images: Dict[str, str] = {}
    if run_setup:
        if max_workers == 1:
            for iid in schedule["tasks"]:
                eval_images[iid] = _ensure_eval_image(rows[iid], pip_index_url)
        else:
            with ThreadPoolExecutor(max_workers=min(max_workers, 3)) as pool:
                futures = {pool.submit(_ensure_eval_image, rows[iid], pip_index_url): iid for iid in schedule["tasks"]}
                for fut in as_completed(futures):
                    iid = futures[fut]
                    eval_images[iid] = fut.result()
    else:
        for iid in schedule["tasks"]:
            eval_images[iid] = rows[iid]["docker_image"]

    for arm in ARMS:
        arm_dir = run_dir / arm
        preds_path = arm_dir / "preds.json"
        if not preds_path.exists():
            print(f"Skipping {arm}: no preds.json found")
            continue
        preds = json.loads(preds_path.read_text(encoding="utf-8"))
        report: Dict[str, Any] = {}

        def _eval_pair(iid: str, pred: Dict[str, Any]) -> Any:
            print(f"Evaluating {iid} ({arm}) offline...", flush=True)
            result = _evaluate_one(
                row=rows[iid],
                patch=pred.get("model_patch", ""),
                run_repo_test=run_repo_test,
                eval_image=eval_images[iid],
            )
            err_note = f" error={result['error'][:120]}" if result.get("error") else ""
            print(
                f"  Verdict {iid} ({arm}): resolved={result['resolved']} "
                f"(pr={result['base_passed']}, repo={result['repo_test_pass']}){err_note}",
                flush=True,
            )
            return iid, result

        if max_workers == 1:
            for iid, pred in preds.items():
                key, res = _eval_pair(iid, pred)
                report[key] = res
        else:
            with ThreadPoolExecutor(max_workers=max_workers) as pool:
                futures = [pool.submit(_eval_pair, iid, pred) for iid, pred in preds.items()]
                for fut in as_completed(futures):
                    key, res = fut.result()
                    report[key] = res
        (arm_dir / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


def check(name: str = DEFAULT_COPILOT_PROFILE, model: str = DEFAULT_COPILOT_MODEL) -> None:
    """Run all post-run Copilot CLI isolation and parity gates.

    Args:
        name: Run folder under ``output/``.
        model: Expected Copilot model identifier across all arms.
    """
    verify_or_exit(name=name, expected_model=model)


def summarize(name: str = DEFAULT_COPILOT_PROFILE) -> None:
    """Write per-run CSV and paired exploratory summary Markdown for a Copilot CLI run.

    Args:
        name: Run folder under ``output/``.
    """
    run_dir = OUTPUT_DIR / name
    schedule = json.loads((run_dir / SCHEDULE_FILE).read_text(encoding="utf-8"))
    judge_by_pair: Dict[tuple, Dict[str, Any]] = {}
    judge_path = RESULTS_DIR / f"{name}_judge.json"
    if judge_path.exists():
        for item in json.loads(judge_path.read_text(encoding="utf-8")):
            judge_by_pair[(item["instance_id"], item["arm"])] = item
    rows: List[Dict[str, Any]] = []

    for iid in schedule["tasks"]:
        for arm in ARMS:
            arm_dir = run_dir / arm
            report_path = arm_dir / "report.json"
            resolved: Optional[bool] = None
            if report_path.exists():
                report_data = json.loads(report_path.read_text(encoding="utf-8"))
                if iid in report_data:
                    resolved = bool(report_data[iid].get("resolved"))

            summary_path = arm_dir / f"{iid}.summary.json"
            summary = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.exists() else {}
            tel = summary.get("telemetry") or {}
            judge_item = judge_by_pair.get((iid, arm)) or {}
            rows.append(
                {
                    "instance_id": iid,
                    "arm": arm,
                    "resolved": resolved,
                    "exit_code": tel.get("exit_code"),
                    "api_calls": tel.get("api_calls"),
                    "tool_calls": tel.get("tool_calls"),
                    "prompt_tokens": tel.get("prompt_tokens"),
                    "cache_read_tokens": tel.get("cache_read_tokens"),
                    "output_tokens": tel.get("output_tokens"),
                    "premium_requests": tel.get("premium_requests"),
                    "session_duration_ms": tel.get("session_duration_ms"),
                    "api_duration_ms": tel.get("api_duration_ms"),
                    "rule_violations": judge_item.get("violated"),
                    "compliance_rate": judge_item.get("compliance_rate"),
                    "isolation": (summary.get("isolation") or {}).get("audit"),
                }
            )

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    with open(RESULTS_DIR / f"{name}_runs.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COPILOT_RUN_FIELDS)
        writer.writeheader()
        writer.writerows(rows)

    lines = [
        f"# Copilot CLI Pilot `{name}`: exploratory results",
        "",
        f"{len(schedule['tasks'])} tasks x {len(ARMS)} arms.",
        "",
        "| Comparison | Both pass | Both fail | Only first | Only second | Unscored |",
        "|---|---|---|---|---|---|",
    ]
    for first, second in PAIRS:
        counts = paired_counts(rows, first, second)
        lines.append(
            f"| {first} vs {second} | {counts['both_pass']} | {counts['both_fail']} | "
            f"{counts[f'only_{first}']} | {counts[f'only_{second}']} | {counts['unscored']} |"
        )

    lines += [
        "",
        "| Arm | Resolved | Mean prompt tokens | Mean output tokens | Mean turns | Mean tool calls | Mean wall (s) | Mean violations | Compliance |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for arm in ARMS:
        arm_rows = [r for r in rows if r["arm"] == arm and r.get("api_calls") is not None]
        n = len(arm_rows)
        resolved_cnt = sum(1 for r in arm_rows if r["resolved"])
        mean_prompt = round(sum(r["prompt_tokens"] or 0 for r in arm_rows) / n) if n else "n/a"
        mean_output = round(sum(r["output_tokens"] or 0 for r in arm_rows) / n) if n else "n/a"
        mean_turns = round(sum(r["api_calls"] or 0 for r in arm_rows) / n, 1) if n else "n/a"
        mean_tools = round(sum(r["tool_calls"] or 0 for r in arm_rows) / n, 1) if n else "n/a"
        mean_wall = round(sum(r["session_duration_ms"] or 0 for r in arm_rows) / (n * 1000), 1) if n else "n/a"
        judged = [r for r in rows if r["arm"] == arm and r.get("rule_violations") is not None]
        comp_rows = [r for r in judged if r.get("compliance_rate") is not None]
        mean_viol = round(sum(r["rule_violations"] for r in judged) / len(judged), 2) if judged else "n/a"
        mean_comp = f"{round(100 * sum(r['compliance_rate'] for r in comp_rows) / len(comp_rows), 1)}%" if comp_rows else "n/a"
        lines.append(
            f"| {arm} | {resolved_cnt}/{n} | {mean_prompt} | {mean_output} | {mean_turns} | {mean_tools} | {mean_wall} | {mean_viol} | {mean_comp} |"
        )

    lines += [
        "",
        "Exploratory pilot: use these paired results to inspect failure modes and size a larger study.",
    ]
    summary_text = "\n".join(lines) + "\n"
    (RESULTS_DIR / f"{name}_summary.md").write_text(summary_text, encoding="utf-8")
    print(summary_text)


def judge(
    name: str = DEFAULT_COPILOT_PROFILE,
    judge_model: str = DEFAULT_JUDGE_MODEL,
    solver_model: str = DEFAULT_COPILOT_MODEL,
    reasoning_effort: str = DEFAULT_REASONING_EFFORT,
    timeout_seconds: int = DEFAULT_JUDGE_TIMEOUT_SECONDS,
    allow_same_family: bool = False,
    workers: int = 1,
) -> None:
    """Run blinded cross-family LLM compliance judging on exported patches.

    Args:
        name: Run name under ``results/``.
        judge_model: Cross-family judge model identifier.
        solver_model: Solver model identifier verified for cross-family separation.
        reasoning_effort: Reasoning effort setting for the judge.
        timeout_seconds: Per-patch timeout in seconds.
        allow_same_family: Override cross-family enforcement when explicitly desired.
        workers: Number of concurrent blinded judge containers.
    """
    judge_blind_review(
        name=name,
        judge_model=judge_model,
        solver_model=solver_model,
        reasoning_effort=reasoning_effort,
        timeout_seconds=timeout_seconds,
        allow_same_family=allow_same_family,
        workers=workers,
    )


def export_blind(name: str = DEFAULT_COPILOT_PROFILE, seed: int = SELECTION_SEED) -> None:
    """Export blinded patches under random codes for human constraint-compliance review.

    Args:
        name: Run folder under ``output/``.
        seed: Random seed for blinded code assignment.
    """
    run_dir = OUTPUT_DIR / name
    tasks = json.loads((run_dir / SCHEDULE_FILE).read_text(encoding="utf-8"))["tasks"]
    out = RESULTS_DIR / f"{name}_review"
    (out / "patches").mkdir(parents=True, exist_ok=True)
    (out / "rules").mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    pairs = [(task, arm) for task in tasks for arm in ARMS]
    codes = rng.sample(range(1000, 9999), len(pairs))
    key_rows: List[Dict[str, Any]] = []

    for (task, arm), code in zip(pairs, codes):
        preds_path = run_dir / arm / "preds.json"
        patch = ""
        if preds_path.exists():
            patch = (json.loads(preds_path.read_text(encoding="utf-8")).get(task) or {}).get("model_patch", "")
        (out / "patches" / f"{task}__{code}.patch").write_text(patch, encoding="utf-8")
        key_rows.append({"code": code, "instance_id": task, "arm": arm})
        rules = TREATMENTS_DIR / ARM_ORIGINAL / f"{task}.md"
        if rules.exists():
            (out / "rules" / f"{task}.md").write_text(rules.read_text(encoding="utf-8"), encoding="utf-8")

    with open(RESULTS_DIR / f"{name}_review_key.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=("code", "instance_id", "arm"))
        writer.writeheader()
        writer.writerows(key_rows)
    print(f"Blinded patches in {out}; key in {RESULTS_DIR / f'{name}_review_key.csv'}")


def run_all(
    name: str,
    tasks: Any,
    model: str = DEFAULT_COPILOT_MODEL,
    judge_model: str = DEFAULT_JUDGE_MODEL,
    reasoning_effort: str = DEFAULT_REASONING_EFFORT,
    max_continues: int = DEFAULT_SOLVER_MAX_CONTINUES,
    timeout_seconds: int = DEFAULT_SOLVER_TIMEOUT_SECONDS,
    run_repo_test: bool = False,
    seed: int = SELECTION_SEED,
    workers: int = 1,
) -> None:
    """Run the full experiment end to end in one command: extract, clean, freeze, run, check, evaluate, judge, summarize.

    Existing recorded treatments in ``treatments/manifest.json`` are never modified; only
    missing task IDs are extracted and cleaned before freezing and launching solvers.

    Args:
        name: Run folder name under ``output/`` and prefix under ``results/``.
        tasks: List or comma-separated string of CTXbench task IDs.
        model: Copilot model identifier for cleaning and solving.
        judge_model: Cross-family judge model identifier.
        reasoning_effort: Reasoning effort level.
        max_continues: Max autopilot continuation turns for solver runs.
        timeout_seconds: Per-solver-job wall-clock timeout in seconds.
        run_repo_test: Whether to run full repository regression tests (default False, PR tests only).
        seed: Random seed for job order and blinded review codes.
        workers: Number of concurrent isolated containers across stages.
    """
    task_ids = _parse_task_ids(tasks, DEFAULT_COPILOT_PROFILE)
    rows = _load_dataset_map(task_ids)
    manifest = load_manifest()
    missing_orig = [iid for iid in task_ids if iid not in (manifest.get("arms") or {}).get(ARM_ORIGINAL, {})]
    missing_clean = [iid for iid in task_ids if iid not in (manifest.get("arms") or {}).get(ARM_CLEANED, {})]

    if missing_orig or missing_clean:
        manifest["frozen"] = False
        save_manifest(manifest)
        for iid in missing_orig:
            print(f"Extracting original context file for {iid}...", flush=True)
            text = _extract_original_from_container(rows[iid])
            record_treatment(manifest, ARM_ORIGINAL, iid, text)
            save_manifest(manifest)
            print(f"  Recorded {iid} original ({len(text.splitlines())} lines)", flush=True)
        if missing_clean:
            clean(
                model=model,
                reasoning_effort=reasoning_effort,
                tasks=missing_clean,
                workers=workers,
            )
        manifest = load_manifest()
        manifest.update(
            {
                "frozen": True,
                "frozen_at": datetime.now(timezone.utc).isoformat(),
                "skill_sha256": sha256_text(SKILL_FILE.read_text(encoding="utf-8")),
                "cleaner_prompt_sha256": sha256_text(CLEANER_PROMPT_TEMPLATE),
            }
        )
        save_manifest(manifest)

    run(
        name=name,
        model=model,
        reasoning_effort=reasoning_effort,
        max_continues=max_continues,
        timeout_seconds=timeout_seconds,
        seed=seed,
        tasks=task_ids,
        workers=workers,
    )
    check(name=name, model=model)
    evaluate(name=name, run_setup=True, run_repo_test=run_repo_test, workers=workers)
    export_blind(name=name, seed=seed)
    judge(
        name=name,
        judge_model=judge_model,
        solver_model=model,
        reasoning_effort=reasoning_effort,
        workers=workers,
    )
    summarize(name=name)


if __name__ == "__main__":
    fire.Fire(
        {
            "build_runtime": build_runtime,
            "preflight_tasks": preflight_tasks,
            "clean": clean,
            "run": run,
            "evaluate": evaluate,
            "check": check,
            "judge": judge,
            "summarize": summarize,
            "export_blind": export_blind,
            "run_all": run_all,
        }
    )
