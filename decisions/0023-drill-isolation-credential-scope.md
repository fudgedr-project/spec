# ADR-0023 — Drill isolation and credential scope

- **Status:** accepted
- **Supersedes:** ADR-0009
- **Amended by:** 2026-12-25 — SAF-001, DRL-009 (asymmetric production/live lease exclusion); S2-1 (remove production non-lease doctor probe prefix from live-target scope); 2026-12-26 — ADR-0032, STO-017/020 (dedicated drill restic key and role key rotation)

## Context

Offline cleanup previously deleted every drill-labeled resource and the whole scratch root; live-target credential scope and multi-host live drills were underspecified.

## Decision

- Offline drills use invocation-scoped labels (`fudge.drill`, `fudge.drill.invocation`, `fudge.drill.owner`, `fudge.drill.created`), an invocation directory with a `.fudge-drill-owner` marker, and clean up only their own invocation resources. Stale cleanup removes only owned resources older than 24 hours; the scratch root is never deleted.
- Live drill targets are single-host in v1; multi-host live targets are rejected in config validation.
- Live-target credentials may read production `runs/`, `drills/`, and `restic/`, may read the exact production lease object `locks/lease.json`, and may read/write/delete the live control namespace `<project>/<env>/live/<target-env>/` for live-drill quiesce state, pending results, the live control lease, and probes (STO-022 policy template; OPS-026 doctor probe). They shall not read or write production `state/` or write/delete `locks/lease.json` or other production `locks/` keys; write/delete is limited to `locks/.fudge-doctor-probes/*` and the live control namespace.
- Live-drill quiesce state, pending results, and the live control lease live only under the live control namespace; production `state/` remains production-only. The live drill coordinator verifies that the production lease `<project>/<env>/locks/lease.json` is inactive for mutual exclusion (read-only) and then acquires and heartbeats the live control lease `<project>/<env>/live/<target-env>/locks/lease.json` per SAF-001/DRL-009. The production lease is never written or deleted by the live target.
- All read-only restic operations use `--no-lock`; peer restores receive explicit `--read-only`.

## Consequences

- Concurrent offline drills cannot delete each other's resources.
- Live-target IAM policies must match STO-022 or doctor fails; doctor verifies exact lease and live-namespace scope and denies production state/locks probes.
- A compromised live-target host can read production lease metadata and disrupt its own live control namespace, but cannot write or delete the production lease; this is accepted residual risk, bounded by narrow IAM scope, lease exclusion checks, and tamper tests.

## Amendment (2026-12-25)

SAF-001 and DRL-009 make production/live lease exclusion asymmetric fail-closed with no acquisition-timestamp tie-break: the live drill fails closed immediately on an active production lease and, after acquiring the live control lease, re-reads the production lease and releases/fails on any active production lease; production runs poll an active live control lease for up to 5 seconds before releasing/failing. A production lease is active only when `expires_at` is later than S3 server time; malformed or unreadable production lease objects fail closed. The production lease remains read-only to the live target.

## Amendment (2026-12-25) — S2-1

Live-target credentials no longer receive read/write/delete access to production `<project>/<env>/locks/.fudge-doctor-probes/*`. Live-target probes and OPS-026 conditional-write sentinels run under the live control namespace `<project>/<env>/live/<target-env>/probes/`; doctor verifies the exact production lease is readable and that conditional writes/deletes against production `locks/lease.json` fail with access denied.

## Alternatives considered

- Global drill labels and scratch-root wipe — rejected due to data loss.
- Multi-host live targets in v1 — rejected because coordinator-to-peer key setup is not provisioned for live-target contexts.
