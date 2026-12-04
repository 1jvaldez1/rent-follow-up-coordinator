# Extraction evaluation: claude-sonnet-5-5 / extract-v2

Run 2026-12-03T21:07:27 · provider anthropic · 38 threads sent · 108,842 input + 6,268 output tokens · cost $0.2804 · 75 s

## Firm promises (NFR-08: precision ≥ 95%, recall ≥ 85%, amount and date both correct)

| Language | Expected | Proposed | Correct | Precision | Recall | Extraction |
|---|---|---|---|---|---|---|
| en | 11 | 11 | 11 | 100% | 100% | on |
| es | 11 | 11 | 11 | 100% | 100% | on |

## All types (type on the right thread; amounts and dates not checked)

| Language | Type | Expected | Proposed | Correct | Precision | Recall |
|---|---|---|---|---|---|---|
| en | firm promise | 11 | 11 | 11 | 100% | 100% |
| en | unclear promise | 6 | 7 | 6 | 86% | 100% |
| en | reason note | 5 | 6 | 3 | 50% | 60% |
| en | payment claim | 4 | 4 | 4 | 100% | 100% |
| en | arrangement claim | 1 | 1 | 1 | 100% | 100% |
| en | sensitive mention | 3 | 5 | 3 | 60% | 100% |
| es | firm promise | 11 | 11 | 11 | 100% | 100% |
| es | unclear promise | 6 | 7 | 6 | 86% | 100% |
| es | reason note | 6 | 6 | 6 | 100% | 100% |
| es | payment claim | 4 | 4 | 4 | 100% | 100% |
| es | arrangement claim | 1 | 1 | 1 | 100% | 100% |
| es | sensitive mention | 4 | 5 | 4 | 80% | 100% |
