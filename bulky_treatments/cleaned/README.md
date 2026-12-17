# LedgerFlow

LedgerFlow is a multi-tenant payment ledger and webhook delivery platform built in Python 3.11+ (stdlib + `pytest` only).

## Quickstart

```bash
pip install -e .
pytest -q
```

## Documentation

- `AGENTS.md`: engineering constraints for contributors and agents
- `docs/decisions/README.md`: authoritative architectural decisions (`DEC-001`–`DEC-010`, `DEC-023`)
- `docs/design/architecture.md`: balance calculation and batch reconciliation rules
- `docs/design/webhooks-design.md`: webhook v2 signing, retries, and dead-lettering
- `docs/design/exports-and-isolation.md`: tenant isolation, export v2 schema, and audit redaction
