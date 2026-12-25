# ADR-0008 — Quiesce is an explicit uncloud service list; no custom scripts

- **Status:** accepted
- **Supersedes:** —

## Context

Backups need a consistent view of writers while datastores stay running for dumps. Per-service custom quiesce hooks add untested code paths.

## Decision

- Quiesce is a single project-wide array of uncloud service names (`[quiesce] services`), typically app/writer services.
- Named services are stopped/started via the uncloud API; stop waits for convergence with a bounded timeout; start is idempotent and verifies final state.
- Services not named (datastores) stay running so drivers can dump them.
- No custom quiesce scripts.

## Consequences

- Preflight requires services mounting a volume, and the writer service for a path driver, to be covered by the quiesce list or already stopped; re-checked after quiesce.
- Quiesce scope is coarse (whole project) but simple and testable.

## Alternatives considered

- Per-service pre/post hooks — rejected: scope creep and untestable behavior.
- Stop the entire stack — rejected: datastores must remain running for dumps.
- Per-component quiesce lists — rejected: complexity without clear benefit; project-wide list is sufficient.
