# ADR-0024 — Serialized backup execution under the project lease

- **Status:** accepted
- **Supersedes:** ADR-0002

## Context

The single project lease already serializes mutating operations; claiming concurrent multi-host backups while serializing them is contradictory.

## Decision

- One project lease serializes all backups and mutating operations; the coordinator executes local and peer dumps sequentially.
- Restic shared locks remain defense-in-depth; prune/forget runs exclusively on the coordinator under the lease.
- One shared restic repository per project/env remains.

## Consequences

- Backup wall time scales with hosts/components, but locking and evidence stay simple.
- Operators do not rely on concurrent host backups for throughput.

## Alternatives considered

- Concurrent backups with separate leases — rejected for v1 complexity and quiesce coupling.
