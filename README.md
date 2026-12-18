# Static Text Hygiene Pilot

Tests whether applying the static text hygiene skill (`skill/SKILL.md`) to a repository's agent instruction file changes coding-agent outcomes. mini-SWE-agent solves public [CTXbench](https://huggingface.co/datasets/eth-sri/agentbench) tasks in three arms:

| Arm | Agent receives |
|---|---|
| `original` | The developer-written `AGENTS.md`/`CLAUDE.md` for the task |
| `cleaned` | That file after a sandboxed run of the skill |
| `none` | No context file |

Built on the [AgentBench harness](https://github.com/eth-sri/agentbench) (pinned at `da299c4`, original README in `UPSTREAM_README.md`). Uses the free Gemini API tier. Results from the pilot are exploratory.

## Isolation

Your own agent setup (`~/.agents`, Copilot, Claude, Codex, any `AGENTS.md`) must never reach the cleaner or the agent. The run fails closed if it does.

| Check | Where |
|---|---|
| Host has no personal instruction files, empty mini-swe-agent config, no `MSWEA_CONFIG_DIR` | `gates preflight` |
| Canary `AGENTS.md` files planted in `~`, `~/.agents` and the repo's parent for the whole run; the token must never appear in output | `gates plant_canary`, `gates check` |
| Containers start on `bridge`, then are disconnected from every network before the agent starts, and verified offline | `src/agentbench/isolation.py` |
| Git history replaced by one snapshot commit in every arm, so removed files cannot be recovered | `src/agentbench/isolation.py` |
| Only the arm's frozen, hash-checked context file exists in the container | `src/agentbench/isolation.py`, `src/agentbench/planners/frozen_planner.py` |
| The cleaner sees only the skill, a fixed instruction and the repo at base revision (no issue, patch or tests) | `experiment/clean_treatments.py` |
| Treatments are frozen and committed before any agent run | `experiment/treatments.py` |
| Prompts differ across arms only in the context block; no sentinel phrase in any output | `gates check` |

Add private phrases that must never appear in output to `sentinels.local.txt` (gitignored), one per line.

## Time and cost

Free, within the Gemini free tier. Check your real limits on the [AI Studio rate-limit page](https://aistudio.google.com/rate-limit), then:

```bash
python -m experiment.budget --profile quick --rpm 10 --rpd 500
```

| Profile | Tasks x arms | Step limit at 10 RPM | Estimate at 10 RPM |
|---|---|---|---|
| `quick` (default) | 4 x 3 | 25 | about 55 minutes |
| `full` | 12 x 3 | 83 | about 6 hours, may span days on a low daily quota |

Step limits scale with RPM and are the same in every arm. Free-tier prompts may be used by Google to improve its products; only public task data and the skill text are sent.

## Run

Use a disposable Linux host with Docker (x86), such as a GitHub Codespace from this repo with **dotfiles and Settings Sync turned off**. Use a plain terminal; do not start Copilot, Claude Code, Codex or other coding assistants on the host.

```bash
python -m venv .venv && . .venv/bin/activate && pip install -e . pytest
export GEMINI_API_KEY=...                  # free key from aistudio.google.com, never commit it

python -m experiment.gates preflight
python -m experiment.gates plant_canary    # stays in place until the end

python -m experiment.select_tasks
python -m experiment.extract_originals --profile quick
python -m experiment.clean_treatments --profile quick --rpm 10
python -m experiment.treatments freeze
git add experiment/candidates.json experiment/tasks.json treatments && git commit -m "Freeze treatments"

python -m experiment.run_pilot run --name quick --profile quick --rpm 10
python -m experiment.run_pilot evaluate --name quick
python -m experiment.gates check quick     # any failure invalidates the results

python -m experiment.gates remove_canary
python -m experiment.report summarize quick
python -m experiment.report export_blind quick
```

`run` resumes where it stopped. If the daily quota runs out, it stops; rerun the same command after the quota resets. Copy `results/`, `treatments/` and `output/` off the host, then delete the host.

## Results

- `results/<name>_summary.md`: paired outcomes per comparison, resolution, tokens and steps per arm.
- `results/<name>_runs.csv`: one row per task and arm, including attempts and isolation audit.
- `results/<name>_review/`: blinded patches and each task's original rules for constraint review. Keep `results/<name>_review_key.csv` from reviewers until scoring is done.

## Copilot CLI + Local Docker Runner

See [`PRD.md`](PRD.md) for the headless GitHub Copilot CLI (`gemini-4-neon`) + local Docker Desktop experiment specification. Zero host directories are mounted into task containers, and every run emits verified JSONL telemetry.

```bash
python -m experiment.copilot_pilot build_runtime --model gemini-4-neon
python -m experiment.select_tasks
python -m experiment.extract_originals --profile two-task
python -m experiment.copilot_pilot preflight_tasks --profile two-task
python -m experiment.copilot_pilot clean --profile two-task --model gemini-4-neon
python -m experiment.treatments freeze
python -m experiment.copilot_pilot run --name two-task --profile two-task --model gemini-4-neon
python -m experiment.copilot_pilot evaluate --name two-task
python -m experiment.copilot_pilot check --name two-task --model gemini-4-neon
python -m experiment.copilot_pilot export_blind --name two-task
python -m experiment.copilot_pilot judge --name two-task --judge-model claude-sonnet-5
python -m experiment.copilot_pilot summarize --name two-task
```

## Bulky Repository Experiment v2

Experiment v2 (`bulky-v2`) tests whether a static-text cleanup helps coding agents when stale,
conflicting decisions are embedded in core repository documents. It uses minimal task prompts,
unmarked dated drafts, an authoritative amendment, offline hidden tests, and blinded pairwise
patch judging. V1 (`bulky-30`) remains unchanged.

Run the 6-project calibration pilot before the full corpus:

```bash
python -m bulky_exp.v2_runner clean-all --pilot --model claude-opus-5.5 --reasoning-effort high
python -m bulky_exp.v2_runner run-all --pilot --model claude-opus-5.5 --reasoning-effort high
python -m bulky_exp.v2_runner evaluate-all --pilot --model claude-opus-5.5 --reasoning-effort high
python -m bulky_exp.v2_runner judge-all --pilot --model claude-opus-5.5 --reasoning-effort high
python -m bulky_exp.v2_runner pairwise-judge --pilot --model claude-opus-5.5 --reasoning-effort high
python -m bulky_exp.v2_runner summarize --pilot --model claude-opus-5.5 --reasoning-effort high
```

The pilot contains 12 paired tasks (24 solver runs), one project per archetype and two projects
per bloat tier. Solver outputs are checkpointed under `output/bulky-v2/`; frozen treatments are
under `bulky_v2_treatments/`. Pass `--projects <project_id> ...` to run a specified subset. Once
the pilot shows a meaningful baseline difficulty without a prompt or test leak, omit `--pilot`
to run all 30 projects.

## Tests

```bash
python -m pytest tests
```
