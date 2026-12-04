# Extraction evaluation: claude-sonnet-5-5 / extract-v1.1

Run 2026-12-03T18:26:51 (re-scored 2026-12-03T21:54:08) · provider re-scored recording · 38 threads sent · 94,934 input + 7,535 output tokens · cost $0.2652 · 0 s

## Firm promises (NFR-08: precision ≥ 95%, recall ≥ 85%, amount and date both correct)

| Language | Expected | Proposed | Correct | Precision | Recall | Extraction |
|---|---|---|---|---|---|---|
| en | 11 | 11 | 10 | 91% | 91% | off |
| es | 11 | 9 | 9 | 100% | 82% | off |

## All types (type on the right thread; amounts and dates not checked)

| Language | Type | Expected | Proposed | Correct | Precision | Recall |
|---|---|---|---|---|---|---|
| en | firm promise | 11 | 11 | 10 | 91% | 91% |
| en | unclear promise | 6 | 7 | 6 | 86% | 100% |
| en | reason note | 5 | 7 | 4 | 57% | 80% |
| en | payment claim | 4 | 4 | 4 | 100% | 100% |
| en | arrangement claim | 1 | 1 | 1 | 100% | 100% |
| en | sensitive mention | 3 | 4 | 3 | 75% | 100% |
| es | firm promise | 11 | 9 | 9 | 100% | 82% |
| es | unclear promise | 6 | 9 | 6 | 67% | 100% |
| es | reason note | 6 | 7 | 6 | 86% | 100% |
| es | payment claim | 4 | 4 | 4 | 100% | 100% |
| es | arrangement claim | 1 | 1 | 1 | 100% | 100% |
| es | sensitive mention | 4 | 5 | 4 | 80% | 100% |

## Firm-promise errors

- Wrong: EN03 proposed $825.0 on 2026-11-07 (SMS00004): "I can do half now"
- Missed: EN07 expected $1,925 on 2026-11-09 (SMS00009)
- Missed: ES06 expected $2,075 on 2026-11-25 (SMS00032)
- Missed: ES07 expected $1,925 on 2026-11-09 (SMS00033)
