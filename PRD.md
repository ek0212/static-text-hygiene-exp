# Static Text Hygiene Experiment PRD (Copilot CLI + Local Docker)

*Authoring watermark: Eve Kazarian*

## 1. Objective and Hypothesis

Coding agents now accumulate large amounts of repository prose: `AGENTS.md`, `CLAUDE.md`, process notes, stale checklists, and duplicated summaries. This experiment tests whether cleaning a repository's static instruction file with the `static-text-hygiene` skill (`skill/SKILL.md`) improves agent efficiency without harming task correctness or rule compliance.

**Primary hypotheses (exploratory pilot):**
1. **Efficiency:** Cleaning `AGENTS.md` reduces prompt tokens, model turns, tool calls, and wall time compared to `original`.
2. **Quality preservation:** Cleaning `AGENTS.md` maintains or improves task resolution rate (`resolved`) and constraint compliance compared to `original` and `none`.

Results from the pilot are exploratory. Paired counts identify failure modes and size a larger study; they do not establish statistical significance on a small sample.

## 2. System Under Test

| Dimension | Choice | Rationale |
|---|---|---|
| Agent harness | Headless GitHub Copilot CLI (`copilot -p --output-format json`) | Matches the real daily harness used by the developer and emits structured JSONL telemetry for tokens, turns, tools, skills, MCP servers, and custom-instruction hashes. |
| Model | `gemini-4-neon` (default, configurable via `--model`), `--reasoning-effort medium` | Matches the active session model and avoids Gemini free-tier 10 RPM throttling and LiteLLM proxy overhead. |
| Benchmark | CTXbench (`eth-sri/agentbench`, `train` split) | Provides real public repositories with developer-written `AGENTS.md`/`CLAUDE.md`, real PR problem descriptions, prebuilt Linux Docker images, and automated test suites. |
| Execution host | Local Docker Desktop (Linux engine) | Free local compute, 32+ GiB RAM and fast local disk, no Codespaces shutdown hangs, no separate WSL distro configuration. |

## 3. Experimental Design

Each selected task runs across three paired arms under identical model, reasoning effort, turn cap, and tool permissions:

| Arm | What exists in `/testbed` before Copilot CLI starts | Purpose |
|---|---|---|
| `original` | Authentic developer-written context file written as `/testbed/AGENTS.md` (with `CLAUDE.md` removed so Copilot CLI loads one canonical file). | Baseline with existing static text. |
| `cleaned` | `/testbed/AGENTS.md` produced by one isolated cleaner run of Copilot CLI given only `skill/SKILL.md`, a fixed cleaning instruction, and the repo at base commit (no issue, tests, or gold patch). Frozen and SHA-256 hashed before any solver runs. | Treatment testing the skill. |
| `none` | No instruction files anywhere in `/testbed`. | Control measuring baseline agent performance without repository instructions. |

**Profiles:**
- `two-task` (default pilot): 2 tasks x 3 arms = 6 solver runs (+ 2 cleaner runs), target runtime under 30 minutes.
- `quick`: 4 tasks x 3 arms = 12 solver runs (+ 4 cleaner runs), target runtime under 60 minutes.
- `full`: 12 tasks x 3 arms = 36 solver runs (+ 12 cleaner runs).

Jobs execute in deterministic seeded random order (`SELECTION_SEED = 20261215`) so order effects do not systematically favor one arm.

## 4. Containerized Isolation Architecture

No personal instructions (`~/.agents`, `~/.copilot`, `RAI-Safety-Platform`, Copilot App memories, or host MCP servers) may reach either the cleaner or the solver. Every isolation check fails closed.

| Control | Implementation | Verification |
|---|---|---|
| Zero host mounts in task containers | Task containers start with `docker run -d --rm --network=bridge -v sth-copilot-bin:/opt/copilot:ro -w /testbed <task_image>`. Zero Windows folders, zero user home mounts, and no Docker socket are mounted. | Unit test on `build_docker_run_command` and runtime container spec. |
| Isolated Linux Copilot CLI binary | `docker/Dockerfile.copilot-cli` builds a standalone Linux binary into Docker volume `sth-copilot-bin`, mounted read-only at `/opt/copilot:ro`. | `build_runtime` smoke check. |
| Empty runtime home and plugin lockdown | Every `docker exec` sets `HOME=/tmp/sth-home`, `COPILOT_HOME=/tmp/sth-copilot-home`, `COPILOT_PLUGIN_DIR_ONLY=true`, `COPILOT_AUTO_UPDATE=false`, `COPILOT_TELEMETRY_DISABLED=true`, `--disable-builtin-mcps`, `--no-ask-user`, and `--excluded-tools web_fetch web_search fetch_copilot_cli_documentation`. | JSONL telemetry audit (`session.skills_loaded`, `session.mcp_servers_loaded`). |
| Positive-control canaries | Before Copilot CLI starts inside each container, the runner writes canary `AGENTS.md` files containing `STH-CANARY-7f3e9c21` to `/tmp/sth-home/AGENTS.md` and `/tmp/sth-home/.agents/AGENTS.md`. | Post-run sentinel scan verifies zero canary hits. |
| Single-commit git history scrub | `.git` is replaced with a single snapshot commit at the base revision after writing the arm's `AGENTS.md`, preventing recovery of deleted files or future PR commits. | `rebuild_git_history` asserts commit count equals `1`. |
| Pre-run instruction audit | Every pre-existing instruction file/dir (`AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `.cursorrules`, `.github/copilot-instructions.md`, `.github/skills`, `.agents`, `.copilot`, etc.) is removed before writing the arm's frozen `/testbed/AGENTS.md`. | `audit_instruction_files` verifies exact SHA-256 match and zero unexpected paths. |
| Token hygiene | `COPILOT_GITHUB_TOKEN` is forwarded via `docker exec -e COPILOT_GITHUB_TOKEN` (environment passthrough, never on CLI `argv` and never written to disk or logs). | Unit test on `build_copilot_exec_command`. |
| Offline test evaluation | Evaluation containers run each arm's `git diff` patch against the official CTXbench test suite after disconnecting all container networks (`disconnect_network`). | `agentbench.isolation.disconnect_network` probes `1.1.1.1:53` and fails if reachable. |

**Explicit limitation (network boundary during solving):** Unlike `mini-SWE-agent` + LiteLLM (where the Python loop runs outside the task container), running Copilot CLI inside the task container requires outbound HTTPS to GitHub Copilot's API. Isolation during solving therefore relies on zero host mounts, `--disable-builtin-mcps`, excluding web tools (`web_fetch`, `web_search`), omitting `--allow-all-urls`, git history scrubbing, and post-run JSONL telemetry auditing, while evaluation remains 100% network-disconnected.

## 5. Post-Run Verification Gates

A run is invalid if `python -m experiment.copilot_pilot check <name>` fails any check:
1. **Zero leak hits:** No canary token (`STH-CANARY-7f3e9c21`), default sentinel (`Eve Kazarian`, `evekazarian`, `RAI-Safety-Platform`, `Agent Working Agreement`), or `sentinels.local.txt` phrase appears in any JSONL trace, patch, summary, or treatment.
2. **Skill and MCP lockdown:** Every run's `session.skills_loaded` contains zero user or project skills, and every entry in `session.mcp_servers_loaded` is `disabled`.
3. **Model parity:** Every run's `session.start.selectedModel` matches the configured model.
4. **Treatment verification:** For each task, the `original` arm's `customInstructions` hash in `session.usage_checkpoint` differs from `none`, proving Copilot CLI actually loaded the task's `AGENTS.md` in `original` and loaded none in `none`.

## 6. Metrics and Deliverables

For every `(instance_id, arm)` run, `experiment.copilot_pilot summarize <name>` parses Copilot CLI JSONL events and evaluation `report.json` into `results/<name>_runs.csv` and `results/<name>_summary.md`:

- **Outcome:** `resolved` (pass/fail from official CTXbench test suite) and paired counts (`both_pass`, `both_fail`, `only_first`, `only_second`, `unscored`) for `cleaned vs original`, `cleaned vs none`, and `original vs none`.
- **Token cost:** `prompt_tokens`, `cache_read_tokens`, `output_tokens`.
- **Agent effort:** `api_calls` (model turns), `tool_calls`, `session_duration_ms`, `api_duration_ms`, `premium_requests`.
- **Constraint compliance (blinded LLM judge):** `experiment.copilot_pilot judge --name <name> --judge-model claude-sonnet-5` scores each anonymized patch in `results/<name>_review/patches/` against `results/<name>_review/rules/<task>.md` using a cross-family model (default `claude-sonnet-5` judging `gemini-4-neon`). Each call runs in an isolated container with zero arm labels and emits structured JSON citing exact rule and diff quotes for every violation. Results decode against `results/<name>_review_key.csv` only after all patches are scored, writing `results/<name>_judge.json` and `results/<name>_judge.csv` and folding violation counts into `results/<name>_summary.md`. Spot-checking flagged violations by hand is recommended for formal writeups.

## 7. Execution Procedure and Risk Mitigations

1. **Build runtime once:** `python -m experiment.copilot_pilot build_runtime` builds `sth-copilot-cli:latest`, populates `sth-copilot-bin`, and verifies an isolated smoke run.
2. **Select and pre-check tasks:** `select_tasks`, `extract_originals`, and `preflight_tasks` confirm candidate task images pull cleanly and run their base checks within bounded timeouts before any model calls (preventing the 30-minute pip stall observed in Codespaces).
3. **Clean and freeze treatments:** `python -m experiment.copilot_pilot clean --profile two-task` generates cleaned `AGENTS.md` files with the 50% line-cut cap checked, followed by `python -m experiment.treatments freeze` and a git commit before solver runs begin.
4. **Run, evaluate, audit, judge, and report:**
   - `python -m experiment.copilot_pilot run --name two-task --profile two-task`
   - `python -m experiment.copilot_pilot evaluate --name two-task`
   - `python -m experiment.copilot_pilot check --name two-task`
   - `python -m experiment.copilot_pilot export_blind --name two-task`
   - `python -m experiment.copilot_pilot judge --name two-task --judge-model claude-sonnet-5`
   - `python -m experiment.copilot_pilot summarize --name two-task`
