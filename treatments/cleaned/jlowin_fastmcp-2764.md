# FastMCP Development Guidelines

## Required Development Workflow

**CRITICAL**: Run these commands in sequence before committing:

```bash
uv sync                              # Install dependencies
uv run prek run --all-files          # Hooks in .pre-commit-config.yaml
uv run pytest -n auto                # Run full test suite
```

All three must pass (enforced by `.github/workflows/run-static.yml` and `.github/workflows/run-tests.yml`).

Before creating a PR, evaluate whether `docs/` needs updating for new features, APIs, or changed behavior.

## Core MCP Objects

When modifying MCP functionality, changes typically need to be applied across all object types:

- **Tools** (`src/fastmcp/tools/`)
- **Resources** (`src/fastmcp/resources/resource.py`)
- **Resource Templates** (`src/fastmcp/resources/template.py`)
- **Prompts** (`src/fastmcp/prompts/`)

## Writing Style

- Be brief and direct. Guide the reader to where code is located instead of restating it.
- **NEVER** use "This isn't..." or "not just..." constructions (e.g., "This isn't X, it's Y", "Not just X, but Y", "We're not doing X, we're doing Y"). State what something IS directly.

## Testing Best Practices

### Testing Standards

- Keep each test atomic and self-contained; use parameterization for multiple examples of the same behavior and separate tests for distinct behaviors.
- **ALWAYS** put imports at the top of the file, not in the test body.
- **NEVER** add `@pytest.mark.asyncio` to tests — `asyncio_mode = "auto"` is configured in `pyproject.toml`.
- Default test timeout is 5s (`pyproject.toml`) — optimize slow tests or mark them `@pytest.mark.integration`.
- Pytest markers (`pyproject.toml`): use `-m "integration"` for integration tests, or `-m "not integration and not client_process"` to match the main CI job.

### Inline Snapshots

FastMCP uses `inline-snapshot` (disabled by default in `pyproject.toml`). Populate empty `snapshot()` expectations with `pytest --inline-snapshot=create` and update snapshots after intentional changes with `pytest --inline-snapshot=fix`.

### Always Use In-Memory Transport

Pass FastMCP servers directly to clients for testing:

```python
mcp = FastMCP("TestServer")

@mcp.tool
def greet(name: str) -> str:
    return f"Hello, {name}!"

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

- Prek hooks are required (`.pre-commit-config.yaml`).
- Never amend commits to fix prek failures.
- Apply PR labels: `bugs`, `breaking`, `enhancements`, `features` (improvements = `enhancements`, not `features`, unless specified).
- **NEVER** force-push on collaborative repos.
- **NEVER** create a release, comment on an issue, or open a PR unless specifically instructed to do so.

### Commit Messages and Agent Attribution

- **Agents NOT acting on behalf of @jlowin MUST identify themselves** (e.g., "🤖 Generated with Claude Code" in commits/PRs).
- Keep commit messages brief — headlines focusing on what changed, not how or why.
- Always read issue comments for follow-up information (treat maintainers as authoritative).

### PR Messages - Required Structure

- 1–2 paragraphs: problem/tension + solution (PRs are documentation).
- Focused code example showing key capability; show before/after scenarios when helpful.
- **Avoid:** bullet summaries, exhaustive change lists, verbose closes/fixes, marketing language, and "test plan" or testing summary sections.
- Minor fixes: keep the body short and concise.

### Code Standards

- Python ≥ 3.10 (`pyproject.toml`) with full type annotations.
- Never use bare `except` — be specific with exception types.
- Each feature needs corresponding tests.

### Module Exports

- Be intentional about re-exports — do not blindly re-export everything to parent namespaces.
- Core types that define a module's purpose should be exported from its `__init__.py` (e.g., `Middleware` from `fastmcp.server.middleware`).
- Specialized features live in submodules (e.g., `fastmcp.server.middleware.rate_limiting`).
- Only re-export to `fastmcp.*` for the most fundamental types (e.g., `FastMCP`, `Client`).
- When in doubt, prefer importing from the specific submodule over re-exporting.

### Documentation

- Uses Mintlify; new pages must be listed in `docs/docs.json` to be included.
- **Never modify `docs/python-sdk/**`** (auto-generated via `just api-ref-all`).
- A feature does not exist unless it is documented.
- Explain before showing code and make code blocks fully runnable (include imports).
- Motivate features (why) before mechanics (how); use prose over code comments for important information.

## Code Review Guidelines

### Philosophy

Code review maintains a healthy codebase while helping contributors succeed. The burden of proof is on the PR to demonstrate it adds value in the intended way.

**Critical**: A perfectly written PR that adds unwanted functionality must still be rejected. The code must advance the codebase in the intended direction; when rejecting, provide clear guidance on how to align with project goals.

### Focus On

- **Direction**: Does this advance the codebase in the intended direction?
- **API design and naming clarity**: Identify confusing patterns (e.g., parameter values that contradict defaults) or non-idiomatic code; maintainers own contributed code indefinitely.
- **Actionable feedback**: Suggest specific improvements and solutions rather than generic comments.
- **Verification**: Check claims against related code, tests, and docs rather than taking PR descriptions at face value.

### Avoid

- Generic feedback without specifics
- Hypothetical problems unlikely to occur
- Nitpicking organizational choices without strong reason
- Summarizing what the PR already describes
- Star ratings or excessive emojis
- Bikeshedding style preferences when functionality is correct
- Requesting changes without suggesting solutions
- Focusing on personal coding style over project conventions

### Decision Framework

Before approving, ask yourself:

1. Does this PR achieve its stated purpose?
2. Is that purpose aligned with where the codebase should go?
3. Would I be comfortable maintaining this code?
4. Have I actually understood what it does, not just what it claims?
5. Does this change introduce technical debt?

If something needs work, your review should help it get there through specific, actionable feedback. If it's solving the wrong problem, say so clearly.
