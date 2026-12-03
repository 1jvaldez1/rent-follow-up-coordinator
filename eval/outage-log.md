# Outage test (NFR-16)

Run 2026-12-03T16:11:42 · as of 2026-11-30 · GenAI endpoint http://127.0.0.1:9 (refuses connections)

Extraction result: `Ollama at http://127.0.0.1:9: <urlopen error [Errno 111] Connection refused>`

- Daily list before the outage: 20 cases; after: 20 cases
- Threads waiting for manual review: 38
- Hand-entered candidate K-C-L001-2026-11-M1 on C-L001-2026-11: follow-up date 2026-12-04

| Check | Result |
|---|---|
| Extraction reported the outage | pass |
| No candidate written by E6 | pass |
| Case Engine ran | pass |
| Daily list unchanged by the outage | pass |
| Every thread with tenant texts waits in the manual queue | pass |
| A hand-entered promise sets the follow-up date | pass |
