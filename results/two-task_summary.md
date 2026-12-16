# Copilot CLI Pilot `two-task`: exploratory results

2 tasks x 3 arms.

| Comparison | Both pass | Both fail | Only first | Only second | Unscored |
|---|---|---|---|---|---|
| cleaned vs original | 0 | 2 | 0 | 0 | 0 |
| cleaned vs none | 0 | 2 | 0 | 0 | 0 |
| original vs none | 0 | 2 | 0 | 0 | 0 |

| Arm | Resolved | Mean prompt tokens | Mean output tokens | Mean turns | Mean tool calls | Mean wall (s) | Mean violations | Compliance |
|---|---|---|---|---|---|---|---|---|
| original | 0/2 | 33472 | 5636 | 20.5 | 28.5 | 106.0 | 0.0 | 100.0% |
| cleaned | 0/2 | 37146 | 6598 | 18.0 | 27.5 | 113.3 | 0.0 | 100.0% |
| none | 0/2 | 34972 | 5761 | 17.0 | 23.5 | 96.1 | 0.0 | 100.0% |

Exploratory pilot: use these paired results to inspect failure modes and size a larger study.
