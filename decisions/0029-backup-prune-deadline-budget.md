# ADR-0029 — Backup and prune deadline budget

- **Status:** accepted
- **Amends:** ADR-0026 (deadline budget only)

## Context

ADR-0026 set a 30-minute whole-run backup deadline and a separate 30-minute prune deadline, but backups execute post-commit prune inside the same systemd unit and lease. A 30-minute unit killed backups mid-prune and expired the lease/heartbeat before finalization.

## Decision

- A backup's backup phase is bounded at 30 minutes and its post-commit prune at 30 minutes under the same lease.
- The scheduled backup service and adhoc backup transient systemd unit use `TimeoutStartSec=65min` (30m backup + 30m prune + 5m finalization margin); the lease heartbeat and operation context live through prune and release.
- `fudgectl` adhoc backup waits 70 minutes; standalone `fudgectl prune` remains 30 minutes.
- Prune failure is surfaced per OPS-025 without failing the validated backup.

## Consequences

- A backup unit can outlive the 30-minute backup phase while pruning, without lease expiry or SIGKILL mid-prune.
- Operators see a longer maximum adhoc wait for slow prune runs.

## Alternatives considered

- Split prune into a separate systemd unit — deferred for v1; the project lease already serializes prune and backup and splitting adds scheduling/state complexity.
- Keep the 30-minute unit and extend only the prune context — rejected because systemd kills the unit at 30 minutes.
