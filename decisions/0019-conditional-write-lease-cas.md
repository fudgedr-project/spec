# ADR-0019 — Conditional-write proof, lease CAS, and heartbeat cancellation

- **Status:** accepted
- **Supersedes:** ADR-0004
- **Amended by:** 2026-12-25 — SAF-001, SAF-009, SAF-015 (asymmetric production/live lease exclusion; pre-persist quiesce-state validation and no phase regression); S2-1 (conditional PutObject lease release and init/sync/doctor probes)

## Context

S3-compatible providers vary in conditional-write support; a lease is only safe if `If-None-Match` and `If-Match` are actually enforced. Lease state and quiesce state are shared control objects.

## Decision

- Doctor/backup probe conditional writes with a six-step sequence: conditional create (`If-None-Match: *`) succeeds; immediate HEAD/GET/LIST visibility after create; duplicate conditional create fails with precondition; conditional update with the current ETag succeeds; conditional put with a stale ETag fails; unconditional cleanup delete succeeds and immediate HEAD/GET/LIST absence is verified. Probe keys use the live/control probe namespace (never production `state/`) and are cleaned up with a fresh bounded context and verified by HEAD.
- Providers that do not enforce every step are unsupported; doctor/backup fail closed with no fallback. Conditional `DeleteObject` is not required.
- Quiesce-state writes are conditional CAS (`If-None-Match: *` on create, `If-Match` on update); precondition failure is lease loss. Persisted quiesce state is validated (schema, phase, operation, non-empty run ID, mutated/mutated-components invariants) before classification or action, failing closed on malformed state.
- Lease heartbeat renews at TTL/3 with `If-Match`; any heartbeat error cancels the operation context and surfaces the lease error. Lease release uses a conditional `PutObject` tombstone (see S2-1 amendment) rather than conditional `DeleteObject`.
- Lease fencing uses a monotonic generation token incremented on takeover, recorded in lease objects and verified on persisted quiesce-state writes, pending live-drill result writes, peer dispatch requests, and release; release requires matching owner, run ID, generation, and current ETag. Lease acquisition is two-phase: acquire the caller's lease, re-read the peer namespace lease, apply a deterministic tie-break, and re-verify the caller's own lease (owner/run ID/ETag) before proceeding, so an expired or taken-over lease cannot proceed. A residual check-then-act window remains for target mutations between verification and mutation and is documented in `risks.md`.
- After a clean release the next acquisition starts at generation 1; generation increases only within a takeover chain (takeover of an expired lease increments the prior generation). Generation is therefore a per-takeover-chain token, not a globally monotonic counter across clean release cycles.
- Conditional-write probes use a unique key under the live/control probe namespace (never production `state/`) and clean up probe keys with an unconditional delete on success and failure.

## Consequences

- A provider that ignores conditional headers is rejected before mutation.
- Operators must use a provider with enforced conditional writes.
- Concurrent state writers/takeover races are bounded by ETag CAS, generation-token verification, and lease-loss detection; target mutation still has a residual check-then-act window documented in `risks.md`.

## Amendment (2026-12-25)

SAF-001 and DRL-009 replace the acquisition-timestamp tie-break in Decision with asymmetric fail-closed exclusion: the pre-acquire peer check fails closed immediately on any active peer lease; after acquiring its own lease, a live drill releases and fails on any active production lease, while a production run polls the live control lease for up to 5 seconds and then releases and fails if it remains active. A peer lease is active only when `expires_at` is later than S3 server time; malformed or unreadable peer leases fail closed, and the caller re-verifies its own lease after exclusion. SAF-009 and SAF-015 clarify that quiesce state is validated before every persistence, `phase` never regresses once `mutated=true`, and a multi-component restore stays `phase=mutating` while later components stage. The tie-break sentence in Decision is amended accordingly.

## Amendment (2026-12-25) — S2-1

Conditional `DeleteObject` (`If-Match`) is no longer required for lease release or probed. `Lease.Release` and cleanup release write a `released: true` lease tombstone with conditional `PutObject` (`If-Match`), and acquisition treats a released lease identically to an expired or absent lease for `If-Match` takeover. The six-step OPS-016 probe runs during `fudgectl init`, `fudgectl sync`, and `fudgectl doctor`, using an unconditional cleanup delete and verifying absence; lease-acquiring operations rely on conditional lease writes and do not repeat the full probe on every run.

## Alternatives considered

- Treat conditional-write failures as warnings — rejected because concurrent mutating operations could overlap.
- External lock service — rejected as out-of-scope infrastructure.
