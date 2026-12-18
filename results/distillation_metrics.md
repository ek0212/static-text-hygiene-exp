# Context Distillation Metrics Summary

## V1 bulky-30 (30 repos, 60 tasks) (gemini-4-neon (medium))

| Category | Metric | Value |
| --- | --- | --- |
| 1. Compression | Doc Compression Ratio (lines) | 1.81x (112,010 -> 61,814) |
| 1. Compression | Doc Retention Rate | 55.2% kept (44.8% cut) |
| 2. Speed & Cost | Solver Prompt Tokens | 38,794 -> 36,433 (-6.1%) |
| 2. Speed & Cost | Solver Latency (Wall Time) | 131.1s -> 133.5s (+1.8%) |
| 2. Speed & Cost | Upfront Cleaner Cost & Break-even | 61,856 tok/repo (26.2 tasks/repo) |
| 3. Accuracy Retention | Hidden-Test Pass Rate | 55/60 (91.7%) -> 55/60 (91.7%) |
| 3. Accuracy Retention | Accuracy Retention | 100.0% |
| 4. Faithfulness | Exact Contract Fact Recall | 390/390 (100.0%) |
| 4. Faithfulness | Core-Doc Stale Rules Removed | 100.0% (120 -> 0) |
| 4. Faithfulness | ROUGE-1 Signal Density (F1 vs Truth) | 0.0454 -> 0.0754 |
| 4. Faithfulness | TF-IDF Cosine vs Truth | 0.385 -> 0.356 |
| 4. Faithfulness | Sentence-BERT Cosine vs Truth | 0.549 -> 0.688 |

- Note: Cleaner was capped at 49% max Markdown line deletion, bounding compression below 2x.

## V2 calib2 pilot (6 repos, 12 tasks) (claude-opus-5.5 (high))

| Category | Metric | Value |
| --- | --- | --- |
| 1. Compression | Doc Compression Ratio (lines) | 1.86x (8,036 -> 4,332) |
| 1. Compression | Doc Retention Rate | 53.9% kept (46.1% cut) |
| 2. Speed & Cost | Solver Prompt Tokens | 54,846 -> 47,897 (-12.7%) |
| 2. Speed & Cost | Solver Latency (Wall Time) | 109.0s -> 118.5s (+8.7%) |
| 2. Speed & Cost | Upfront Cleaner Cost & Break-even | 73,976 tok/repo (10.6 tasks/repo) |
| 3. Accuracy Retention | Hidden-Test Pass Rate | 12/12 (100.0%) -> 12/12 (100.0%) |
| 3. Accuracy Retention | Accuracy Retention | 100.0% |
| 4. Faithfulness | Exact Contract Fact Recall | 78/78 (100.0%) |
| 4. Faithfulness | Core-Doc Stale Rules Removed | 91.7% (24 -> 2) |
| 4. Faithfulness | ROUGE-1 Signal Density (F1 vs Truth) | 0.1947 |
| 4. Faithfulness | TF-IDF Cosine vs Truth | 0.395 |
| 4. Faithfulness | Sentence-BERT Cosine vs Truth | 0.616 |

- Note: Cleaner was capped at 49% max Markdown line deletion, bounding compression below 2x.
- Note: Original calib2 before-text files were later replaced by calib3, so V2 before-text similarity is omitted.
