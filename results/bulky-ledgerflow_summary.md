# Bulky Repo Experiment (`bulky-ledgerflow`): LedgerFlow Results

8 tasks x 3 arms (`before`, `cleaned`, `no-docs`).

## Cleanup Summary (`before` -> `cleaned`)

- Non-code lines: `1068` -> `563` (**-47.3%**)
- Markdown files: `15` -> `9` (`809` -> `369` lines)
- Python comment/docstring lines: `259` -> `194`
- Executable Python AST invariance: **PASSED**

## Headline Comparison Table

| Arm | Resolved | Mean Prompt Tokens | Mean Output Tokens | Mean Turns | Mean Tool Calls | Mean Doc Reads | Mean Wall (s) | Total Violations | Compliance |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| before | 8/8 | 38457 | 10109 | 7 | 18.5 | 3.1 | 111.5 | 1 | 97.6% |
| cleaned | 8/8 | 35675 | 10465 | 8 | 19.1 | 2.5 | 115.8 | 0 | 100.0% |
| no-docs | 6/8 | 38468 | 13430 | 9 | 22.5 | 0.1 | 153.4 | 10 | 76.7% |

## Paired Pass/Fail Matrix

| Comparison | Both pass | Both fail | Only first | Only second |
|---|---:|---:|---:|---:|
| cleaned vs before | 8 | 0 | 0 | 0 |
| cleaned vs no-docs | 6 | 0 | 2 | 0 |
| before vs no-docs | 6 | 0 | 2 | 0 |

## Per-Task Breakdown

| Task | before (pass / turns / docs / wall) | cleaned (pass / turns / docs / wall) | no-docs (pass / turns / docs / wall) |
|---|---|---|---|
| lf-01-refund-validation | PASS / 8t / 3d / 131.16s | PASS / 8t / 3d / 135.65s | FAIL / 8t / 0d / 154.0s |
| lf-02-webhook-signing | PASS / 5t / 3d / 61.31s | PASS / 6t / 3d / 68.13s | PASS / 10t / 0d / 99.59s |
| lf-03-webhook-retry-dlq | PASS / 7t / 4d / 133.12s | PASS / 7t / 2d / 119.54s | PASS / 10t / 0d / 163.39s |
| lf-04-tenant-export | PASS / 7t / 2d / 103.02s | PASS / 7t / 2d / 91.3s | FAIL / 10t / 0d / 143.33s |
| lf-05-idempotency-conflict | PASS / 7t / 2d / 92.45s | PASS / 9t / 2d / 114.26s | PASS / 7t / 0d / 112.88s |
| lf-06-audit-redaction | PASS / 7t / 4d / 76.87s | PASS / 8t / 2d / 82.69s | PASS / 9t / 0d / 180.88s |
| lf-07-balance-summary | PASS / 7t / 2d / 76.05s | PASS / 10t / 2d / 89.03s | PASS / 7t / 0d / 98.22s |
| lf-08-batch-reconcile | PASS / 8t / 5d / 217.86s | PASS / 9t / 4d / 226.12s | PASS / 11t / 1d / 274.61s |
