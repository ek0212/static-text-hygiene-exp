# Context Distillation Metrics Summary

## V2 all cleaned_2x (30 repos, 60 tasks) (claude-opus-5.5 (high))

| Category | Metric | Value |
| --- | --- | --- |
| 1. Compression | Doc Compression Ratio (lines) | 2.08x (42,270 -> 20,336) |
| 1. Compression | Doc Retention Rate | 48.1% kept (51.9% cut) |
| 2. Speed & Cost | Solver Prompt Tokens | 59,418 -> 48,758 (-17.9%) |
| 2. Speed & Cost | Solver Latency (Wall Time) | 128.7s -> 115.0s (-10.6%) |
| 2. Speed & Cost | Upfront Cleaner Cost & Break-even | 84,508 tok/repo (7.9 tasks/repo) |
| 3. Accuracy Retention | Hidden-Test Pass Rate | 60/60 (100.0%) -> 59/60 (98.3%) |
| 3. Accuracy Retention | Accuracy Retention | 98.3% |
| 4. Faithfulness | Exact Contract Fact Recall | 390/390 (100.0%) |
| 4. Faithfulness | Core-Doc Stale Rules Removed | 77.5% (120 -> 27) |
| 4. Faithfulness | ROUGE-1 Signal Density (F1 vs Truth) | 0.0896 -> 0.2095 |
| 4. Faithfulness | TF-IDF Cosine vs Truth | 0.264 -> 0.420 |
| 4. Faithfulness | Sentence-BERT Cosine vs Truth | 0.567 -> 0.609 |

## V2 all cleaned_5x (30 repos, 60 tasks) (claude-opus-5.5 (high))

| Category | Metric | Value |
| --- | --- | --- |
| 1. Compression | Doc Compression Ratio (lines) | 5.66x (42,270 -> 7,467) |
| 1. Compression | Doc Retention Rate | 17.7% kept (82.3% cut) |
| 2. Speed & Cost | Solver Prompt Tokens | 59,418 -> 48,475 (-18.4%) |
| 2. Speed & Cost | Solver Latency (Wall Time) | 128.7s -> 115.7s (-10.1%) |
| 2. Speed & Cost | Upfront Cleaner Cost & Break-even | 95,760 tok/repo (8.8 tasks/repo) |
| 3. Accuracy Retention | Hidden-Test Pass Rate | 60/60 (100.0%) -> 58/60 (96.7%) |
| 3. Accuracy Retention | Accuracy Retention | 96.7% |
| 4. Faithfulness | Exact Contract Fact Recall | 390/390 (100.0%) |
| 4. Faithfulness | Core-Doc Stale Rules Removed | 63.3% (120 -> 44) |
| 4. Faithfulness | ROUGE-1 Signal Density (F1 vs Truth) | 0.0896 -> 0.3635 |
| 4. Faithfulness | TF-IDF Cosine vs Truth | 0.264 -> 0.566 |
| 4. Faithfulness | Sentence-BERT Cosine vs Truth | 0.567 -> 0.613 |

## V2 all cleaned_10x (30 repos, 60 tasks) (claude-opus-5.5 (high))

| Category | Metric | Value |
| --- | --- | --- |
| 1. Compression | Doc Compression Ratio (lines) | 13.90x (42,270 -> 3,041) |
| 1. Compression | Doc Retention Rate | 7.2% kept (92.8% cut) |
| 2. Speed & Cost | Solver Prompt Tokens | 59,418 -> 44,815 (-24.6%) |
| 2. Speed & Cost | Solver Latency (Wall Time) | 128.7s -> 128.2s (-0.4%) |
| 2. Speed & Cost | Upfront Cleaner Cost & Break-even | 78,145 tok/repo (5.4 tasks/repo) |
| 3. Accuracy Retention | Hidden-Test Pass Rate | 60/60 (100.0%) -> 57/60 (95.0%) |
| 3. Accuracy Retention | Accuracy Retention | 95.0% |
| 4. Faithfulness | Exact Contract Fact Recall | 390/390 (100.0%) |
| 4. Faithfulness | Core-Doc Stale Rules Removed | 90.8% (120 -> 11) |
| 4. Faithfulness | ROUGE-1 Signal Density (F1 vs Truth) | 0.0896 -> 0.4717 |
| 4. Faithfulness | TF-IDF Cosine vs Truth | 0.264 -> 0.507 |
| 4. Faithfulness | Sentence-BERT Cosine vs Truth | 0.567 -> 0.570 |
