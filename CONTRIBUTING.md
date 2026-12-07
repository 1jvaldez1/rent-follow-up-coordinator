# Contributing

This is a course prototype with one maintainer. These are the rules it was built by; follow them for
any change.

## Set up and test

```
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev,ui,llm]"
pytest
```

All tests run offline. A test never calls a GenAI service: use the fake clients in the tests or a
recording in `eval/recordings/`.

## Rules for a change

- **Design first.** A change to a processing rule (R1 to R10), a control (C1 to C11) or an interface
  is recorded in `docs/changes-from-design.md` (CH-xx) with its reason and effect.
- **Tests first for defects.** Reproduce a defect as a failing test, then fix it.
- **Check that tests catch breaks.** For a new rule, break it on purpose and confirm a test fails.
- **Record the evidence.** Add a row to `docs/validation.md` (V-xx) and update
  `docs/traceability.md` when a requirement's status changes.
- **GenAI changes need an evaluation.** A new model or prompt version is off until
  `scripts/evaluate_extraction.py` or `scripts/evaluate_leases.py` writes its entry in
  `eval/gate.json` (control C8).
- **Synthetic data only.** No real tenant name, phone number, address, lease or message in the
  repository, a test, or a prompt (NFR-01). The owner's real lease form stays outside the repository.
- **AI assistance is recorded.** Note what an AI tool wrote, what was rejected or revised, and how it
  was checked in `docs/ai-assistance-log.md`.
- **One commit per meaningful change**, with a message that says what changed and why.
