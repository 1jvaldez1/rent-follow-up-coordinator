# Stakeholder notes

Input from the owner (the landlord whose workflow this project addresses), with the date, how it
was gathered, and what it changed. Each item links to its entry in
[changes-from-design.md](changes-from-design.md).

## 2026-12-02: follow-up conversation during implementation

**How gathered:** Jonathan talked with the owner while hand-testing the prototype and relayed his
answers. Wording below is Jonathan's summary of what the owner said.

| # | What the owner said | What it changed | Change |
|---|---|---|---|
| 1 | Rent due on the 1st is late on the 4th. | A case becomes Late on its late date (due date + grace days), not the day after. Days overdue count from that date, in the daily list and for escalation. Lease template wording changed to "Rent not received before day N of the month is late." | CH-17 |
| 2 | A broken payment plan leads to a notice of eviction. He does not separate a payment plan from a tenant's promise to pay the rest on a date. | One broken promise or plan raises a flag for the owner (limit lowered from 2 to 1; still an owner setting). The flag says what was promised and not kept. The owner decides the next step; the system never writes a notice (NFR-12). | CH-18, CH-19 |
| 3 | Late fees: $50 after the grace period, then $5 per day. No cap mentioned; applying them is at his discretion. | Fees are calculated and shown next to the balance, stopping when the period is paid in full. They are not added to the balance; the owner records "charge late fee" or "waive late fee". | CH-20 |
| 4 | He would like a tenant score showing how often a tenant pays late, to see at a glance before deciding on late fees. He values being able to cut a good tenant a break. | Not built. Recorded as future work: a factual payment-history view is the likely form; a score used to decide whose fees are applied needs more discussion against NFR-11 (fair and consistent treatment). | CH-21 |

**Open items from this conversation**
- The lease template in the synthetic data has a single flat late fee, which does not match the
  owner's $50 + $5/day schedule. To confirm with the owner which lease version is current.
- Whether a partial payment should pause the daily fee (currently it does not).
- Should a tenant's mention of a dispute, repair, hardship or legal matter reach the owner even when
  the rent is paid? Today it raises a flag only on an unpaid case (found 2026-12-05).
- If a tenant breaks a promise but pays in full before anyone runs the follow-up, should it still count
  against them? Today a paid case raises no flag (found 2026-12-05).
- From the owner's lease form (2026-12-06): the late fee printed on the form is **$45.00** plus $5.00 a
  day, rent is late if "not received by the 3rd", and rent is due on the 1st for every tenant. On Dec 2
  the owner said $50 plus $5 a day; and the discovery call said due dates vary between tenants. Ask:
  which late fee is current, and do some leases change the due day by hand?
- Lease evaluation (2026-12-06): the form's "Term to <date>, and terminate on <date>" was read by the
  model as two end dates. The owner agreed (through Jonathan, Dec 6) to change the form to "Term from
  <date>, and terminate on <date>" (CH-39).
- Jonathan's rule (2026-12-06), to confirm with the owner: a lease with wrong terms is reprinted and
  signed again, never corrected by hand. Scan L088 is kept as a lease that broke this rule.
