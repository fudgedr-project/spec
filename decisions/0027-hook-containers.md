# ADR-0027 — Hook containers excluded from quiesce and component resolution

- **Status:** accepted
- **Supplements:** ADR-0007, ADR-0008

## Context

Uncloud separates service containers from hook containers; one-shot pre-deploy/init hooks exit after running and must never be restarted or counted as replicas.

## Decision

- Track hook containers separately (`HookContainers`, `IsHook`).
- Quiesce stop/start, convergence waits, container resolution, replica counts, and volume quiesce checks operate only on non-hook containers.

## Consequences

- Services with init/schema hooks can be quiesced and resolved correctly.
- Hook containers are never restarted by fudge.

## Alternatives considered

- Treating hooks as ordinary containers — rejected because quiesce start hangs or fails and re-runs hooks with side effects.
