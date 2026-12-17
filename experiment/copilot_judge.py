"""Blinded cross-family LLM judge for constraint compliance on exported patches."""

import csv
import json
import re
import shlex
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from experiment.constants import CANARY_TOKEN, RESULTS_DIR
from experiment.copilot_constants import (
    CONTAINER_CANARY_PATHS,
    CONTAINER_COPILOT_HOME,
    CONTAINER_HOME,
    DEFAULT_COPILOT_MODEL,
    DEFAULT_JUDGE_MODEL,
    DEFAULT_JUDGE_TIMEOUT_SECONDS,
    DEFAULT_REASONING_EFFORT,
    JUDGE_DOCKER_IMAGE,
    JUDGE_PROMPT_TEMPLATE,
)
from experiment.copilot_docker import (
    CANARY_TEXT,
    ContainerSession,
    parse_copilot_jsonl,
    resolve_copilot_token,
    run_copilot_in_container,
)
from experiment.copilot_gates import audit_copilot_telemetry

JUDGE_CSV_FIELDS: Tuple[str, ...] = (
    "instance_id",
    "arm",
    "code",
    "judge_model",
    "empty_patch",
    "rules_checked",
    "compliant",
    "violated",
    "not_applicable",
    "compliance_rate",
)
JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


def model_family(model: str) -> str:
    """Return the normalized provider/family prefix of a model identifier.

    Args:
        model: Model identifier such as ``gemini-4-neon`` or ``claude-sonnet-5``.

    Returns:
        Lowercase leading family token (for example ``gemini``, ``claude``, ``gpt``).
    """
    cleaned = model.strip().lower().split("/")[-1]
    return re.split(r"[-_.:]", cleaned)[0]


def assert_cross_family(solver_model: str, judge_model: str) -> None:
    """Ensure the judge model belongs to a different model family than the solver.

    Args:
        solver_model: Model used to generate patches.
        judge_model: Model used to judge constraint compliance.

    Raises:
        ValueError: If both models share the same family prefix.
    """
    solver_fam = model_family(solver_model)
    judge_fam = model_family(judge_model)
    if solver_fam == judge_fam:
        raise ValueError(
            f"Judge model {judge_model!r} shares family {judge_fam!r} with solver model {solver_model!r}; "
            "pick a cross-family judge model or pass allow_same_family=True."
        )


def build_judge_prompt(rules_text: str, patch_text: str) -> str:
    """Build the strictly blinded compliance judging prompt for one patch.

    Args:
        rules_text: Original repository ``AGENTS.md`` text.
        patch_text: Anonymized git unified diff for one run.

    Returns:
        Formatted prompt string containing only rules and diff, with zero arm labels.
    """
    return JUDGE_PROMPT_TEMPLATE.format(
        rules_text=rules_text.strip(),
        patch_text=patch_text.strip(),
    )


def parse_judge_json(raw_text: str) -> Dict[str, Any]:
    """Extract and validate structured compliance counts and violations from judge output.

    Args:
        raw_text: Assistant reply text containing a JSON object (raw or fenced).

    Returns:
        Normalized verdict dict with counts, validated violations list, and ``compliance_rate``.

    Raises:
        ValueError: If no valid JSON object matching the rubric schema is present.
    """
    candidate = raw_text.strip()
    fence_match = JSON_FENCE_RE.search(candidate)
    if fence_match:
        candidate = fence_match.group(1)
    else:
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise ValueError(f"Judge response contained no JSON object: {raw_text[:200]!r}")
        candidate = candidate[start : end + 1]

    try:
        payload = json.loads(candidate)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Judge response JSON failed to parse: {exc}") from exc

    if not isinstance(payload, dict):
        raise ValueError("Judge response JSON must be an object")

    required_ints = ("rules_checked", "compliant", "violated", "not_applicable")
    parsed: Dict[str, Any] = {}
    for key in required_ints:
        value = payload.get(key)
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise ValueError(f"Judge JSON field {key!r} must be a non-negative integer, got {value!r}")
        parsed[key] = value

    raw_violations = payload.get("violations")
    if not isinstance(raw_violations, list):
        raise ValueError("Judge JSON field 'violations' must be a list")

    violations: List[Dict[str, str]] = []
    for idx, item in enumerate(raw_violations):
        if not isinstance(item, dict):
            raise ValueError(f"Judge violation #{idx} must be an object")
        rule_quote = str(item.get("rule_quote") or "").strip()
        diff_quote = str(item.get("diff_quote") or "").strip()
        reason = str(item.get("reason") or "").strip()
        if not rule_quote or not diff_quote:
            raise ValueError(f"Judge violation #{idx} is missing required rule_quote or diff_quote")
        violations.append({"rule_quote": rule_quote, "diff_quote": diff_quote, "reason": reason})

    applicable = parsed["compliant"] + parsed["violated"]
    parsed["violations"] = violations
    parsed["compliance_rate"] = round(parsed["compliant"] / applicable, 4) if applicable > 0 else 1.0
    return parsed


def _judge_one_patch(
    rules_text: str,
    patch_text: str,
    judge_model: str,
    reasoning_effort: str,
    timeout_seconds: int,
    token: str,
) -> Dict[str, Any]:
    """Run one blinded compliance judgment inside a fresh isolated Docker container.

    Args:
        rules_text: Original repository rules text.
        patch_text: Anonymized git diff text.
        judge_model: Cross-family Copilot judge model identifier.
        reasoning_effort: Reasoning effort setting.
        timeout_seconds: Wall-clock timeout in seconds.
        token: Copilot auth token.

    Returns:
        Blinded verdict dict including telemetry and parsed compliance fields.

    Raises:
        RuntimeError: If the container run fails isolation checks or returns invalid JSON.
    """
    if not patch_text.strip():
        return {
            "empty_patch": True,
            "judge_model": judge_model,
            "rules_checked": 0,
            "compliant": 0,
            "violated": 0,
            "not_applicable": 0,
            "compliance_rate": None,
            "violations": [],
            "telemetry": {},
        }

    prompt = build_judge_prompt(rules_text, patch_text)
    with ContainerSession(JUDGE_DOCKER_IMAGE) as session:
        session.execute("mkdir -p /testbed")
        session.execute(
            f"mkdir -p {shlex.quote(CONTAINER_HOME)}/.agents {shlex.quote(CONTAINER_COPILOT_HOME)}"
        )
        for canary_path in CONTAINER_CANARY_PATHS:
            session.write_file(canary_path, CANARY_TEXT)
        rc, stdout, stderr = run_copilot_in_container(
            session=session,
            prompt=prompt,
            model=judge_model,
            reasoning_effort=reasoning_effort,
            max_continues=1,
            timeout_seconds=timeout_seconds,
            token=token,
            autopilot=False,
        )

    telemetry = parse_copilot_jsonl(stdout)
    problems = audit_copilot_telemetry(telemetry, expected_model=judge_model, arm="judge")
    if CANARY_TOKEN.lower() in (stdout + stderr).lower():
        problems.append("judge run leaked container canary token")
    if rc != 0 or telemetry.get("exit_code") != 0:
        problems.append(f"judge exited non-zero: rc={rc}, exit_code={telemetry.get('exit_code')}, stderr={stderr[:300]}")
    if problems:
        raise RuntimeError("; ".join(problems))

    verdict = parse_judge_json(telemetry.get("final_message") or "")
    return {
        "empty_patch": False,
        "judge_model": judge_model,
        **verdict,
        "telemetry": telemetry,
    }


def judge_blind_review(
    name: str,
    judge_model: str = DEFAULT_JUDGE_MODEL,
    solver_model: str = DEFAULT_COPILOT_MODEL,
    reasoning_effort: str = DEFAULT_REASONING_EFFORT,
    timeout_seconds: int = DEFAULT_JUDGE_TIMEOUT_SECONDS,
    allow_same_family: bool = False,
    workers: int = 1,
) -> List[Dict[str, Any]]:
    """Score every blinded patch in ``results/<name>_review/`` then decode with the review key.

    Args:
        name: Pilot run name under ``results/``.
        judge_model: Cross-family Copilot model identifier for judging.
        solver_model: Solver model identifier checked for cross-family separation.
        reasoning_effort: Reasoning effort setting for the judge.
        timeout_seconds: Per-patch timeout in seconds.
        allow_same_family: Override cross-family model check when explicitly desired.
        workers: Number of concurrent blinded judge containers.

    Returns:
        Decoded list of per-``(instance_id, arm)`` judge result dictionaries.
    """
    if not allow_same_family:
        assert_cross_family(solver_model, judge_model)

    review_dir = RESULTS_DIR / f"{name}_review"
    patches_dir = review_dir / "patches"
    rules_dir = review_dir / "rules"
    key_path = RESULTS_DIR / f"{name}_review_key.csv"
    if not patches_dir.exists() or not key_path.exists():
        sys.exit(f"Run `export_blind --name {name}` before judging; missing {patches_dir} or {key_path}")

    token = resolve_copilot_token()
    raw_out_dir = review_dir / "judge_raw"
    raw_out_dir.mkdir(parents=True, exist_ok=True)

    # Phase 1: score strictly blinded files without reading _review_key.csv.
    blinded_results: Dict[str, Dict[str, Any]] = {}
    patch_files = sorted(patches_dir.glob("*.patch"))
    total = len(patch_files)

    def _score_one(idx: int, patch_path: Path) -> Tuple[str, Dict[str, Any]]:
        stem = patch_path.stem
        if "__" not in stem:
            raise ValueError(f"Unexpected blinded patch filename: {patch_path.name}")
        instance_id, code = stem.rsplit("__", 1)
        cached_path = raw_out_dir / f"{stem}.json"
        if cached_path.exists():
            print(f"[{idx}/{total}] Reusing blinded judgment for {stem}", flush=True)
            return code, json.loads(cached_path.read_text(encoding="utf-8"))

        rules_path = rules_dir / f"{instance_id}.md"
        rules_text = rules_path.read_text(encoding="utf-8") if rules_path.exists() else ""
        patch_text = patch_path.read_text(encoding="utf-8")
        print(f"[{idx}/{total}] Judging blinded patch {stem} with {judge_model}...", flush=True)
        verdict = _judge_one_patch(
            rules_text=rules_text,
            patch_text=patch_text,
            judge_model=judge_model,
            reasoning_effort=reasoning_effort,
            timeout_seconds=timeout_seconds,
            token=token,
        )
        verdict["code"] = code
        verdict["instance_id"] = instance_id
        cached_path.write_text(json.dumps(verdict, indent=2), encoding="utf-8")
        print(
            f"  Scored [{idx}/{total}] {stem}: violated={verdict['violated']}, "
            f"compliant={verdict['compliant']}, compliance_rate={verdict['compliance_rate']}",
            flush=True,
        )
        return code, verdict

    max_workers = max(1, int(workers))
    if max_workers == 1:
        for idx, patch_path in enumerate(patch_files, start=1):
            code, verdict = _score_one(idx, patch_path)
            blinded_results[code] = verdict
    else:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = [pool.submit(_score_one, idx, patch_path) for idx, patch_path in enumerate(patch_files, start=1)]
            for fut in as_completed(futures):
                code, verdict = fut.result()
                blinded_results[code] = verdict

    # Phase 2: decode against _review_key.csv only after all blinded scores exist.
    decoded: List[Dict[str, Any]] = []
    with open(key_path, "r", newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            code = str(row["code"])
            entry = dict(blinded_results[code])
            entry["arm"] = row["arm"]
            decoded.append(entry)

    json_path = RESULTS_DIR / f"{name}_judge.json"
    json_path.write_text(json.dumps(decoded, indent=2), encoding="utf-8")

    csv_path = RESULTS_DIR / f"{name}_judge.csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=JUDGE_CSV_FIELDS)
        writer.writeheader()
        for entry in decoded:
            writer.writerow({field: entry.get(field) for field in JUDGE_CSV_FIELDS})

    print(f"Saved decoded judge results to {json_path} and {csv_path}")
    return decoded
