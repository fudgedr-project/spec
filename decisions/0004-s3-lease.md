# ADR-0004 — S3 conditional-write lease fences mutating operations

- **Status:** superseded by ADR-0019
- **Supersedes:** —

## Context

Backup, restore/recover, live drill, offline drill, and prune mutate shared state and must not overlap. Hosts are independent processes with no central coordinator service.

## Decision

- A project lease at `<project>/<env>/locks/lease.json` uses S3 conditional create (`If-None-Match: *`) with owner/run ID, TTL, heartbeat renewal during long runs, ownership/ETag checks before commit/prune/release, and expired takeover.
- Every mutating operation acquires the lease before any quiesce or mutation; contention fails fast.
- Doctor probes conditional-write support.

## Consequences

- Single-writer fencing without an external lock service.
- Requires S3 conditional-write support in the env's storage.
- Stale leases are detectable and recoverable; doctor/next run detects stale quiesce state.

## Alternatives considered

- Rely on restic exclusive locks — rejected: restic locks do not cover quiesce or run-record commit.
- Host-local `flock` — rejected: does not coordinate multiple hosts.
- External lock service (etcd/Redis) — rejected: adds infrastructure beyond S3 and hosts.
