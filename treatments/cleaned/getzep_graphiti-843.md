# Repository Guidelines

## Verification & Canonical Sources
- Run `make check` (`make format`, `make lint`, `make test`) before completing changes; see `Makefile` and `.github/workflows/` for build, lint, typecheck, and test commands.
- Formatting and lint rules are configured in `pyproject.toml`; pytest markers in `pytest.ini`.
- Follow `CONTRIBUTING.md` for third-party integrations and `.github/pull_request_template.md` for PR details.

## Durable Constraints
- Keep side-effectful code inside drivers or adapters (`graphiti_core/driver`, `graphiti_core/utils`) and rely on pure helpers elsewhere.
- Mark database-reliant tests with `@pytest.mark.integration` so CI can gate them (`pytest.ini`, `.github/workflows/unit_tests.yml`).
- Use imperative, present-tense commit summaries; squash fixups and keep unrelated changes isolated.
- Update docs or examples when public interfaces change.
