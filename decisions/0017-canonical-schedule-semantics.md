# ADR-0017 — Canonical schedule semantics

- **Status:** accepted
- **Supersedes:** ADR-0012

## Context

`every N h` and `every N d` cannot be expressed exactly by systemd `OnCalendar=` for arbitrary N without month-boundary drift, and Healthchecks period derivation needs an exact period.

## Decision

- Accept only `daily HH:MM`, `hourly`, `every N h` where N divides 24 (1, 2, 3, 4, 6, 8, 12, 24), and `every N d` where N = 1 (equivalent to `daily 00:00`).
- Reject all other N values and expressions as configuration errors.
- Evaluate expressions in coordinator local time and derive `OnCalendar=` and Healthchecks period from the same canonical schedule.

## Consequences

- Schedule, timer, and Healthchecks stay aligned.
- `every 5 h`, `every 48 h`, `every 2 d`, and `every 32 d` are rejected rather than silently drifting.

## Alternatives considered

- Monotonic `OnUnitActiveSec` timers — rejected because they break calendar alignment, `Persistent=true`, and period derivation.
- Accepting arbitrary N with approximate `OnCalendar` — rejected because it runs at the wrong cadence.
