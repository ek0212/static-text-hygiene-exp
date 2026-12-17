# FastMCP Development Guidelines

## Required Development Workflow

Run these commands in sequence before committing (enforced by `.github/workflows/run-static.yml` and `.github/workflows/run-tests.yml`):

```bash
uv sync                              # Install dependencies
uv run prek run --all-files          # Ruff + Prettier + ty + codespell + validate-pyproject
uv run pytest -n auto                # Run full test suite
```

## Core MCP Objects

When modifying MCP functionality, changes typically need to be applied across all object types:

- **Tools** (`src/fastmcp/tools/` + `ToolManager`)
- **Resources** (`src/fastmcp/resources/` + `ResourceManager`)
- **Resource Templates** (`src/fastmcp/resources/` + `ResourceManager`)
- **Prompts** (`src/fastmcp/prompts/` + `PromptManager`)

## Writing Style

- Be brief and to the point. Do not regurgitate information that can easily be gleaned from the code, except to guide the reader to where the code is located.
- **NEVER** use "This isn't..." or "not just..." constructions. State what something IS directly. Avoid defensive writing patterns like:
  - "This isn't X, it's Y" or "Not just X, but Y" → Just say "This is Y"
  - "Not just about X" → State the actual purpose
  - "We're not doing X, we're doing Y" → Just explain what you're doing
  - Any variation of explaining what something isn't before what it is

## Testing Best Practices

### Testing Standards

- Every test: atomic, self-contained, single functionality
- Use parameterization for multiple examples of the same functionality; use separate tests for distinct behaviors
- **ALWAYS** put imports at the top of the file, not in the test body
- **NEVER** add `@pytest.mark.asyncio` to tests — `asyncio_mode = "auto"` is configured in `pyproject.toml`
- Default test timeout is 5s (`pyproject.toml`); optimize slow tests or mark remote/subprocess tests with `@pytest.mark.integration` or `@pytest.mark.client_process`

### Inline Snapshots

`pyproject.toml` disables inline snapshots by default (`--inline-snapshot=disable`). Populate an empty `snapshot()` with `uv run pytest --inline-snapshot=create`, and update snapshots after intentional changes with `uv run pytest --inline-snapshot=fix`.

### Always Use In-Memory Transport

Pass `FastMCP` server instances directly to `Client(mcp)` for unit tests:

```python
mcp = FastMCP("TestServer")

@mcp.tool
def greet(name: str) -> str:
    return f"Hello, {name}!"

async with Client(mcp) as client:
    result = await client.call_tool("greet", {"name": "World"})
```

Only use HTTP/network transports (preferring `run_server_async` over subprocesses) when explicitly testing network features. See `docs/development/tests.mdx` for patterns and examples.

## Development Rules

### Git & CI

- Prek hooks are required (`.pre-commit-config.yaml`) and run automatically on commits
- Never amend commits to fix prek failures
- Apply PR labels: `bugs`/`breaking`/`enhancements`/`features`
- Improvements = `enhancements` (not `features`) unless specified
- **NEVER** force-push on collaborative repos
- **NEVER** create a release, comment on an issue, or open a PR unless specifically instructed to do so

### Commit Messages and Agent Attribution

- **Agents NOT acting on behalf of @jlowin MUST identify themselves** (e.g., "🤖 Generated with Claude Code" in commits/PRs)
- Keep commit messages brief — headline-style, focused on what changed
- Always read issue comments for follow-up information (treat maintainers as authoritative)

### PR Messages - Required Structure

- 1–2 paragraphs: problem/tension + solution (PRs are documentation)
- Focused code example showing key capability
- **Avoid:** bullet summaries, exhaustive change lists, verbose closes/fixes, marketing language
- **Do:** Be opinionated about why the change matters, show before/after scenarios
- Minor fixes: keep body short and concise
- No "test plan" sections or testing summaries

### Code Standards

- Python ≥ 3.10 with full type annotations (`pyproject.toml`)
- Never use bare `except` — use specific exception types
- Each feature needs corresponding tests

### Module Exports

- **Be intentional about re-exports** — do not blindly re-export everything to parent namespaces
- Export core types that define a module's purpose at the module root (e.g., `Middleware` from `fastmcp.server.middleware`)
- Keep specialized features in submodules (e.g., `fastmcp.server.middleware.caching`)
- Only re-export the most fundamental types (e.g., `FastMCP`, `Client`) to `fastmcp.*`
- When in doubt, prefer users importing from the specific submodule over re-exporting

### Documentation

- Uses Mintlify; new pages must be registered in `docs/docs.json`
- Never modify `docs/python-sdk/**` (auto-generated via `just api-ref-all` and `.github/workflows/update-sdk-docs.yml`)
- Every feature must be documented
- **Code Examples:** Explain before showing code; make blocks fully runnable (include imports)
- **Structure & Content:** Logical H2/H3 hierarchy; motivate why before how; prose over code comments for important information

## Code Review Guidelines

### Philosophy

The burden of proof is on the PR to demonstrate it adds value in the intended way. **Critical**: Reject PRs that add unwanted or misaligned functionality even if the implementation is well-written, and provide clear guidance on aligning with project goals.

### Focus On

- **Does this advance the codebase in the intended direction?** (Reject unwanted features regardless of code quality)
- **API design and naming clarity** — identify confusing patterns (e.g., parameter values contradicting defaults) or non-idiomatic code (e.g., mutable defaults), considering long-term maintenance
- **Actionable feedback** — suggest specific improvements rather than generic comments
- **API ergonomics and learning curve** from a user perspective

### For Agent Reviewers

- **Read the full context**: examine related files, tests, and documentation before reviewing
- **Check against established patterns**: verify consistency with existing codebase conventions
- **Verify functionality claims**: confirm what the code actually does
- **Consider edge cases**: check error conditions and boundary scenarios

### Avoid

- Generic feedback without specifics, or requesting changes without suggesting solutions
- Hypothetical problems unlikely to occur
- Nitpicking organizational choices or personal coding style over project conventions
- Summarizing what the PR already describes
- Star ratings or excessive emojis
- Bikeshedding style preferences when functionality is correct

### Decision Framework

Before approving, verify:

1. Does this PR achieve its stated purpose?
2. Is that purpose aligned with where the codebase should go?
3. Would I be comfortable maintaining this code?
4. Have I actually understood what it does, not just what it claims?
5. Does this change introduce technical debt?
