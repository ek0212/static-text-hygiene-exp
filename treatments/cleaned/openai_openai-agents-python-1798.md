## Local workflow

1. Format, lint and type‑check your changes:

   ```bash
   make format
   make lint
   make mypy
   ```

2. Run the tests:

   ```bash
   make tests
   ```

   To run a single test, use `uv run pytest -s -k <test_name>`.

3. Build the documentation when changing docs (`make build-docs`). Additional targets (such as `make coverage` and `make check`) are defined in `Makefile`.

All python commands should be run via `uv run python ...`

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

- Use `.github/PULL_REQUEST_TEMPLATE/pull_request_template.md` for PR descriptions and checks.
- Update documentation for any public API changes.
- Commit messages should be concise and written in the imperative mood. Small, focused commits are preferred.
