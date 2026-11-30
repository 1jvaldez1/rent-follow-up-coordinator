# Rent Follow-Up Coordinator

CEN 4010 Final Project (Principles of Software Engineering, FAU, Fall 2026), by Jonathan Valdez.

A prototype that tracks rent follow-up for an independent landlord with more than 80 rental properties. Each unpaid rent period becomes a tracked case. Each payment promise a tenant makes by text becomes a dated follow-up linked to the message it came from.

## How it works

- **Lease intake** pulls rent terms (amount, due day, grace period, late fee, start and end dates) into a rent roll that a person reviews.
- **Payment intake** matches Zelle deposits by the sender's registered name. The owner enters cash payments by hand.
- **Thread extraction** uses GenAI to propose candidate promises and excuses from exported tenant text threads.
- **Case Engine** runs on fixed rules and is the only component that changes balances or case states:
  `Due → Late → Partial / Promised → Promise broken → Escalated → Closed`
- **Review workbench** is where the owner confirms candidates, approves drafted messages and decides escalations.

### Design rules

- GenAI output is a candidate until a person confirms it.
- The system never contacts tenants. The owner sends approved messages himself.
- Cases and deadlines keep running when the GenAI service is unavailable.
- All data is synthetic. No real tenant data is stored in this repository.

## Repository layout

```
src/rent_coordinator/   application code
tests/                  automated tests
data/synthetic/         synthetic leases, payments and text threads
docs/                   Solution Design Report and diagrams
```

## Status

- [x] Problem definition and requirements (Assignment 1)
- [x] Solution architecture and design (Assignment 2)
- [ ] Store and Case Engine
- [ ] Payment and lease intake
- [ ] GenAI thread extraction
- [ ] Review workbench
- [ ] Testing and validation

## Documentation

The Solution Design Report is in [`docs/`](docs/).
