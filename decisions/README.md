# Architecture Decision Records

Accepted decisions and their rationale. ADRs are non-normative: normative behavior lives in [requirements/](../requirements/). Accepted ADRs are immutable in substance; supersede with a new number when reversing or replacing a decision. Later accepted requirements or ADRs may amend a clause without reversing the decision; record each amendment as a dated `Amended by` note in the ADR body while its Status remains `accepted`. Substantive reversals require a new superseding ADR.

## Index

| ADR | Decision | Status |
|---|---|---|
| [0001](0001-two-binaries.md) | Two binaries: operator `fudgectl` and one-shot host `fudge` | accepted |
| [0002](0002-restic-shared-repo.md) | restic as backup engine; one shared repo per project/env | superseded by ADR-0024 |
| [0003](0003-signed-run-record.md) | Signed run record is the commit point (no restic manifest) | accepted |
| [0004](0004-s3-lease.md) | S3 conditional-write lease fences mutating operations | superseded by ADR-0019 |
| [0005](0005-coordinator-peer-wireguard.md) | Coordinator orchestrates peers over uncloud WireGuard SSH; explicit coordinator | superseded by ADR-0025 |
| [0006](0006-stage-and-swap-restore.md) | Stage-and-swap restore; fail-closed preflight; no app start after mutation failure | superseded by ADR-0021 |
| [0007](0007-supported-drivers-only.md) | Explicit supported drivers only; no arbitrary scripts or hooks | accepted |
| [0008](0008-explicit-quiesce-list.md) | Quiesce is an explicit uncloud service list; no custom scripts | accepted |
| [0009](0009-drill-modes.md) | Offline drill is data-only on a standalone host; live drill targets a non-production context | superseded by ADR-0023 |
| [0010](0010-shared-production-credentials.md) | Shared S3/repo credentials on production hosts (accepted risk) | superseded by ADR-0022 |
| [0011](0011-system-ssh-defaults.md) | System SSH defaults with manual firewall/key lifecycle (accepted risk) | superseded by ADR-0025 |
| [0012](0012-canonical-schedule.md) | Canonical schedule expression derived to systemd and Healthchecks settings | superseded by ADR-0017 |
| [0013](0013-per-driver-verification.md) | Verification is per-driver only; app-level behavior is operator/IaC responsibility | superseded by ADR-0030 |
| [0014](0014-single-bucket.md) | Single S3 bucket per env, no replica (accepted risk) | accepted |
| [0015](0015-strict-layered-config.md) | Strict layered config: base + env overlay + operator-local env file | accepted |
| [0016](0016-component-identity-and-mapping.md) | Stable component names with aliases; current config is restore destination authority | superseded by ADR-0018 |
| [0017](0017-canonical-schedule-semantics.md) | Canonical schedule semantics | accepted |
| [0018](0018-component-identity-table-key.md) | Component identity is the driver table key | accepted |
| [0019](0019-conditional-write-lease-cas.md) | Conditional-write proof, lease CAS, and heartbeat cancellation | accepted |
| [0020](0020-verification-manifests.md) | Verification manifests in signed run records | accepted |
| [0021](0021-safety-copies-mutation-boundary-mysql-swap.md) | Safety-copy retention, mutation boundary, and MySQL swap | accepted |
| [0022](0022-secret-handling-redaction.md) | Secret handling, minimal environments, and centralized redaction | accepted |
| [0023](0023-drill-isolation-credential-scope.md) | Drill isolation and credential scope | accepted |
| [0024](0024-serialized-backup-lease.md) | Serialized backup execution under the project lease | accepted |
| [0025](0025-host-key-pinning-ipv4.md) | Host-key pinning, IPv4-only peer transport, restricted coordinator key | accepted |
| [0026](0026-streaming-deadlines.md) | Streaming subprocess I/O and enforceable deadlines | accepted |
| [0027](0027-hook-containers.md) | Hook containers excluded from quiesce and component resolution | accepted |
| [0028](0028-manual-repo-password-rotation.md) | Manual restic repository password rotation in v1 | superseded by ADR-0032 |
| [0029](0029-backup-prune-deadline-budget.md) | Backup and prune deadline budget | accepted |
| [0030](0030-verification-manifests-amend-adr-0013.md) | Verification manifests amend ADR-0013 per-driver wording | accepted |
| [0031](0031-operator-live-verify-command.md) | Optional operator-local live drill verification command | accepted |
| [0032](0032-per-role-restic-keys.md) | Per-role peer/drill restic keys and automated role key rotation (supersedes ADR-0028) | accepted |
| [0033](0033-peer-protocol-versioning.md) | Coordinator-to-peer protocol versioning and fail-closed mixed-version upgrades | accepted |
| [0034](0034-embedded-release-host-binaries.md) | Embed pinned host binaries in release `fudgectl` | accepted |
| [0035](0035-release-distribution-and-homebrew-tap.md) | Release distribution and Homebrew tap | accepted |

## Current accepted architecture (supersession summary)

The index above is authoritative for status. This summary collapses supersession
chains to the accepted decision that governs current behavior:

- Lease locking and conditional writes: ADR-0019 (supersedes ADR-0004).
- Stage-and-swap restore, safety-copy retention, and failure boundaries: ADR-0021 (supersedes ADR-0006).
- Drill isolation and credential scope: ADR-0023 (supersedes ADR-0009).
- Secret handling and least-privilege credentials: ADR-0022 (supersedes ADR-0010).
- Coordinator-to-peer transport and host-key pinning: ADR-0025 (supersedes ADR-0005 and ADR-0011).
- Canonical schedule derivation: ADR-0017 (supersedes ADR-0012).
- Verification manifests and per-driver verification: ADR-0020 and ADR-0030 (ADR-0030 supersedes ADR-0013); optional operator-local live drill verification: ADR-0031 (amends ADR-0030's no-app-hook clause; ADR-0030 remains accepted).
- Component identity and restore mapping: ADR-0018 (supersedes ADR-0016).
- Shared restic repository and serialized backup execution: ADR-0002 with ADR-0024 (ADR-0024 supersedes ADR-0002).
- Release packaging and embedded host binaries: ADR-0034.
- Release distribution and Homebrew tap: ADR-0035.

## Template

```markdown
# ADR-XXXX — Title

- **Status:** proposed | accepted | superseded by ADR-YYYY
- **Supersedes:** —
- **Amended by:** — (optional dated note, e.g. `2026-12-25 — CFG-005`)

## Context
What forces are at play.

## Decision
What was decided.

## Consequences
What becomes easier or harder, and accepted risks.

## Alternatives considered
Other options and why they were rejected.
```
