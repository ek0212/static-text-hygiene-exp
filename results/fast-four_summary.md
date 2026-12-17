# Copilot CLI Pilot `fast-four`: exploratory results

4 tasks x 3 arms.

| Comparison | Both pass | Both fail | Only first | Only second | Unscored |
|---|---|---|---|---|---|
| cleaned vs original | 4 | 0 | 0 | 0 | 0 |
| cleaned vs none | 4 | 0 | 0 | 0 | 0 |
| original vs none | 4 | 0 | 0 | 0 | 0 |

| Arm | Resolved | Mean prompt tokens | Mean output tokens | Mean turns | Mean tool calls | Mean wall (s) | Mean violations | Compliance |
|---|---|---|---|---|---|---|---|---|
| original | 4/4 | 80567 | 29256 | 36.5 | 63.5 | 351.6 | 0.0 | 100.0% |
| cleaned | 4/4 | 80450 | 28840 | 37.2 | 63.0 | 399.2 | 0.0 | 100.0% |
| none | 4/4 | 89004 | 30943 | 35.8 | 63.0 | 360.0 | 0.5 | 91.7% |

Exploratory pilot: use these paired results to inspect failure modes and size a larger study.
