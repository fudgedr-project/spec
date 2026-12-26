# ADR-0024 — Serialized backup execution under the project lease

- **Status:** accepted
- **Supersedes:** ADR-0002
- **Amended by:** 2026-12-26 — BKP-006, STO-011 (parallel per-host dumps within one leased backup run)

## Context

The single project lease already serializes mutating operations; claiming concurrent multi-host backups while serializing them is contradictory.

## Decision

- One project lease serializes all backups and mutating operations; within one backup run the coordinator executes local and peer host dumps in parallel (components within a host remain sequential).
- Restic shared locks remain defense-in-depth; prune/forget runs exclusively on the coordinator under the lease.
- One shared restic repository per project/env remains.

## Consequences

- Backup wall time scales with the slowest host rather than the sum of hosts, while locking and evidence stay simple.
- Operators rely on parallel per-host dumps within a single lease, not concurrent backup runs.

## Amendment (2026-12-26)

BKP-006 and STO-011 allow local and peer host dumps to run in parallel within one backup run under the single project lease; components assigned to the same host remain sequential and prune/forget stays exclusive on the coordinator.

## Alternatives considered

- Concurrent backups with separate leases — rejected for v1 complexity and quiesce coupling.
