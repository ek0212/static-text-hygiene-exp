# FastMCP Development Guidelines

FastMCP is a Python ≥ 3.10 framework for Model Context Protocol (MCP) servers and clients. See `pyproject.toml` for dependencies, Python version constraints, and tool configuration.

## Required Development Workflow

Run these commands in sequence before committing (enforced by CI in `.github/workflows/run-static.yml` and `.github/workflows/run-tests.yml`):

```bash
uv sync                              # Install dependencies
uv run prek run --all-files          # Static checks (see .pre-commit-config.yaml)
uv run pytest -n auto                # Full test suite
```

## Core MCP Objects

When modifying MCP functionality, check whether changes must apply across all four object types and their providers:

- **Tools**: `src/fastmcp/tools/`
- **Resources**: `src/fastmcp/resources/resource.py`
- **Resource Templates**: `src/fastmcp/resources/template.py`
- **Prompts**: `src/fastmcp/prompts/`
- **Providers**: `src/fastmcp/server/providers/`

## Writing Style

- Be brief and direct. Do not restate what is obvious from code; point to where the code lives instead.
- **NEVER** use "This isn't..." or "not just..." constructions (e.g., "This isn't X, it's Y", "We're not doing X, we're doing Y"). State what something IS directly.

## Testing Best Practices

See `docs/development/tests.mdx` for full patterns and examples.

### Testing Standards

- Keep every test atomic, self-contained, and focused on a single behavior.
- Use `pytest.mark.parametrize` for multiple cases of the same behavior; use separate tests for distinct behaviors.
- **ALWAYS** put imports at the top of the file, not inside test bodies.
- **NEVER** add `@pytest.mark.asyncio` — `asyncio_mode = "auto"` is configured in `pyproject.toml`.
- Default per-test timeout is 5 seconds (`pyproject.toml`); optimize slow tests or mark them `@pytest.mark.integration`.
- Markers defined in `pyproject.toml`: `integration` and `client_process` (e.g., `uv run pytest -n auto -m "not integration and not client_process"`).

### Inline Snapshots

`pyproject.toml` disables snapshot updates by default (`--inline-snapshot=disable`). Use `inline-snapshot` for complex structures like JSON schemas and API responses:

- Populate empty `snapshot()` calls with `uv run pytest --inline-snapshot=create`.
- Update snapshots after intentional changes with `uv run pytest --inline-snapshot=fix`.

### Always Use In-Memory Transport

Pass FastMCP servers directly to clients for testing:

```python
mcp = FastMCP("TestServer")

@mcp.tool
def greet(name: str) -> str:
    return f"Hello, {name}!"

# Direct connection - no network complexity
async with Client(mcp) as client:
    result = await client.call_tool("greet", {"name": "World"})
```

Only use HTTP transport when explicitly testing network features:

```python
# Network testing only
async with Client(transport=StreamableHttpTransport(server_url)) as client:
    result = await client.ping()
```

## Development Rules

### Git & CI

- Never amend commits to fix `prek` failures.
- **NEVER** force-push on collaborative branches.
- **NEVER** create a release, comment on an issue, or open a PR unless explicitly instructed.
- Apply PR labels: `bugs`, `breaking`, `enhancements`, or `features` (improvements are `enhancements`, not `features`, unless specified).

### Commit Messages and Agent Attribution

- **Agents NOT acting on behalf of @jlowin MUST identify themselves** in commits and PRs (e.g., `"🤖 Generated with Claude Code"`).
- Keep commit messages brief — ideally single-line headlines focusing on what changed, not how or why.
- Always read issue comments for follow-up decisions and treat maintainers as authoritative.

### PR Messages

- Write 1–2 concise paragraphs explaining the problem/tension and solution (PRs serve as documentation).
- Include a focused code example showing the key capability; show before/after scenarios when helpful.
- **Avoid**: bullet summaries, exhaustive change lists, verbose closes/fixes, marketing language, and "test plan" or testing summary sections.
- Keep minor fix descriptions short and direct.

### Code Standards

- Require Python ≥ 3.10 compatibility with full type annotations.
- Never use bare `except` clauses; catch specific exception types.
- Every new feature or behavior change requires corresponding tests.

### Module Exports

- Be intentional about re-exports — do not blindly re-export symbols to parent namespaces.
- Export core types that define a module's purpose (e.g., `Middleware` from `fastmcp.server.middleware`).
- Keep specialized features in submodules (e.g., `fastmcp.server.middleware.caching`).
- Re-export to `fastmcp.*` only for fundamental types (e.g., `FastMCP`, `Client`). When in doubt, prefer submodule imports.

### Documentation

- Docs use Mintlify; register new pages in `docs/docs.json` to include them in navigation.
- **Never modify `docs/python-sdk/**`** — it is auto-generated from source docstrings and type annotations.
- Every user-facing feature must be documented.
- Explain concepts in prose before showing code, use logical H2/H3 structure, motivate why before how, and make code examples complete and runnable (including imports).

## Code Review Guidelines

### Core Criteria

- **Project alignment first**: Reject PRs that add unwanted functionality even if well-written. The burden of proof is on the PR to demonstrate value aligned with FastMCP's direction; when rejecting, explain how to align with project goals.
- **Read full context**: Inspect related code, tests, and docs before reviewing, and verify claims against actual implementation rather than PR text.
- **Focus on maintainability**: Evaluate API design, naming clarity, ergonomics, error handling, edge cases, and long-term maintenance burden (someone else maintains contributed code indefinitely).

### Feedback Standards

- Give specific, actionable feedback with concrete suggestions (e.g., name the missing edge case or ambiguous parameter) instead of generic comments like "add more tests" or "this is confusing".
- Acknowledge good design decisions directly and explain the user or maintenance impact of requested changes.
- **Avoid**: hypothetical problems unlikely to occur, bikeshedding personal style over project conventions, nitpicking without strong reason, summarizing what the PR already describes, star ratings, excessive emojis, and requesting changes without suggesting solutions.

### Decision Framework

Before approving, ask yourself:

1. Does this PR achieve its stated purpose?
2. Is that purpose aligned with where the codebase should go?
3. Would I be comfortable maintaining this code?
4. Have I actually understood what it does, not just what it claims?
5. Does this change introduce technical debt?

### Review Comment Examples

**Good Review Comments:**

❌ "Add more tests"  
✅ "The `handle_timeout` method needs tests for the edge case where timeout=0"

❌ "This API is confusing"  
✅ "The parameter name `data` is ambiguous - consider `message_content` to match the MCP specification"

❌ "This could be better"  
✅ "This approach works but creates a circular dependency. Consider moving the validation to `utils/validators.py`"
