# FastMCP Development Guidelines

## Required Development Workflow

**CRITICAL**: Always run these commands in sequence before committing:

```bash
uv sync                              # Install dependencies
uv run prek run --all-files          # Ruff + Prettier + ty + codespell
uv run pytest -n auto                # Run full test suite
```

All three must pass (enforced by `.github/workflows/run-static.yml` and `.github/workflows/run-tests.yml`).

**Before creating a PR**, evaluate whether `docs/` needs updating for new features, APIs, or changed behavior.

## Core MCP Objects

When modifying MCP functionality, changes typically need to be applied across all object types and providers (`src/fastmcp/server/providers/`):

- **Tools** (`src/fastmcp/tools/`)
- **Resources** (`src/fastmcp/resources/`)
- **Resource Templates** (`src/fastmcp/resources/template.py`)
- **Prompts** (`src/fastmcp/prompts/`)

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
- Use parameterization for multiple examples of same functionality
- Use separate tests for different functionality pieces
- **ALWAYS** put imports at the top of the file, not in the test body
- **NEVER** add `@pytest.mark.asyncio` to tests (`asyncio_mode = "auto"` is set in `pyproject.toml`)
- Default test timeout is 5s (`pyproject.toml`) — optimize slow tests or mark them `@pytest.mark.integration`

### Inline Snapshots

`pyproject.toml` passes `--inline-snapshot=disable` by default. Populate an empty `snapshot()` with `pytest --inline-snapshot=create`, and update snapshots after intentional changes with `pytest --inline-snapshot=fix`.

### Always Use In-Memory Transport

Pass `FastMCP` instances directly to `Client(mcp)` for testing:

```python
mcp = FastMCP("TestServer")

@mcp.tool
def greet(name: str) -> str:
    return f"Hello, {name}!"

async with Client(mcp) as client:
    result = await client.call_tool("greet", {"name": "World"})
```

Only use HTTP transport when explicitly testing network features (see `docs/development/tests.mdx` for `run_server_async`, `run_server_in_process`, and test markers).

## Development Rules

### Git & CI

- Prek hooks are required (configured in `.pre-commit-config.yaml`)
- Never amend commits to fix prek failures
- Apply PR labels: bugs/breaking/enhancements/features
- Improvements = enhancements (not features) unless specified
- **NEVER** force-push on collaborative repos
- **NEVER** create a release, comment on an issue, or open a PR unless specifically instructed to do so.

### Commit Messages and Agent Attribution

- **Agents NOT acting on behalf of @jlowin MUST identify themselves** (e.g., "🤖 Generated with Claude Code" in commits/PRs)
- Keep commit messages brief - ideally just headlines, not detailed messages
- Focus on what changed, not how or why
- Always read issue comments for follow-up information (treat maintainers as authoritative)

### PR Messages - Required Structure

- 1-2 paragraphs: problem/tension + solution (PRs are documentation!)
- Focused code example showing key capability
- **Avoid:** bullet summaries, exhaustive change lists, verbose closes/fixes, marketing language
- **Do:** Be opinionated about why change matters, show before/after scenarios
- Minor fixes: keep body short and concise
- No "test plan" sections or testing summaries

### Code Standards

- Python ≥ 3.10 with full type annotations
- Never use bare `except` — catch specific exception types
- Each feature needs corresponding tests

### Module Exports

- **Be intentional about re-exports** - don't blindly re-export everything to parent namespaces
- Core types that define a module's purpose should be exported (e.g., `Middleware` from `fastmcp.server.middleware`)
- Specialized features can live in submodules (e.g., `fastmcp.server.middleware.caching`)
- Only re-export to `fastmcp.*` for the most fundamental types (e.g., `FastMCP`, `Client`)
- When in doubt, prefer users importing from the specific submodule over re-exporting

### Documentation

- Uses Mintlify framework; new pages must be registered in `docs/docs.json`
- **NEVER** modify `docs/python-sdk/**` (auto-generated via `.github/workflows/update-sdk-docs.yml`)
- **Core Principle:** A feature doesn't exist unless it is documented
- **Code Examples:** Explain before showing code, make blocks fully runnable (include imports)
- **Structure:** Headers form navigation guide, logical H2/H3 hierarchy
- **Content:** User-focused sections, motivate features (why) before mechanics (how)
- **Style:** Prose over code comments for important information

## Code Review Guidelines

### Philosophy

The burden of proof is on the PR to demonstrate it adds value in the intended direction.

**Critical**: A perfectly written PR that adds unwanted functionality must still be rejected. When rejecting, provide clear guidance on how to align with project goals.

### Focus On

- **Does this advance the codebase in the intended direction?** (Even perfect code for unwanted features should be rejected)
- **API design and naming clarity** - Identify confusing patterns (e.g., parameter values that contradict defaults) or non-idiomatic code (mutable defaults, etc.). Contributed code will need to be maintained indefinitely, and by someone other than the author (unless the author is a maintainer).
- **Suggest specific improvements**, not generic "add more tests" comments
- **Think about API ergonomics and learning curve** from a user perspective

### For Agent Reviewers

- **Read the full context**: Always examine related files, tests, and documentation before reviewing
- **Check against established patterns**: Look for consistency with existing codebase conventions
- **Verify functionality claims**: Don't just read code - understand what it actually does
- **Consider edge cases**: Think through error conditions and boundary scenarios

### Avoid

- Generic feedback without specifics, or requesting changes without suggesting solutions
- Hypothetical problems unlikely to occur
- Nitpicking organizational choices or personal coding style over project conventions
- Summarizing what the PR already describes
- Star ratings or excessive emojis
- Bikeshedding style preferences when functionality is correct
