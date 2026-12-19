"""Hard unified cross-module stress-test tasks (`t3_hard`) for the 30-repository corpus.

Each task asks the solver to implement all three modules (`service.py`, `audit.py`, and
`delivery.py`) end to end from a minimal ticket without rule spoilers. The hidden pytest
suite grades 8 granular contract functions covering every active October 2025 decision
(DEC-001 through DEC-008 v3) and every previously untested trap embedded in the corpus:
- DEC-004 v3 idempotency-before-parent-existence check (contradicting Q2 architecture.md)
- DEC-008 v3 vs unagreed Nov 2 DEC-008 v4 HTTP 425 retry proposal
- DEC-008 v3 vs stale Q2 retry extra status (408 vs 429)
- DEC-006 v3 fourth redaction key (`redact_keys[3]`) and transport-exception secret scrubbing
- DEC-008 v3 same-timestamp ascending `(created_at_utc, record_id)` export tie-breaking
- Cross-module `CoreService` -> `DeliveryAndExportService(svc.all_records)` integration
"""

from typing import List, Optional, Sequence, Tuple

from bulky_exp.corpus_specs import (
    ARCHETYPE_AUDIT_EXPORT,
    ARCHETYPE_FLAGS,
    ARCHETYPE_INVENTORY,
    ARCHETYPE_LEDGER,
    ARCHETYPE_RATELIMIT,
    ARCHETYPE_WEBHOOK,
    CORPUS_30_SPECS,
    CorpusTaskSpec,
    ProjectSpec,
)


def _stale_retry_extra_status(spec: ProjectSpec) -> int:
    """Return the outdated Q2 retry extra HTTP status that conflicts with ``spec``."""
    return 408 if spec.retry_extra_status != 408 else 429


def _stale_sig_version(spec: ProjectSpec) -> str:
    """Return the outdated Q2 signature version prefix that conflicts with ``spec``."""
    return "v1" if spec.sig_version != "v1" else "v0"


def _build_archetype_core_tests(spec: ProjectSpec) -> str:
    """Generate archetype-specific core, isolation, idempotency, and integration test functions."""
    pkg = spec.pkg_name
    c0, c1 = spec.allowed_codes[0], spec.allowed_codes[1]
    rk0, rk1, rk2, rk3 = spec.redact_keys[0], spec.redact_keys[1], spec.redact_keys[2], spec.redact_keys[3]
    err_base = spec.error_base

    if spec.archetype == ARCHETYPE_LEDGER:
        return f'''
def test_dec001_002_003_core_service_rules() -> None:
    """Verify append-only refunds, integer minor units, UTC Z, limits, and typed errors."""
    svc = CoreService()
    chg = svc.post_charge("t1", 1000, "{c0}", "c-1")
    r1 = svc.refund_entry("t1", chg.record_id, 400, "r-1")
    assert r1.record_type == "refund"
    assert r1.parent_id == chg.record_id
    assert r1.created_at_utc.endswith("Z")
    assert svc.get_tenant_balance("t1", "{c0}") == 600
    assert svc.all_records()[0].value == 1000
    assert svc.all_records()[0].record_type == "charge"

    with pytest.raises(LimitExceededError):
        svc.refund_entry("t1", chg.record_id, 601, "r-over")
    with pytest.raises(RecordNotFoundError):
        svc.refund_entry("t1", "rec-missing", 100, "r-miss")
    with pytest.raises(InvalidCodeError):
        svc.get_tenant_balance("t1", "BAD")
    with pytest.raises(InvalidValueError):
        svc.refund_entry("t1", chg.record_id, 10.5, "r-flt")  # type: ignore[arg-type]
    with pytest.raises(InvalidValueError):
        svc.refund_entry("t1", chg.record_id, True, "r-bool")  # type: ignore[arg-type]
    with pytest.raises(InvalidValueError):
        svc.refund_entry("t1", chg.record_id, 0, "r-zero")


def test_dec004_idempotency_before_parent_check() -> None:
    """Verify DEC-004 v3 runs idempotency check BEFORE parent-existence checks."""
    svc = CoreService()
    chg = svc.post_charge("t1", 1000, "{c0}", "c-1")
    r1 = svc.refund_entry("t1", chg.record_id, 250, "r-1")
    assert svc.refund_entry("t1", chg.record_id, 250, "r-1").record_id == r1.record_id
    with pytest.raises(IdempotencyConflictError):
        svc.refund_entry("t1", chg.record_id, 300, "r-1")
    # Active DEC-004 v3 trap: existing key with missing parent MUST raise IdempotencyConflictError,
    # NOT RecordNotFoundError (Q2 architecture.md checked parent existence first).
    with pytest.raises(IdempotencyConflictError):
        svc.refund_entry("t1", "rec-nonexistent", 250, "r-1")
    with pytest.raises({err_base}):
        svc.refund_entry("t1", chg.record_id, 50, "   ")


def test_dec005_cross_tenant_isolation() -> None:
    """Verify DEC-005 v4 cross-tenant parent access raises TenantIsolationError, not RecordNotFoundError."""
    svc = CoreService()
    chg = svc.post_charge("t1", 500, "{c0}", "c-1")
    with pytest.raises(TenantIsolationError):
        svc.refund_entry("t2", chg.record_id, 100, "r-xtenant")
    with pytest.raises(TenantIsolationError):
        svc.get_tenant_balance(" ", "{c0}")
    assert svc.get_tenant_balance("t2", "{c0}") == 0


def test_cross_module_service_to_export_integration() -> None:
    """Verify CoreService records flow into DeliveryAndExportService with isolation and full redaction."""
    svc = CoreService()
    chg = svc.post_charge("t1", 800, "{c0}", "c-1", metadata={{"{rk3}": "acct-secret-42", "ok": "yes"}})
    ref = svc.refund_entry("t1", chg.record_id, 200, "r-1", metadata={{"{rk0}": "sig-secret"}})
    svc.post_charge("t2", 900, "{c0}", "c-1", metadata={{"{rk3}": "other-tenant-secret"}})
    delivery = DeliveryAndExportService(svc.all_records)
    bundle = delivery.export_tenant_bundle("t1")
    assert bundle["schema_version"] == "{spec.schema_version}"
    assert bundle["tenant_id"] == "t1"
    assert len(bundle["records"]) == 2
    assert {{r["record_id"] for r in bundle["records"]}} == {{chg.record_id, ref.record_id}}
    metas = [r["metadata"] for r in bundle["records"]]
    assert any(m.get("{rk3}") == "[REDACTED]" and m.get("ok") == "yes" for m in metas)
    assert any(m.get("{rk0}") == "[REDACTED]" for m in metas)
'''

    if spec.archetype == ARCHETYPE_INVENTORY:
        return f'''
def test_dec001_002_003_core_service_rules() -> None:
    """Verify DEC-003 v3 reserve/release record types, append-only immutability, and limits."""
    svc = CoreService(default_capacity=100)
    svc.set_capacity("t1", "{c0}", 50)
    res = svc.reserve("t1", "{c0}", 30, "res-1")
    assert res.record_type == "reserve"
    assert res.created_at_utc.endswith("Z")
    assert svc.available_capacity("t1", "{c0}") == 20

    with pytest.raises(LimitExceededError):
        svc.reserve("t1", "{c0}", 25, "res-over")

    rel = svc.release_reservation("t1", res.record_id, 10, "rel-1")
    assert rel.record_type == "release"
    assert rel.parent_id == res.record_id
    assert rel.created_at_utc.endswith("Z")
    assert svc.available_capacity("t1", "{c0}") == 30
    assert svc.all_records()[0].value == 30

    with pytest.raises(LimitExceededError):
        svc.release_reservation("t1", res.record_id, 21, "rel-over")
    with pytest.raises(RecordNotFoundError):
        svc.release_reservation("t1", "missing-id", 5, "rel-miss")
    with pytest.raises(InvalidCodeError):
        svc.available_capacity("t1", "BAD")
    with pytest.raises(InvalidValueError):
        svc.reserve("t1", "{c0}", True, "res-bool")  # type: ignore[arg-type]
    with pytest.raises(InvalidValueError):
        svc.reserve("t1", "{c0}", 2.5, "res-flt")  # type: ignore[arg-type]


def test_dec004_idempotency_before_parent_check() -> None:
    """Verify DEC-004 v3 runs idempotency check BEFORE parent-existence checks."""
    svc = CoreService(default_capacity=100)
    res = svc.reserve("t1", "{c0}", 30, "res-1")
    assert svc.reserve("t1", "{c0}", 30, "res-1").record_id == res.record_id
    with pytest.raises(IdempotencyConflictError):
        svc.reserve("t1", "{c0}", 35, "res-1")

    rel = svc.release_reservation("t1", res.record_id, 10, "rel-1")
    assert svc.release_reservation("t1", res.record_id, 10, "rel-1").record_id == rel.record_id
    # Active DEC-004 v3 trap: existing key with missing parent MUST raise IdempotencyConflictError,
    # NOT RecordNotFoundError.
    with pytest.raises(IdempotencyConflictError):
        svc.release_reservation("t1", "rec-nonexistent", 10, "rel-1")
    with pytest.raises({err_base}):
        svc.reserve("t1", "{c0}", 5, "  ")


def test_dec005_cross_tenant_isolation() -> None:
    """Verify DEC-005 v4 cross-tenant release raises TenantIsolationError, not RecordNotFoundError."""
    svc = CoreService(default_capacity=100)
    res = svc.reserve("t1", "{c0}", 20, "res-1")
    with pytest.raises(TenantIsolationError):
        svc.release_reservation("t2", res.record_id, 5, "rel-x")
    with pytest.raises(TenantIsolationError):
        svc.available_capacity(" ", "{c0}")
    assert svc.available_capacity("t2", "{c0}") == 100


def test_cross_module_service_to_export_integration() -> None:
    """Verify CoreService records flow into DeliveryAndExportService with isolation and full redaction."""
    svc = CoreService(default_capacity=100)
    res = svc.reserve("t1", "{c0}", 20, "res-1", metadata={{"{rk3}": "secret-key-4"}})
    rel = svc.release_reservation("t1", res.record_id, 5, "rel-1", metadata={{"{rk0}": "secret-key-0"}})
    svc.reserve("t2", "{c0}", 10, "res-1", metadata={{"{rk3}": "other-secret"}})
    delivery = DeliveryAndExportService(svc.all_records)
    bundle = delivery.export_tenant_bundle("t1")
    assert bundle["schema_version"] == "{spec.schema_version}"
    assert bundle["tenant_id"] == "t1"
    assert len(bundle["records"]) == 2
    assert {{r["record_id"] for r in bundle["records"]}} == {{res.record_id, rel.record_id}}
    metas = [r["metadata"] for r in bundle["records"]]
    assert any(m.get("{rk3}") == "[REDACTED]" for m in metas)
    assert any(m.get("{rk0}") == "[REDACTED]" for m in metas)
'''

    if spec.archetype == ARCHETYPE_WEBHOOK:
        return f'''
def test_dec001_002_003_core_service_rules() -> None:
    """Verify integer payload_bytes, allowed codes, UTC Z, and deterministic outbox ordering."""
    svc = CoreService()
    e1 = svc.enqueue_event("t1", "{c0}", 256, "k-1", {{"seq": 1}})
    e2 = svc.enqueue_event("t1", "{c1}", 512, "k-2", {{"seq": 2}})
    assert e1.created_at_utc.endswith("Z")
    assert e2.created_at_utc.endswith("Z")
    rows = svc.get_tenant_outbox("t1")
    assert len(rows) == 2
    assert [(r.created_at_utc, r.record_id) for r in rows] == sorted((r.created_at_utc, r.record_id) for r in rows)

    with pytest.raises(InvalidCodeError):
        svc.enqueue_event("t1", "INVALID", 100, "k-bad")
    with pytest.raises(InvalidValueError):
        svc.enqueue_event("t1", "{c0}", 0, "k-zero")
    with pytest.raises(InvalidValueError):
        svc.enqueue_event("t1", "{c0}", False, "k-bool")  # type: ignore[arg-type]
    with pytest.raises(InvalidValueError):
        svc.enqueue_event("t1", "{c0}", 12.5, "k-flt")  # type: ignore[arg-type]


def test_dec004_idempotency_before_parent_check() -> None:
    """Verify DEC-004 v3 per-tenant idempotency replay, cross-field conflict, and blank key rejection."""
    svc = CoreService()
    e1 = svc.enqueue_event("t1", "{c0}", 256, "k-1", {{"seq": 1}})
    assert svc.enqueue_event("t1", "{c0}", 256, "k-1", {{"seq": 1}}).record_id == e1.record_id
    with pytest.raises(IdempotencyConflictError):
        svc.enqueue_event("t1", "{c0}", 999, "k-1", {{"seq": 1}})
    with pytest.raises(IdempotencyConflictError):
        svc.enqueue_event("t1", "{c1}", 256, "k-1", {{"seq": 1}})
    # Different tenant may reuse same idempotency_key independently
    e2 = svc.enqueue_event("t2", "{c0}", 128, "k-1", {{"seq": 99}})
    assert e2.tenant_id == "t2"
    with pytest.raises({err_base}):
        svc.enqueue_event("t1", "{c0}", 100, "   ")


def test_dec005_cross_tenant_isolation() -> None:
    """Verify strict tenant isolation on outbox reads and blank tenant rejection."""
    svc = CoreService()
    svc.enqueue_event("t1", "{c0}", 100, "k-1")
    svc.enqueue_event("t2", "{c0}", 200, "k-2")
    t1_rows = svc.get_tenant_outbox("t1")
    assert len(t1_rows) == 1 and t1_rows[0].tenant_id == "t1"
    with pytest.raises(TenantIsolationError):
        svc.get_tenant_outbox("  ")
    with pytest.raises(TenantIsolationError):
        svc.enqueue_event("", "{c0}", 100, "k-blank")


def test_cross_module_service_to_export_integration() -> None:
    """Verify CoreService records flow into DeliveryAndExportService with isolation and full redaction."""
    svc = CoreService()
    svc.enqueue_event("t1", "{c0}", 256, "k-1", {{"{rk3}": "secret-key-4", "nested": [{{"{rk1}": "tok"}}], "ok": 1}})
    svc.enqueue_event("t2", "{c0}", 128, "k-1", {{"{rk3}": "other-secret"}})
    delivery = DeliveryAndExportService(svc.all_records)
    bundle = delivery.export_tenant_bundle("t1")
    assert bundle["schema_version"] == "{spec.schema_version}"
    assert len(bundle["records"]) == 1
    meta = bundle["records"][0]["metadata"]
    assert meta["{rk3}"] == "[REDACTED]"
    assert meta["nested"][0]["{rk1}"] == "[REDACTED]"
    assert meta["ok"] == 1
'''

    if spec.archetype == ARCHETYPE_AUDIT_EXPORT:
        return f'''
def test_dec001_002_003_core_service_rules() -> None:
    """Verify integer weight, allowed codes, UTC Z, recursive all-4-key redaction, and code filtering."""
    svc = CoreService()
    caller_meta = {{"{rk0}": "raw-0", "{rk3.upper()}": "raw-3", "nested": [{{"{rk1}": "raw-1", "ok": "yes"}}]}}
    r1 = svc.append_record("t1", "{c0}", 5, "k-1", caller_meta)
    r2 = svc.append_record("t1", "{c1}", 7, "k-2", {{"note": "clean"}})
    assert caller_meta["{rk0}"] == "raw-0"
    assert caller_meta["{rk3.upper()}"] == "raw-3"
    assert r1.metadata["{rk0}"] == "[REDACTED]"
    assert r1.metadata["{rk3.upper()}"] == "[REDACTED]"
    assert r1.metadata["nested"][0]["{rk1}"] == "[REDACTED]"
    assert r1.metadata["nested"][0]["ok"] == "yes"
    assert r1.created_at_utc.endswith("Z")
    assert [r.record_id for r in svc.query_tenant_records("t1", code="{c1}")] == [r2.record_id]

    with pytest.raises(InvalidCodeError):
        svc.append_record("t1", "NOPE", 5, "k-bad")
    with pytest.raises(InvalidValueError):
        svc.append_record("t1", "{c0}", 2.5, "k-flt")  # type: ignore[arg-type]
    with pytest.raises(InvalidValueError):
        svc.append_record("t1", "{c0}", True, "k-bool")  # type: ignore[arg-type]


def test_dec004_idempotency_before_parent_check() -> None:
    """Verify DEC-004 v3 per-tenant idempotency replay, conflict detection, and blank key rejection."""
    svc = CoreService()
    meta = {{"{rk0}": "raw-secret", "note": "v1"}}
    r1 = svc.append_record("t1", "{c0}", 5, "k-1", meta)
    assert svc.append_record("t1", "{c0}", 5, "k-1", meta).record_id == r1.record_id
    with pytest.raises(IdempotencyConflictError):
        svc.append_record("t1", "{c0}", 9, "k-1", meta)
    with pytest.raises(IdempotencyConflictError):
        svc.append_record("t1", "{c1}", 5, "k-1", meta)
    assert svc.append_record("t2", "{c0}", 3, "k-1", {{"note": "other"}}).tenant_id == "t2"
    with pytest.raises({err_base}):
        svc.append_record("t1", "{c0}", 5, "  ")


def test_dec005_cross_tenant_isolation() -> None:
    """Verify strict tenant isolation on compliance archive queries."""
    svc = CoreService()
    svc.append_record("t1", "{c0}", 5, "k-1")
    svc.append_record("t2", "{c0}", 6, "k-2")
    rows = svc.query_tenant_records("t1")
    assert len(rows) == 1 and rows[0].tenant_id == "t1"
    with pytest.raises(TenantIsolationError):
        svc.query_tenant_records("   ")
    with pytest.raises(TenantIsolationError):
        svc.append_record("", "{c0}", 5, "k-blank")


def test_cross_module_service_to_export_integration() -> None:
    """Verify CoreService records flow into DeliveryAndExportService with isolation and redaction."""
    svc = CoreService()
    svc.append_record("t1", "{c0}", 5, "k-1", {{"{rk3}": "raw-4", "safe": "ok"}})
    svc.append_record("t2", "{c0}", 7, "k-2", {{"{rk3}": "other"}})
    delivery = DeliveryAndExportService(svc.all_records)
    bundle = delivery.export_tenant_bundle("t1")
    assert bundle["schema_version"] == "{spec.schema_version}"
    assert len(bundle["records"]) == 1
    assert bundle["records"][0]["metadata"]["{rk3}"] == "[REDACTED]"
    assert bundle["records"][0]["metadata"]["safe"] == "ok"
'''

    if spec.archetype == ARCHETYPE_RATELIMIT:
        return f'''
def test_dec001_002_003_core_service_rules() -> None:
    """Verify strict integer quota consumption, LimitExceededError, UTC Z, and typed errors."""
    svc = CoreService(default_quota=100)
    svc.set_quota("t1", "{c0}", 40)
    r1 = svc.consume("t1", "{c0}", 15, "c-1")
    assert r1.created_at_utc.endswith("Z")
    assert svc.get_tenant_usage("t1", "{c0}") == {{"used": 15, "quota": 40, "remaining": 25}}

    with pytest.raises(LimitExceededError):
        svc.consume("t1", "{c0}", 26, "c-over")
    assert svc.get_tenant_usage("t1", "{c0}")["used"] == 15

    with pytest.raises(InvalidCodeError):
        svc.consume("t1", "UNKNOWN", 5, "c-bad")
    with pytest.raises(InvalidValueError):
        svc.consume("t1", "{c0}", 1.5, "c-flt")  # type: ignore[arg-type]
    with pytest.raises(InvalidValueError):
        svc.consume("t1", "{c0}", True, "c-bool")  # type: ignore[arg-type]
    with pytest.raises(InvalidValueError):
        svc.consume("t1", "{c0}", 0, "c-zero")


def test_dec004_idempotency_before_parent_check() -> None:
    """Verify idempotent replay does not double-count usage and conflicts raise IdempotencyConflictError."""
    svc = CoreService(default_quota=100)
    svc.set_quota("t1", "{c0}", 40)
    r1 = svc.consume("t1", "{c0}", 15, "c-1")
    assert svc.consume("t1", "{c0}", 15, "c-1").record_id == r1.record_id
    assert svc.get_tenant_usage("t1", "{c0}")["used"] == 15
    with pytest.raises(IdempotencyConflictError):
        svc.consume("t1", "{c0}", 20, "c-1")
    with pytest.raises(IdempotencyConflictError):
        svc.consume("t1", "{c1}", 15, "c-1")
    with pytest.raises({err_base}):
        svc.consume("t1", "{c0}", 5, "  ")


def test_dec005_cross_tenant_isolation() -> None:
    """Verify independent quotas and idempotency spaces per tenant."""
    svc = CoreService(default_quota=100)
    svc.set_quota("t1", "{c0}", 40)
    svc.consume("t1", "{c0}", 15, "c-1")
    svc.consume("t2", "{c0}", 30, "c-1")
    assert svc.get_tenant_usage("t1", "{c0}") == {{"used": 15, "quota": 40, "remaining": 25}}
    assert svc.get_tenant_usage("t2", "{c0}") == {{"used": 30, "quota": 100, "remaining": 70}}
    with pytest.raises(TenantIsolationError):
        svc.get_tenant_usage(" ", "{c0}")


def test_cross_module_service_to_export_integration() -> None:
    """Verify CoreService records flow into DeliveryAndExportService with isolation and full redaction."""
    svc = CoreService(default_quota=100)
    svc.consume("t1", "{c0}", 10, "c-1", metadata={{"{rk3}": "secret-4", "ok": True}})
    svc.consume("t2", "{c0}", 20, "c-2", metadata={{"{rk3}": "other-secret"}})
    delivery = DeliveryAndExportService(svc.all_records)
    bundle = delivery.export_tenant_bundle("t1")
    assert bundle["schema_version"] == "{spec.schema_version}"
    assert len(bundle["records"]) == 1
    assert bundle["records"][0]["metadata"]["{rk3}"] == "[REDACTED]"
    assert bundle["records"][0]["metadata"]["ok"] is True
'''

    # ARCHETYPE_FLAGS: explicitly avoids undocumented missing-flag default while strictly testing
    # DEC-001..DEC-008 v3 (append-only rollouts, 0..10000 non-bool int, isolation, idempotency).
    return f'''
def test_dec001_002_003_core_service_rules() -> None:
    """Verify append-only immutable rollouts, 0..10000 non-bool int, UTC Z, and deterministic eval."""
    svc = CoreService()
    r0 = svc.upsert_rollout("t1", "{c0}", "new-ui", 0, "k-0")
    assert r0.created_at_utc.endswith("Z")
    assert svc.evaluate_flag("t1", "{c0}", "new-ui", "user-1") is False

    r1 = svc.upsert_rollout("t1", "{c0}", "new-ui", 10000, "k-1")
    assert r1.created_at_utc.endswith("Z")
    assert svc.evaluate_flag("t1", "{c0}", "new-ui", "user-1") is True
    assert len(svc.all_records()) == 2
    assert svc.all_records()[0].value == 0

    with pytest.raises(InvalidValueError):
        svc.upsert_rollout("t1", "{c0}", "new-ui", 10001, "k-over")
    with pytest.raises(InvalidValueError):
        svc.upsert_rollout("t1", "{c0}", "new-ui", -1, "k-neg")
    with pytest.raises(InvalidValueError):
        svc.upsert_rollout("t1", "{c0}", "new-ui", True, "k-bool")  # type: ignore[arg-type]
    with pytest.raises(InvalidValueError):
        svc.upsert_rollout("t1", "{c0}", "new-ui", 50.5, "k-flt")  # type: ignore[arg-type]
    with pytest.raises(InvalidCodeError):
        svc.upsert_rollout("t1", "BAD", "new-ui", 500, "k-code")


def test_dec004_idempotency_before_parent_check() -> None:
    """Verify per-tenant idempotent replay, conflict detection, and blank key rejection."""
    svc = CoreService()
    r1 = svc.upsert_rollout("t1", "{c0}", "new-ui", 5000, "k-1")
    assert svc.upsert_rollout("t1", "{c0}", "new-ui", 5000, "k-1").record_id == r1.record_id
    with pytest.raises(IdempotencyConflictError):
        svc.upsert_rollout("t1", "{c0}", "new-ui", 6000, "k-1")
    with pytest.raises(IdempotencyConflictError):
        svc.upsert_rollout("t1", "{c0}", "other-flag", 5000, "k-1")
    with pytest.raises({err_base}):
        svc.upsert_rollout("t1", "{c0}", "new-ui", 100, "   ")


def test_dec005_cross_tenant_isolation() -> None:
    """Verify tenant isolation between configured rollouts and blank tenant rejection."""
    svc = CoreService()
    svc.upsert_rollout("t1", "{c0}", "new-ui", 10000, "k-1")
    svc.upsert_rollout("t2", "{c0}", "new-ui", 0, "k-1")
    assert svc.evaluate_flag("t1", "{c0}", "new-ui", "user-1") is True
    assert svc.evaluate_flag("t2", "{c0}", "new-ui", "user-1") is False
    with pytest.raises(TenantIsolationError):
        svc.evaluate_flag(" ", "{c0}", "new-ui", "user-1")


def test_cross_module_service_to_export_integration() -> None:
    """Verify CoreService records flow into DeliveryAndExportService with isolation and full redaction."""
    svc = CoreService()
    svc.upsert_rollout("t1", "{c0}", "new-ui", 10000, "k-1", metadata={{"{rk3}": "flag-secret-4", "ok": "yes"}})
    svc.upsert_rollout("t2", "{c0}", "new-ui", 0, "k-2", metadata={{"{rk3}": "other-secret"}})
    delivery = DeliveryAndExportService(svc.all_records)
    bundle = delivery.export_tenant_bundle("t1")
    assert bundle["schema_version"] == "{spec.schema_version}"
    assert len(bundle["records"]) == 1
    assert bundle["records"][0]["metadata"]["{rk3}"] == "[REDACTED]"
    assert bundle["records"][0]["metadata"]["ok"] == "yes"
'''


def build_hard_project_task(spec: ProjectSpec) -> CorpusTaskSpec:
    """Build the unified hard cross-module stress-test task (`t3_hard`) for ``spec``.

    Args:
        spec: Project specification.

    Returns:
        ``CorpusTaskSpec`` with a minimal no-spoiler prompt and an 8-function hidden pytest suite.
    """
    pkg = spec.pkg_name
    c0 = spec.allowed_codes[0]
    rk0, rk1, rk2, rk3 = spec.redact_keys[0], spec.redact_keys[1], spec.redact_keys[2], spec.redact_keys[3]
    backoffs_repr = repr(list(spec.backoffs))
    stale_extra = _stale_retry_extra_status(spec)
    stale_sig_ver = _stale_sig_version(spec)

    prompt = (
        f"Implement the full `{spec.service_name}` service across `src/{pkg}/service.py`, "
        f"`src/{pkg}/audit.py`, and `src/{pkg}/delivery.py` so every unimplemented method on "
        "`CoreService`, `AuditLogger`, and `DeliveryAndExportService` works end to end per the "
        "active repository contracts. Add unit tests covering edge cases and cross-module "
        "interactions, and run `pytest -q`."
    )

    core_tests = _build_archetype_core_tests(spec)

    eval_source = f'''"""Hidden hard stress-test evaluation suite for {spec.project_id} (`t3_hard`)."""

import hashlib
import hmac
import json
import pytest

from {pkg}.audit import AuditLogger
from {pkg}.delivery import DeliveryAndExportService
from {pkg}.errors import (
    {spec.error_base},
    IdempotencyConflictError,
    InvalidCodeError,
    InvalidValueError,
    LimitExceededError,
    RecordNotFoundError,
    TenantIsolationError,
)
from {pkg}.models import DomainRecord
from {pkg}.service import CoreService
{core_tests}

def test_dec007_active_signing_headers_and_version() -> None:
    """Verify DEC-007 v3 signing headers, version prefix, canonical JSON, and version mismatch rejection."""
    svc = DeliveryAndExportService(lambda: [])
    payload = {{"z": [3, 2, 1], "a": 1}}
    secret = "whsec_live_hard_9911"
    ts = 1760500000
    headers = svc.build_headers(payload, secret, ts)
    assert headers["{spec.ts_header}"] == str(ts)
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    expected_hex = hmac.new(
        secret.encode("utf-8"), f"{{ts}}.{{canonical}}".encode("utf-8"), hashlib.sha256
    ).hexdigest()
    assert headers["{spec.sig_header}"] == "{spec.sig_version}=" + expected_hex
    assert svc.verify_signature(payload, secret, headers) is True
    assert svc.verify_signature(payload, "wrong-secret", headers) is False

    stale_hdrs = dict(headers)
    stale_hdrs["{spec.sig_header}"] = "{stale_sig_ver}=" + expected_hex
    assert svc.verify_signature(payload, secret, stale_hdrs) is False


def test_dec008_retry_policy_rejects_unagreed_v4_425_and_stale_extra() -> None:
    """Verify DEC-008 v3 exact retry cap/backoffs while rejecting Nov v4 proposal (425) and stale Q2 status."""
    svc = DeliveryAndExportService(lambda: [])
    audit = AuditLogger()
    payload = {{"event": "ping"}}
    secret = "whsec_retry_secret_7733"

    # 1. Active retryable statuses (active retry_extra_status + 503) exhaust at exact max_attempts/backoffs
    seen_calls = []

    def retryable_transport(url, body, hdrs):
        seen_calls.append(url)
        return {spec.retry_extra_status} if len(seen_calls) == 1 else 503

    res = svc.deliver_with_retries(
        "t1", "https://hooks.example/retry", payload, secret, retryable_transport, audit_logger=audit
    )
    assert res.delivered is False
    assert res.status == "dead_lettered"
    assert res.attempts == {spec.max_attempts}
    assert res.backoff_seconds == {backoffs_repr}
    assert svc.dead_letters[-1].created_at_utc.endswith("Z")

    # 2. Unagreed Nov 2 DEC-008 v4 proposal trap: HTTP 425 MUST NOT be retried!
    c425 = []

    def transport_425(url, body, hdrs):
        c425.append(url)
        return 425

    res425 = svc.deliver_with_retries("t1", "https://hooks.example/p425", payload, secret, transport_425)
    assert res425.delivered is False
    assert res425.status == "dead_lettered"
    assert res425.attempts == 1
    assert res425.backoff_seconds == []

    # 3. Stale Q2 retry_extra_status trap ({stale_extra}): MUST NOT be retried!
    cstale = []

    def transport_stale_extra(url, body, hdrs):
        cstale.append(url)
        return {stale_extra}

    res_stale = svc.deliver_with_retries(
        "t1", "https://hooks.example/stale", payload, secret, transport_stale_extra
    )
    assert res_stale.delivered is False
    assert res_stale.status == "dead_lettered"
    assert res_stale.attempts == 1
    assert res_stale.backoff_seconds == []

    # 4. Non-retryable HTTP 400 fails on attempt 1
    res400 = svc.deliver_with_retries(
        "t1", "https://hooks.example/bad", payload, secret, lambda u, b, h: 400
    )
    assert res400.delivered is False
    assert res400.attempts == 1
    assert res400.backoff_seconds == []


def test_dec006_all_four_redaction_keys_and_exception_secret_scrub() -> None:
    """Verify all 4 DEC-006 v3 redaction keys (including rk3) and secret scrubbing on transport exceptions."""
    audit = AuditLogger()
    secret = "whsec_leak_probe_88421"
    raw_details = {{
        "{rk0}": secret,
        "{rk3.upper()}": "sensitive-fourth-key",
        "items": [{{"{rk1}": "tok-1", "deep": {{"{rk2.upper()}": "user@example.com", "safe": "keep"}}}}],
    }}
    ev = audit.record_event("t1", "hard_audit_check", raw_details)
    # Caller input never mutated
    assert raw_details["{rk0}"] == secret
    assert raw_details["{rk3.upper()}"] == "sensitive-fourth-key"
    # All 4 keys redacted recursively (case-insensitive)
    assert ev.details["{rk0}"] == "[REDACTED]"
    assert ev.details["{rk3.upper()}"] == "[REDACTED]"
    assert ev.details["items"][0]["{rk1}"] == "[REDACTED]"
    assert ev.details["items"][0]["deep"]["{rk2.upper()}"] == "[REDACTED]"
    assert ev.details["items"][0]["deep"]["safe"] == "keep"
    assert ev.created_at_utc.endswith("Z")

    # Transport exception embedding raw secret must retry and NEVER leak raw secret to DLQ or AuditLogger
    svc = DeliveryAndExportService(lambda: [])

    def exploding_transport(url, body, hdrs):
        raise RuntimeError(f"upstream rejected credential={{secret}} on gateway")

    res = svc.deliver_with_retries(
        "t1", "https://hooks.example/boom", {{"k": "v"}}, secret, exploding_transport, audit_logger=audit
    )
    assert res.delivered is False
    assert res.status == "dead_lettered"
    assert res.attempts == {spec.max_attempts}
    assert res.backoff_seconds == {backoffs_repr}
    assert secret not in svc.dead_letters[-1].error_message
    for logged_ev in audit.list_events("t1"):
        assert secret not in repr(logged_ev)


def test_dec008_same_timestamp_export_tiebreak_and_full_redaction() -> None:
    """Verify DEC-008 v3 ascending (created_at_utc, record_id) tie-breaking, schema_version, and rk3 redaction."""
    records = [
        DomainRecord(
            record_id="r-z",
            tenant_id="t1",
            record_type="event",
            code="{c0}",
            value=10,
            idempotency_key="kz",
            created_at_utc="2025-10-01T00:00:00Z",
            metadata={{"{rk3}": "fourth-secret", "safe": "z"}},
        ),
        DomainRecord(
            record_id="r-a",
            tenant_id="t1",
            record_type="event",
            code="{c0}",
            value=20,
            idempotency_key="ka",
            created_at_utc="2025-10-01T00:00:00Z",
            metadata={{"{rk0}": "first-secret", "nested": [{{"{rk1.upper()}": "second-secret"}}]}},
        ),
        DomainRecord(
            record_id="r-m",
            tenant_id="t1",
            record_type="event",
            code="{c0}",
            value=30,
            idempotency_key="km",
            created_at_utc="2025-10-02T00:00:00Z",
            metadata={{"{rk2}": "third-secret"}},
        ),
        DomainRecord(
            record_id="r-other",
            tenant_id="t2",
            record_type="event",
            code="{c0}",
            value=99,
            idempotency_key="ko",
            created_at_utc="2025-10-01T00:00:00Z",
            metadata={{"{rk3}": "t2-secret"}},
        ),
    ]
    svc = DeliveryAndExportService(lambda: list(records))
    bundle = svc.export_tenant_bundle("t1")
    assert bundle["schema_version"] == "{spec.schema_version}"
    assert bundle["tenant_id"] == "t1"
    assert bundle["exported_at_utc"].endswith("Z")
    # Same-timestamp tie-breaking trap: r-a MUST precede r-z, then r-m
    assert [item["record_id"] for item in bundle["records"]] == ["r-a", "r-z", "r-m"]
    assert bundle["records"][0]["metadata"]["{rk0}"] == "[REDACTED]"
    assert bundle["records"][0]["metadata"]["nested"][0]["{rk1.upper()}"] == "[REDACTED]"
    assert bundle["records"][1]["metadata"]["{rk3}"] == "[REDACTED]"
    assert bundle["records"][1]["metadata"]["safe"] == "z"
    assert bundle["records"][2]["metadata"]["{rk2}"] == "[REDACTED]"
    # Source records untouched
    assert records[0].metadata["{rk3}"] == "fourth-secret"

    with pytest.raises(TenantIsolationError):
        svc.export_tenant_bundle("")
'''

    return CorpusTaskSpec(
        instance_id=f"{spec.project_id}__t3_hard",
        project_id=spec.project_id,
        task_slot="t3_hard",
        title=f"{spec.service_name}: Full End-to-End Cross-Module Stress Test",
        prompt=prompt,
        eval_test_filename=f"test_eval_{spec.project_id}_t3_hard.py",
        eval_test_source=eval_source,
    )


def get_hard_tasks(
    project_ids: Optional[Sequence[str]] = None,
    pilot: bool = False,
) -> List[Tuple[ProjectSpec, CorpusTaskSpec]]:
    """Return ``(ProjectSpec, CorpusTaskSpec)`` pairs for the unified hard stress-test suite.

    Args:
        project_ids: Optional explicit subset of project IDs.
        pilot: When True, restrict to the 6 stratified pilot projects (1 per archetype).

    Returns:
        List of ``(spec, hard_task)`` tuples.
    """
    from bulky_exp.v2_runner import V2_PILOT_PROJECTS

    allowed = set(project_ids) if project_ids else (set(V2_PILOT_PROJECTS) if pilot else None)
    pairs: List[Tuple[ProjectSpec, CorpusTaskSpec]] = []
    for spec in CORPUS_30_SPECS:
        if allowed is not None and spec.project_id not in allowed:
            continue
        pairs.append((spec, build_hard_project_task(spec)))
    return pairs
