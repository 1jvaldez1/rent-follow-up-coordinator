# Rent Follow-Up Coordinator

CEN 4010 Final Project (Principles of Software Engineering, FAU, Fall 2026), by Jonathan Valdez.
Repository: https://github.com/1jvaldez1/rent-follow-up-coordinator

A prototype that tracks rent follow-up for an independent landlord with more than 80 rental units. Each unpaid rent period becomes a tracked case. Each payment promise a tenant makes by text becomes a dated follow-up linked to the message it came from. GenAI only proposes; a person confirms every candidate, and the owner approves every message and decides every escalation.

The prototype has two screens on one database: a **workbench** where staff review tenant texts and
payments, and a **day-at-a-glance page** for the owner, who decides flagged cases and approves every
message before he sends it from the company phone. Nothing is sent by the system.

All data in this repository is synthetic: 80 leases, one month (November 2026) of Zelle payments,
and 40 labeled text threads in English and Spanish. See
[data/synthetic/DATA_INVENTORY.md](data/synthetic/DATA_INVENTORY.md).

## Architecture

Nine elements around one SQLite store, following the course's Case and Workflow Intelligence
pipeline. Intake elements turn files into records; a rule-based Case Engine is the only element that
writes a balance or a case state; GenAI (one adapter) is reached only by lease extraction and promise
extraction, and writes only candidates that a person confirms. Details, controls and where each is
enforced: [docs/architecture.md](docs/architecture.md).

## Setup

Python 3.11 or later. On Windows (PowerShell):

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev,ui,llm]"
pytest                      # 266 passed, 3 skipped (recordings of older prompt versions)
```

On macOS or Linux, use `python3 -m venv .venv` and `source .venv/bin/activate`. Tests never call a
GenAI service.

## Run the prototype

Two terminals, both in the repository folder with the virtual environment active:

```powershell
streamlit run app/workbench_app.py                    # staff workbench, http://localhost:8501
streamlit run app/owner_app.py --server.port 8502     # owner's page,   http://localhost:8502
```

Start the workbench first and press **Load demo data (resets)**. On Windows, stop the owner's page
before pressing it (see Known limitations). A page does not refresh when the other one changes
something: refresh the browser tab.

### GenAI without an API key

The workbench calls Claude (Haiku 5.5) in two places: **Extract from new texts (GenAI)** proposes
candidates from tenant texts (promises, payment claims, arrangement claims, reason notes), and
**Extract terms (GenAI)** on the Leases tab proposes a lease's six rent terms. To run both with no
key, replay the model's recorded replies from the evaluations. In the workbench's terminal, before
`streamlit run`:

```powershell
$env:LLM_PROVIDER="recorded"
$env:LLM_RECORDING="eval\recordings\claude-haiku-5-5_extract-v2.json"
$env:LLM_LEASE_RECORDING="eval\recordings\claude-haiku-5-5_lease-v1.json"
```

These settings last for that terminal only; set them again in a new one.

With your own key instead, copy `.env.example` to `.env` and set `ANTHROPIC_API_KEY` (a run costs
about $0.02). With no provider at all, extraction reports an outage and everything else still works;
candidates can be entered by hand in each case (NFR-16).

## Demo walkthrough (November 30)

The demo date is 2026-11-30 (the **As of** / **Day** box on each screen).
Load demo data does not reset the As of date; set it to 2026-11-30 first.

1. Workbench: **Load demo data (resets)**, then **Extract from new texts (GenAI)**: 62 candidates from
   38 threads. Nothing changes a case yet.
2. Workbench, **Case** tab: confirm the candidates of four cases.
   - `C-L066-2026-11`: the firm promise ($1,750 by Nov 20) and the reason note.
   - `C-L062-2026-11`: the payment claim ($600) and the firm promise ($600 by Nov 25).
   - `C-L041-2026-11`: the arrangement claim and the firm promise ($1,150 by Nov 25).
   - `C-L002-2026-11`: the payment claim. The model dated "paid on the 1st" (written Nov 16) as
     2026-12-01; open **Correct** and set 2026-11-01. A person checks every candidate (C2).
3. Workbench: **Run Case Engine and prepare drafts**.
4. Owner's page: **3 to decide** (L002, L041 and L062 say they paid or had an arrangement; the records
   disagree) and **3 broken promises** (L041, L062, L066), each in one plain sentence, plus the
   reminders waiting for approval.
5. Owner's page: answer a flag with a **Decision**. For example, on L062's broken promise choose
   **Grace**, until Dec 10, and press **Done**: the case moves to Promised with a follow-up on Dec 10.
   Refresh the workbench and open the case: the flag shows "Owner decided: Grace until Dec 10".
6. Workbench, sidebar **Payments arriving**: upload `data/synthetic/demo_payments_2026-11-30.csv` and
   press **Import payments**: 2 matched, 1 already imported (skipped). Refresh the owner's page:
   L066 and L062 are paid in full, and their open flags say so.

7. Workbench, **Leases** tab (a new lease; do this step last, because it moves the date): choose
   `lease_scans/L085.txt` in **Lease file**, a scan of the owner's lease form filled in by hand, and
   press **Extract terms (GenAI)**. The tenant's name, address and occupants are blanked before the
   text is sent. Six terms appear, each with the words of the lease it came from: rent $1,450, due
   on the 1st, 3 days of grace, late fee $45, start 2026-12-01, end 2027-11-30. Confirm all six. The
   lease starts in December, so there is no case on Nov 30: set **As of** to 2026-12-10 and press
   **Run Case Engine and prepare drafts**: `C-L085-2026-12` opens, Late, balance $1,450.

To run the demo again, set **As of** back to 2026-11-30, stop the owner's page, and press **Load demo
data (resets)**.

**Shortcut:** instead of steps 1 and 2, press **Demo: enter the labeled candidates**. It enters the
62 hand-labeled candidates through the normal manual entry, tagged as coming from the answer key.
After step 3 the owner's page shows 6 to decide and 11 broken promises. It refuses after Extract
(the two paths do not mix).

## Extraction evaluation

```powershell
py scripts\evaluate_extraction.py --record                            # Haiku, about $0.02
py scripts\evaluate_leases.py --record                                # lease extraction, 96 leases
py scripts\evaluate_extraction.py --record --model claude-sonnet-5-5  # about $0.28
py scripts\rescore.py eval\recordings\claude-haiku-5-5_extract-v2.json # offline, no key
py scripts\outage_test.py                                             # NFR-16: works with GenAI down
```

Results go to `eval/results/`. `eval/gate.json` switches extraction on per language only when
firm-promise extraction meets NFR-08 (precision at least 95%, recall at least 85%) for that model and
prompt version. Prompt `extract-v2` meets it in English and Spanish on Haiku 5.5 and Sonnet 5.5
(docs/validation.md, "Extraction results (B7)").

## Repository layout

| Path | What it holds |
|---|---|
| `src/rent_coordinator/` | The nine design elements: store and audit log (`store.py`), payment and message intake, Case Engine, extraction and drafting, queues, workbench actions and role checks, owner view |
| `app/` | The two Streamlit screens; they hold no rules, they call `workbench.py` |
| `tests/` | pytest suite, offline |
| `data/synthetic/` | Generated data and answer keys (`scripts/generate_data.py` rebuilds them) |
| `eval/` | Gate, recorded model replies, evaluation results |
| `docs/` | Architecture, traceability, changes from the design, validation, stakeholder notes, build log, AI-assistance log ([index](docs/README.md)) |

## Known limitations

- **No sign-in.** Both screens run on localhost. The owner's page always acts as the owner; role
  checks are enforced in `workbench.py`, but "only the owner opens the page" is an assumption.
- **Load demo data on Windows** fails while the owner's page is running, because that process holds
  the database file open. Stop the owner's page, load, then start it again.
- **Simulated inputs.** Texts and payments come from files, not from a phone or a bank connection.
- **Extraction evidence** rests on 11 firm promises per language, the v2 prompt was partly tuned on
  the same threads, and the labeling rule gives the wrong label for EN17 and ES17 (V-37).
- **A paid case raises no new flags**, including a sensitive mention or a promise broken and paid
  before the Case Engine ran.

The full list, with dates and evidence, is in [docs/validation.md](docs/validation.md).

## Contributing and license

See [CONTRIBUTING.md](CONTRIBUTING.md). Released under the MIT License ([LICENSE](LICENSE)).
