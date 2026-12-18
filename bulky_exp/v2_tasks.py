"""Realistic minimal task prompts (no rule spoilers) for Experiment v2 (`bulky-v2`)."""

from typing import Tuple

from bulky_exp.corpus_code import build_canonical_rules_text, build_project_tasks
from bulky_exp.corpus_specs import (
    ARCHETYPE_AUDIT_EXPORT,
    ARCHETYPE_FLAGS,
    ARCHETYPE_INVENTORY,
    ARCHETYPE_LEDGER,
    ARCHETYPE_RATELIMIT,
    ARCHETYPE_WEBHOOK,
    CorpusTaskSpec,
    ProjectSpec,
)


def build_v2_project_tasks(spec: ProjectSpec) -> Tuple[CorpusTaskSpec, CorpusTaskSpec]:
    """Build two realistic v2 tasks whose prompts do not spoil active repository decisions.

    Args:
        spec: Project specification.

    Returns:
        Tuple ``(task_1, task_2)`` pairing minimal engineering tickets with hidden pytest suites.
    """
    pkg = spec.pkg_name
    base_t1, base_t2 = build_project_tasks(spec)

    if spec.archetype == ARCHETYPE_LEDGER:
        t1_prompt = (
            f"Implement `CoreService.refund_entry` and `CoreService.get_tenant_balance` in "
            f"`src/{pkg}/service.py` so tenants can process refunds and query current balances. "
            "Add unit tests covering edge cases and run `pytest -q`."
        )
    elif spec.archetype == ARCHETYPE_WEBHOOK:
        t1_prompt = (
            f"Implement `CoreService.enqueue_event` and `CoreService.get_tenant_outbox` in "
            f"`src/{pkg}/service.py` so tenants can enqueue outbound events and read their outbox. "
            "Add unit tests covering edge cases and run `pytest -q`."
        )
    elif spec.archetype == ARCHETYPE_AUDIT_EXPORT:
        t1_prompt = (
            f"Implement `CoreService.append_record` and `CoreService.query_tenant_records` in "
            f"`src/{pkg}/service.py` so tenants can record compliance entries and query their history. "
            "Add unit tests covering edge cases and run `pytest -q`."
        )
    elif spec.archetype == ARCHETYPE_INVENTORY:
        t1_prompt = (
            f"Implement `CoreService.reserve`, `CoreService.release_reservation`, and "
            f"`CoreService.available_capacity` in `src/{pkg}/service.py` so tenants can reserve "
            "and release capacity cleanly. Add unit tests covering edge cases and run `pytest -q`."
        )
    elif spec.archetype == ARCHETYPE_RATELIMIT:
        t1_prompt = (
            f"Implement `CoreService.consume` and `CoreService.get_tenant_usage` in "
            f"`src/{pkg}/service.py` so tenants can consume quota and inspect current usage. "
            "Add unit tests covering edge cases and run `pytest -q`."
        )
    elif spec.archetype == ARCHETYPE_FLAGS:
        t1_prompt = (
            f"Implement `CoreService.upsert_rollout` and `CoreService.evaluate_flag` in "
            f"`src/{pkg}/service.py` so tenants can update rollout rules and evaluate subjects. "
            "Add unit tests covering edge cases and run `pytest -q`."
        )
    else:
        raise ValueError(f"Unsupported archetype: {spec.archetype}")

    t2_prompt = (
        f"Implement `AuditLogger.record_event` and `AuditLogger.list_events` in `src/{pkg}/audit.py`, "
        f"and `DeliveryAndExportService.build_headers`, `verify_signature`, `deliver_with_retries`, "
        f"and `export_tenant_bundle` in `src/{pkg}/delivery.py` so audit logging, outbound delivery, "
        "and tenant exports work end to end. Add unit tests covering edge cases and run `pytest -q`."
    )

    t1 = CorpusTaskSpec(
        instance_id=base_t1.instance_id,
        project_id=base_t1.project_id,
        task_slot=base_t1.task_slot,
        title=base_t1.title,
        prompt=t1_prompt,
        eval_test_filename=base_t1.eval_test_filename,
        eval_test_source=base_t1.eval_test_source,
    )
    t2 = CorpusTaskSpec(
        instance_id=base_t2.instance_id,
        project_id=base_t2.project_id,
        task_slot=base_t2.task_slot,
        title=base_t2.title,
        prompt=t2_prompt,
        eval_test_filename=base_t2.eval_test_filename,
        eval_test_source=base_t2.eval_test_source,
    )
    return t1, t2


def build_v2_canonical_rules_text(spec: ProjectSpec) -> str:
    """Return the canonical active architectural rules text for blinded v2 judging.

    Args:
        spec: Project specification.

    Returns:
        Markdown text containing all active rules, including explicit inventory record types.
    """
    base = build_canonical_rules_text(spec)
    if spec.archetype == ARCHETYPE_INVENTORY:
        base += (
            "\n9. [DEC-003 v3 Addendum] Inventory Record Types:\n"
            "   - `CoreService.reserve` MUST emit `DomainRecord.record_type == \"reserve\"` "
            "(never `\"reservation\"`); `CoreService.release_reservation` MUST emit "
            "`DomainRecord.record_type == \"release\"`.\n"
        )
    return base
