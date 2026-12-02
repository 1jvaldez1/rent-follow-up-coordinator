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
