# Extraction evaluation: claude-haiku-5-5 / extract-v1

Run 2026-12-03T17:30:00 · provider anthropic · 38 threads sent · 94,326 input + 7,135 output tokens · cost $0.0130 · 40 s

## Firm promises (NFR-08: precision ≥ 95%, recall ≥ 85%, amount and date both correct)

| Language | Expected | Proposed | Correct | Precision | Recall | Extraction |
|---|---|---|---|---|---|---|
| en | 10 | 10 | 10 | 100% | 100% | on |
| es | 10 | 10 | 8 | 80% | 80% | off |

## All types (type on the right thread; amounts and dates not checked)

| Language | Type | Expected | Proposed | Correct | Precision | Recall |
|---|---|---|---|---|---|---|
| en | firm promise | 10 | 10 | 10 | 100% | 100% |
| en | unclear promise | 7 | 8 | 7 | 88% | 100% |
| en | reason note | 5 | 9 | 5 | 56% | 100% |
| en | payment claim | 4 | 5 | 4 | 80% | 100% |
| en | arrangement claim | 1 | 1 | 1 | 100% | 100% |
| en | sensitive mention | 3 | 5 | 3 | 60% | 100% |
| es | firm promise | 10 | 10 | 8 | 80% | 80% |
| es | unclear promise | 7 | 8 | 6 | 75% | 86% |
| es | reason note | 6 | 7 | 5 | 71% | 83% |
| es | payment claim | 4 | 4 | 4 | 100% | 100% |
| es | arrangement claim | 1 | 1 | 1 | 100% | 100% |
| es | sensitive mention | 4 | 6 | 4 | 67% | 100% |

## Firm-promise errors

- Wrong: ES07 proposed $1925.0 on 2026-11-09 (SMS00033): "Le pago el lunes"
- Wrong: ES03 proposed $887.5 on 2026-11-03 (SMS00029): "Le doy la mitad ahora"
- Missed: ES06 expected $2,075 on 2026-11-25 (SMS00032)
- Missed: ES14 expected $1,750 on 2026-11-09 (SMS00041)
