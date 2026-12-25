# ADR-0012 — Canonical schedule expression derived to systemd and Healthchecks settings

- **Status:** superseded by ADR-0017
- **Supersedes:** —

## Context

Schedules drive both systemd timers and Healthchecks period/grace. Raw `OnCalendar=` expressions are error-prone and cannot be interpreted reliably for Healthchecks.

## Decision

- Config uses a small canonical schedule format (for example `daily HH:MM`, `hourly`, `every N h/d`).
- systemd `OnCalendar=` and Healthchecks period/grace are derived from the canonical schedule, or period/grace may be configured explicitly.
- The timer uses `Persistent=true` gated by host readiness/min-uptime, `RandomizedDelaySec`, `TimeoutStartSec`, and `KillMode=control-group`; it invokes the binary each run, so unit/schedule changes require daemon-reload/timer reload.

## Consequences

- One schedule source of truth for timer and monitoring.
- Unusual cron-like schedules are not expressible; use the supported canonical forms.

## Alternatives considered

- Raw `OnCalendar=` in config — rejected: hard to validate and derive Healthchecks settings.
- cron — rejected: systemd timers provide dependencies, timeouts, and persistent scheduling.
- External scheduler — rejected: adds infrastructure.
