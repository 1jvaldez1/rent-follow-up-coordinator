# Project documentation

These files are the working record of the prototype. They are kept current as each build
step lands, and the Final Solution Design Report is written from them.

| File | What it tracks | Feeds report section |
|---|---|---|
| [build-log.md](build-log.md) | Status of each build step (B1 to B9), its done-when condition, and the evidence | Implementation summary |
| [architecture.md](architecture.md) | The nine elements, where each lives in the code, and where each control is enforced | Architecture, solution design (planned vs. built) |
| [traceability.md](traceability.md) | Every FR and NFR traced to elements, controls, build step, tests and status | Traceability |
| [changes-from-design.md](changes-from-design.md) | Every departure from the Assignment 2 design, with its reason and effect | Appendix A, changes |
| [validation.md](validation.md) | Test runs, hand checks, evaluations and observed behavior, with dates | Validation evidence, observed behavior |
| [stakeholder-notes.md](stakeholder-notes.md) | What the owner said, when, and which change it caused | Problem scenario, requirement analysis |
| [ai-assistance-log.md](ai-assistance-log.md) | What AI produced, what was rejected or revised, and what was checked | Record of AI assistance |

Rule of thumb: a build step is not done until its row in `build-log.md` points to evidence
in `validation.md`, and any change it made to the design is in `changes-from-design.md`.
