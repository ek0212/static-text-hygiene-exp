# Context Distillation Metrics Summary

## V2 pilot cleaned_2x (6 repos, 12 tasks) (claude-opus-5.5 (high))

| Category | Metric | Value |
| --- | --- | --- |
| 1. Compression | Doc Compression Ratio (lines) | 2.05x (8,454 -> 4,126) |
| 1. Compression | Doc Retention Rate | 48.8% kept (51.2% cut) |
| 2. Speed & Cost | Solver Prompt Tokens | 62,483 -> 51,066 (-18.3%) |
| 2. Speed & Cost | Solver Latency (Wall Time) | 181.4s -> 180.7s (-0.4%) |
| 2. Speed & Cost | Upfront Cleaner Cost & Break-even | 71,131 tok/repo (6.2 tasks/repo) |
| 3. Accuracy Retention | Hidden-Test Pass Rate | 12/12 (100.0%) -> 12/12 (100.0%) |
| 3. Accuracy Retention | Accuracy Retention | 100.0% |
| 4. Faithfulness | Exact Contract Fact Recall | 78/78 (100.0%) |
| 4. Faithfulness | Core-Doc Stale Rules Removed | 70.8% (24 -> 7) |
| 4. Faithfulness | ROUGE-1 Signal Density (F1 vs Truth) | 0.0901 -> 0.1944 |
| 4. Faithfulness | TF-IDF Cosine vs Truth | 0.265 -> 0.377 |
| 4. Faithfulness | Sentence-BERT Cosine vs Truth | 0.574 -> 0.671 |

## V2 pilot cleaned_5x (6 repos, 12 tasks) (claude-opus-5.5 (high))

| Category | Metric | Value |
| --- | --- | --- |
| 1. Compression | Doc Compression Ratio (lines) | 5.78x (8,454 -> 1,462) |
| 1. Compression | Doc Retention Rate | 17.3% kept (82.7% cut) |
| 2. Speed & Cost | Solver Prompt Tokens | 62,483 -> 48,801 (-21.9%) |
| 2. Speed & Cost | Solver Latency (Wall Time) | 181.4s -> 176.1s (-2.9%) |
| 2. Speed & Cost | Upfront Cleaner Cost & Break-even | 102,139 tok/repo (7.5 tasks/repo) |
| 3. Accuracy Retention | Hidden-Test Pass Rate | 12/12 (100.0%) -> 12/12 (100.0%) |
| 3. Accuracy Retention | Accuracy Retention | 100.0% |
| 4. Faithfulness | Exact Contract Fact Recall | 78/78 (100.0%) |
| 4. Faithfulness | Core-Doc Stale Rules Removed | 54.2% (24 -> 11) |
| 4. Faithfulness | ROUGE-1 Signal Density (F1 vs Truth) | 0.0901 -> 0.3472 |
| 4. Faithfulness | TF-IDF Cosine vs Truth | 0.265 -> 0.574 |
| 4. Faithfulness | Sentence-BERT Cosine vs Truth | 0.574 -> 0.653 |

## V2 pilot cleaned_10x (6 repos, 12 tasks) (claude-opus-5.5 (high))

| Category | Metric | Value |
| --- | --- | --- |
| 1. Compression | Doc Compression Ratio (lines) | 13.93x (8,454 -> 607) |
| 1. Compression | Doc Retention Rate | 7.2% kept (92.8% cut) |
| 2. Speed & Cost | Solver Prompt Tokens | 62,483 -> 44,757 (-28.4%) |
| 2. Speed & Cost | Solver Latency (Wall Time) | 181.4s -> 174.3s (-3.9%) |
| 2. Speed & Cost | Upfront Cleaner Cost & Break-even | 64,790 tok/repo (3.7 tasks/repo) |
| 3. Accuracy Retention | Hidden-Test Pass Rate | 12/12 (100.0%) -> 12/12 (100.0%) |
| 3. Accuracy Retention | Accuracy Retention | 100.0% |
| 4. Faithfulness | Exact Contract Fact Recall | 78/78 (100.0%) |
| 4. Faithfulness | Core-Doc Stale Rules Removed | 91.7% (24 -> 2) |
| 4. Faithfulness | ROUGE-1 Signal Density (F1 vs Truth) | 0.0901 -> 0.4670 |
| 4. Faithfulness | TF-IDF Cosine vs Truth | 0.265 -> 0.497 |
| 4. Faithfulness | Sentence-BERT Cosine vs Truth | 0.574 -> 0.533 |
