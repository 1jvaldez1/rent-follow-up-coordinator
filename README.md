# Rent Follow-Up Coordinator

CEN 4010 Final Project (Principles of Software Engineering, FAU, Fall 2026), by Jonathan Valdez.
Repository: https://github.com/1jvaldez1/rent-follow-up-coordinator

A prototype that tracks rent follow-up for an independent landlord with more than 80 rental units. Each unpaid rent period becomes a tracked case. Each payment promise a tenant makes by text becomes a dated follow-up linked to the message it came from. GenAI only proposes; a person confirms every candidate, and the owner approves every message and decides every escalation.

The prototype has two screens on one database: a **workbench** where staff review tenant texts and
payments, and a **day-at-a-glance page** for the owner, who decides flagged cases and approves every
message before he sends it from the company phone. Nothing is sent by the system.

All data in this repository is synthetic: 84 leases (80 current, 4 ended) plus 12 lease scans, one month (November 2026) of Zelle payments,
and 40 labeled text threads in English and Spanish. See
[data/synthetic/DATA_INVENTORY.md](data/synthetic/DATA_INVENTORY.md).

## Architecture
```mermaid
flowchart TD
    L[Lease text] --> E1[E1 Lease intake]
    P[Zelle export / cash] --> E2[E2 Payment intake]
    T[Text threads / call notes] --> E3[E3 Message intake]
    E1 --> S[(E4 SQLite store)]
    E2 --> S
    E3 --> S
    S <--> E5[E5 Deterministic case engine]
    S <--> E6[E6 Extraction and template drafting]
    S --> E7[E7 Daily list and queues]
    S <--> E8[E8 Staff and owner workbenches]
    S --> E9[E9 Append-only audit record]
    E1 <--> G[GenAI adapter / evaluation gate]
    E6 <--> G
    E8 --> H[Owner sends outside system]
```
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

no-key setup for macOS and Linux:
```bash
export LLM_PROVIDER=recorded
export LLM_RECORDING=eval/recordings/claude-haiku-5-5_extract-v2.json
export LLM_LEASE_RECORDING=eval/recordings/claude-haiku-5-5_lease-v1.json
```

These settings last for that terminal only; set them again in a new one.

With your own key instead, copy `.env.example` to `.env` and set `ANTHROPIC_API_KEY` (a run costs
about $0.02). With no provider at all, extraction reports an outage and everything else still works;
candidates can be entered by hand in each case (NFR-16).

## Demo: what the system does, end to end

The demo runs one day, **November 30, 2026**, on the synthetic month. It follows one tenant, **L066**,
from a missed rent payment to a closed case: the **normal path** (steps marked **N**). The other steps
are **exception paths** (marked **X**): the model gets something wrong, a tenant's story disagrees
with the records, someone without authority tries an owner action, a file is imported twice, an
unevaluated model is used, and the GenAI service is down. No API key is needed: start the workbench with the recording settings above.

Before step 1, set **As of** in the workbench sidebar to **2026-11-30** (Load demo data does not reset
it) and leave the owner's page stopped.

| # | | You do | You see | What it shows |
|---|---|---|---|---|
| 1 | N | Workbench: **Load demo data (resets)**. Open the **Case** tab, case `C-L066-2026-11` | 20 cases on the daily list. L066 is **Late**, $1,750: rent was due Nov 10 with 3 days of grace. Her texts from Nov 13: *"I get paid Friday. I'll send the full $1,750 then."* | Each unpaid rent period is a case, opened on the tenant's own late date, with her texts attached (FR-04, FR-05, FR-11) |
| 2 | N | **Extract from new texts (GenAI)** | 62 candidates from 38 threads. On L066: a **firm promise, $1,750 by 2026-11-20**, and a reason note, each with the words it came from. The case is still Late | The model only proposes (C2). It reports "Friday"; code turns it into Nov 20 (CH-22) |
| 3 | N | Confirm L066's two candidates. Also confirm the candidates of `C-L062-2026-11` and `C-L041-2026-11` (used in step 6) | Each shows **Confirmed**, with your user | A person decides what counts (FR-09) |
| 4 | X | Case `C-L002-2026-11`: the tenant wrote on Nov 16 *"I already paid you through Zelle on the 1st"*; the model dated it **2026-12-01**. Open **Correct**, set **2026-11-01**, save | The candidate is **Corrected**; the **Audit log** tab keeps the model's value | A wrong model output is caught before it touches a case (C3) |
| 5 | N | **Run Case Engine and prepare drafts**. Then start the owner's page (terminal 2) | L066's promise date passed with no payment: the case is **Escalated** | The rule engine, not the model, checks promises; one broken promise goes to the owner (R5, R7) |
| 6 | N + X | Owner's page, http://localhost:8502 | **Broken promises:** *"L066 promised $1,750 by Nov 20 and did not pay by then."* (also L062, L041). **Decide:** *"L062 says they paid $600 on Nov 9. Records show $525."*, L002's claim, and L041's claimed arrangement against the lease. No balance changed | Nothing is forgotten, and a story that disagrees with the records is flagged, never applied (FR-13, FR-14) |
| 7 | X | Workbench sidebar: **Signed in as: reviewer**. In case `C-L062-2026-11`, choose a decision and press **Record decision (owner)**. Then switch back to **owner** | Refused: *requires the owner role*. The refusal is in the **Audit log** tab | Only the owner decides or approves; refusals are logged (C4, NFR-02) |
| 8 | N | Owner's page: on L062's broken promise choose **Grace**, until **Dec 10**, press **Done**. Refresh the workbench | L062 is **Promised** again; the workbench shows *"Owner decided: Grace until Dec 10"* | The owner keeps every decision; staff see it (FR-15) |
| 9 | N + X | Workbench sidebar, **Payments arriving**: upload `data/synthetic/demo_payments_2026-11-30.csv`, **Import payments**. Then import the same file again | First: **2 matched, 1 already imported**. L066 is **Closed**, $0, and the owner's page says *"... Since paid in full."* Second: **0 matched, 3 already imported** | A payment closes the case by rule; a repeated import adds nothing (FR-03, FR-17) |
| 10 | N | Workbench, **Leases** tab: choose `lease_scans/L085.txt` in **Lease file**, **Extract terms (GenAI)**, confirm all six. Then set **As of** to **2026-12-10** and run the Case Engine | Six terms, each with its quote: rent $1,450, due day 1, grace 3, late fee $45, start 2026-12-01, end 2027-11-30. Then `C-L085-2026-12`, **Late**, $1,450 | A paper lease becomes rent terms a person confirmed, and those drive cases (FR-01, FR-02) |
| 11 | X | Stop the workbench. In a new terminal, without the recording settings: `$env:LLM_PROVIDER="ollama"`, start the workbench, **Load demo data**, **Extract from new texts** | *"Extraction is off for en, es until this model and prompt pass the labeled test (C8)"*. Nothing is sent; the 38 threads wait in **Manual queues** | A model or prompt that has not passed the evaluation is never used (C8, NFR-10) |
| 12 | X | Stop the workbench. `py scripts\outage_test.py` | The GenAI service refuses connections. Every check passes: the outage is reported, nothing is written by the model, the daily list is unchanged (20 cases), the threads wait for a person, and a promise entered by hand sets its follow-up date. Log: `eval/outage-log.md` | The system keeps working without GenAI (NFR-16) |

To run the demo again: stop the owner's page, set **As of** back to 2026-11-30, and press **Load demo
data (resets)**. Pages do not refresh each other: refresh the browser tab after acting in the other.

**Shortcut:** instead of steps 2 to 4, press **Demo: enter the labeled candidates**. It enters all 62
hand-labeled candidates through the normal manual entry, tagged as coming from the answer key; after
step 5 the owner's page shows 6 to decide and 11 broken promises. It refuses after Extract (the two
paths do not mix).

## Extraction evaluation

| Evaluation | Reported result | Scope |
|---|---|---|
| Automated tests | 266 passed, 3 skipped | Offline test suite |
| Promise extraction | 100% precision, 92% recall per language | 40 labeled threads; corrected scoring (V-37) |
| Lease extraction | 100% per-field accuracy | 96 synthetic text inputs; revised lease form (V-36) |

The promise extraction prompt was partly tuned on the evaluation threads. These results are not from a held-out dataset. Lease extraction evaluates text inputs, not OCR. See [validation evidence](docs/validation.md) for methods, results, and limitations.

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
