# ADR-0006 — Stage-and-swap restore; fail-closed preflight; no app start after mutation failure

- **Status:** superseded by ADR-0021
- **Supersedes:** —

## Context

Restore must never destroy live data on a failed attempt, and a half-restored system must not be started as if healthy.

## Decision

- Preflight fails closed before any mutation unless `--allow-unbacked`: signed run record verified, every current component mapped to a source snapshot, target exists with matching placement, snapshots readable, disk space sufficient.
- Restore stages data into a temp DB or staging directory on the same filesystem, verifies it, then swaps into the live target; MySQL/non-atomic cases retain a safety copy.
- Before the first writable mutation, failures clean up quiesce (restart services) and leave targets untouched.
- After the first writable mutation, failures never start the app, leave services stopped, report mutated components and lifecycle state, and exit non-zero.
- Restore order is deterministic: databases → volumes → paths; multi-host steps sequential.

## Consequences

- Requires staging space on the same filesystem as targets.
- MySQL/non-InnoDB and non-atomic caveats are documented rather than hidden.
- Operators must repair or re-run recovery rather than rely on automatic rollback.

## Alternatives considered

- In-place overwrite — rejected: a failed restore destroys the live target.
- App-level verify hook before swap — rejected: scope creep and unbounded behavior.
- Automatic rollback on failure — rejected: rollback itself can fail and adds another mutation path.
