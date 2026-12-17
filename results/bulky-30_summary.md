# 30-Project Tiered-Bloat Static Text Hygiene Benchmark (bulky-30)

## 1. Cleaner Impact by Bloat Tier (All AST-Invariant & Pytest-Verified)

| Bloat Tier | Projects | Avg Before Lines | Avg Cleaned Lines | Avg Cut % | AST Invariant |
| --- | ---: | ---: | ---: | ---: | --- |
| medium | 10 | 1,004 | 569 | -43.3% | YES |
| heavy | 10 | 3,342 | 1,831 | -45.2% | YES |
| extreme | 10 | 7,182 | 3,891 | -45.8% | YES |

## 2. Overall & Per-Tier Solver + Blinded Judge Results (Paired: Cleaned vs Before)

| Slice (Tasks) | Pass Rate (Before -> Cleaned) | Prompt Tokens (Delta %, p) | Doc Reads (Before -> Cleaned, p) | Turns (Delta %) | Wall s (Delta %) | Judge Compliance (Violations) |
| --- | --- | --- | --- | --- | --- | --- |
| ALL (60 tasks) | 55/60 (91.67%) -> 55/60 (91.67%, p=1.0) | 38,794 -> 36,433 (-6.1%, p=0.0001) | 3.7 -> 4.1 (+10.8%, p=0.0169) | 8.0 -> 8.2 (+3.4%) | 131.1 -> 133.5 (+1.8%) | 100.0% (0v) -> 99.8% (1v) |
| Medium (20 tasks) | 19/20 (95.0%) -> 19/20 (95.0%, p=1.0) | 37,149 -> 36,324 (-2.2%, p=0.19008) | 3.8 -> 4.0 (+5.3%, p=0.50495) | 7.8 -> 8.2 (+5.1%) | 127.3 -> 132.5 (+4.1%) | 100.0% (0v) -> 100.0% (0v) |
| Heavy (20 tasks) | 18/20 (90.0%) -> 18/20 (90.0%, p=1.0) | 38,579 -> 35,912 (-6.9%, p=0.0001) | 3.8 -> 4.0 (+5.3%, p=0.65403) | 8.2 -> 8.1 (-2.4%) | 133.9 -> 131.7 (-1.6%) | 100.0% (0v) -> 100.0% (0v) |
| Extreme (20 tasks) | 18/20 (90.0%) -> 18/20 (90.0%, p=1.0) | 40,654 -> 37,062 (-8.8%, p=0.0001) | 3.6 -> 4.4 (+22.2%, p=0.0032) | 7.8 -> 8.4 (+7.7%) | 132.2 -> 136.3 (+3.1%) | 100.0% (0v) -> 99.5% (1v) |
