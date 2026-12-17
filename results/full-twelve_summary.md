# Copilot CLI Pilot `full-twelve`: exploratory results

12 tasks x 3 arms.

| Comparison | Both pass | Both fail | Only first | Only second | Unscored |
|---|---|---|---|---|---|
| cleaned vs original | 10 | 2 | 0 | 0 | 0 |
| cleaned vs none | 10 | 2 | 0 | 0 | 0 |
| original vs none | 10 | 2 | 0 | 0 | 0 |

| Arm | Resolved | Mean prompt tokens | Mean output tokens | Mean turns | Mean tool calls | Mean wall (s) | Mean violations | Compliance |
|---|---|---|---|---|---|---|---|---|
| original | 10/12 | 83543 | 33522 | 44.7 | 70.0 | 392.7 | 0.0 | 100.0% |
| cleaned | 10/12 | 81027 | 33056 | 45.0 | 68.8 | 383.6 | 0.0 | 100.0% |
| none | 10/12 | 82425 | 33395 | 44.8 | 70.9 | 381.4 | 0.08 | 97.7% |

Exploratory pilot: use these paired results to inspect failure modes and size a larger study.
