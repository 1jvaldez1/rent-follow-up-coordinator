# Extraction evaluation: claude-haiku-5-5 / extract-v1.1

Run 2026-12-03T18:25:22 · provider anthropic · 38 threads sent · 94,934 input + 12,803 output tokens · cost $0.0159 · 81 s

## Firm promises (NFR-08: precision ≥ 95%, recall ≥ 85%, amount and date both correct)

| Language | Expected | Proposed | Correct | Precision | Recall | Extraction |
|---|---|---|---|---|---|---|
| en | 10 | 9 | 9 | 100% | 90% | on |
| es | 10 | 9 | 9 | 100% | 90% | on |

## All types (type on the right thread; amounts and dates not checked)

| Language | Type | Expected | Proposed | Correct | Precision | Recall |
|---|---|---|---|---|---|---|
| en | firm promise | 10 | 9 | 9 | 100% | 90% |
| en | unclear promise | 7 | 9 | 7 | 78% | 100% |
| en | reason note | 5 | 6 | 4 | 67% | 80% |
| en | payment claim | 4 | 4 | 4 | 100% | 100% |
| en | arrangement claim | 1 | 1 | 1 | 100% | 100% |
| en | sensitive mention | 3 | 4 | 3 | 75% | 100% |
| es | firm promise | 10 | 9 | 9 | 100% | 90% |
| es | unclear promise | 7 | 8 | 6 | 75% | 86% |
| es | reason note | 6 | 6 | 5 | 83% | 83% |
| es | payment claim | 4 | 4 | 4 | 100% | 100% |
| es | arrangement claim | 1 | 1 | 1 | 100% | 100% |
| es | sensitive mention | 4 | 4 | 3 | 75% | 75% |

## Firm-promise errors

- Missed: EN06 expected $1,150 on 2026-11-25 (SMS00008)
- Missed: ES06 expected $2,075 on 2026-11-25 (SMS00032)
