# Rent Follow-Up Coordinator

CEN 4010 Final Project (Principles of Software Engineering, FAU, Fall 2026), by Jonathan Valdez.

A prototype that tracks rent follow-up for an independent landlord with more than 80 rental units. Each unpaid rent period becomes a tracked case. Each payment promise a tenant makes by text becomes a dated follow-up linked to the message it came from. GenAI only proposes; a person confirms every candidate, and the owner approves every message and decides every escalation.

> Status: in progress. Build steps B1 (synthetic data) and B2 (store, write rules, audit log) are in place. The full README (architecture, setup, run, test, limitations) is completed with step B9.

## Quick start (current state)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
python scripts/generate_data.py      # rebuilds data/synthetic/ (deterministic)
pytest                               # runs the store and data tests
```

All data in this repository is synthetic. See [data/synthetic/DATA_INVENTORY.md](data/synthetic/DATA_INVENTORY.md).

## GenAI extraction (B7)

Tests never call a GenAI service. To evaluate extraction on the 40 labeled threads with your own key
(copy `.env.example` to `.env` and set `ANTHROPIC_API_KEY`):

```bash
pip install -e ".[dev,ui,llm]"
python scripts/evaluate_extraction.py --record        # model from .env (Haiku), about $0.01
python scripts/evaluate_extraction.py --record --model claude-sonnet-5-5   # about $0.25
python scripts/outage_test.py                         # NFR-16: everything works with GenAI down
```

Results go to `eval/results/`. `eval/gate.json` switches extraction on per language only when
firm-promise extraction meets NFR-08 (precision at least 95%, recall at least 85%) for that model
and prompt version. In the workbench, "Extract from new texts" proposes candidates; nothing
changes a case until a person confirms it.
