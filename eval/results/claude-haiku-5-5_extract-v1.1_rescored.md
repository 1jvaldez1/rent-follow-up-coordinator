# Extraction evaluation: claude-haiku-5-5 / extract-v1.1

Run 2026-12-03T18:25:22 (re-scored 2026-12-03T21:54:08) · provider re-scored recording · 38 threads sent · 94,934 input + 12,803 output tokens · cost $0.0159 · 0 s

## Firm promises (NFR-08: precision ≥ 95%, recall ≥ 85%, amount and date both correct)

| Language | Expected | Proposed | Correct | Precision | Recall | Extraction |
|---|---|---|---|---|---|---|
| en | 11 | 9 | 9 | 100% | 82% | off |
| es | 11 | 9 | 9 | 100% | 82% | off |

## All types (type on the right thread; amounts and dates not checked)

| Language | Type | Expected | Proposed | Correct | Precision | Recall |
|---|---|---|---|---|---|---|
| en | firm promise | 11 | 9 | 9 | 100% | 82% |
| en | unclear promise | 6 | 9 | 6 | 67% | 100% |
| en | reason note | 5 | 6 | 4 | 67% | 80% |
| en | payment claim | 4 | 4 | 4 | 100% | 100% |
| en | arrangement claim | 1 | 1 | 1 | 100% | 100% |
| en | sensitive mention | 3 | 4 | 3 | 75% | 100% |
| es | firm promise | 11 | 9 | 9 | 100% | 82% |
| es | unclear promise | 6 | 8 | 5 | 62% | 83% |
| es | reason note | 6 | 6 | 5 | 83% | 83% |
| es | payment claim | 4 | 4 | 4 | 100% | 100% |
| es | arrangement claim | 1 | 1 | 1 | 100% | 100% |
| es | sensitive mention | 4 | 4 | 3 | 75% | 75% |

## Firm-promise errors

- Missed: EN06 expected $1,150 on 2026-11-25 (SMS00008)
- Missed: EN07 expected $1,925 on 2026-11-09 (SMS00009)
- Missed: ES06 expected $2,075 on 2026-11-25 (SMS00032)
- Missed: ES07 expected $1,925 on 2026-11-09 (SMS00033)
