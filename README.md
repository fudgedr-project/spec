# fudgedr Specification

Authoritative specification for fudgedr — disaster recovery for applications deployed with uncloud.

## Document map

| File | Purpose | Normative |
|---|---|---|
| [MISSION.md](MISSION.md) | Problem, operator persona, goals, non-goals, scope | No |
| [ARCH.md](ARCH.md) | Topology, binary roles, trust boundaries, data flow | No |
| [SPEC.md](SPEC.md) | Actors, conformance language, requirement index | Conventions |
| [GLOSSARY.md](GLOSSARY.md) | Canonical terms and retired aliases | Terminology |
| [stories.md](stories.md) | GWT user stories (`US-xxx`) traced to requirements | No |
| [requirements/](requirements/) | EARS system requirements by domain (`CFG`, `DRV`, `CLI`, ...) | Yes |
| [decisions/](decisions/) | Architecture decision records (`ADR-xxxx`) | No |
| [risks.md](risks.md) | Accepted residual risks and mitigations | No |
| [DEFAULTS.md](DEFAULTS.md) | Non-normative defaults, timings, and buffer sizes appendix | No |
| [runbooks/](runbooks/) | Operator procedures for key and coordinator loss and recovery | No |
| [traceability.md](traceability.md) | Generated requirement-to-test traceability matrix | No |
| [AGENTS.md](AGENTS.md) | Spec editing workflow | Process |

## Reading order

1. [MISSION.md](MISSION.md) — why fudgedr exists and what it does not do.
2. [SPEC.md](SPEC.md) — actors, conformance rules, and requirement index.
3. [ARCH.md](ARCH.md) — topology and trust boundaries.
4. `requirements/` — normative behavior, by domain.
5. [stories.md](stories.md) — user-visible flows traced to requirements.
6. [decisions/](decisions/) and [risks.md](risks.md) — rationale and accepted tradeoffs.

## Requirement IDs

- Format `<PREFIX>-<NNN>`, one prefix per domain; IDs are permanent — never renumber or reuse.
- Withdrawn requirements remain in place marked `Status: withdrawn`.
- Cite requirements by ID, never by line number.

## Contributing

Follow [AGENTS.md](AGENTS.md). Update this map and the index in [SPEC.md](SPEC.md) in the same commit as any file add/rename. Normative text has one owner; link instead of duplicating.
