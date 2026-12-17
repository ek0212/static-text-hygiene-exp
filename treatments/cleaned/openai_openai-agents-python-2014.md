## Local workflow

Run all Python commands via `uv run python ...`. See `Makefile` for all developer targets.

1. Format, lint, and type-check changes:

   ```bash
   make format
   make lint
   make mypy
   ```

2. Run tests:

   ```bash
   make tests
   ```

   Run a single test with `uv run pytest -s -k <test_name>`.

3. For documentation changes, verify the docs build with `make build-docs`.

## Snapshot tests

Some tests rely on inline snapshots (see `tests/README.md`):

```bash
make snapshots-fix      # update existing snapshots
make snapshots-create   # create new snapshots
```

Run `make tests` again after updating snapshots to ensure they pass.

## Style notes

- Write comments as full sentences and end them with a period.

## Pull request expectations

- Follow `.github/PULL_REQUEST_TEMPLATE/pull_request_template.md`.
- Update documentation for public API changes.
- Write concise commit messages in the imperative mood, preferring small, focused commits.
