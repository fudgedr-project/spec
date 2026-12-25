# ADR-0003 — Signed run record is the commit point (no restic manifest)

- **Status:** accepted
- **Supersedes:** —
- **Amended by:** 2026-12-25 — CFG-018, STO-007 (historical verification keys; signed state objects)

## Context

Snapshots alone do not prove a run was complete, validated, or authorized. Restore, retention, and doctor need a trustworthy record of what a run contained.

## Decision

- The coordinator writes a signed JSON run record under `<project>/<env>/runs/` atomically, only after validation succeeds (`committed`) or on failure (`failed`).
- The record includes schema/version, run ID, project/env, status, timestamps, config hash, `expected_components`, component snapshot metadata, restic-check summary, verification summary, tool versions, and error/reason.
- No separate restic manifest; snapshots remain plain restic data tagged with project, env, host, run ID, and `component=<name>`.
- Signatures use Ed25519; the primary public key is pinned in `[signing] public_key`, additional rotation-overlap keys may be listed in `[signing] trusted_public_keys`, and the private key lives on the operator/coordinator only.
- Pruned records are tombstoned with a separately signed tombstone object under `runs/tombstones/`; invalid tombstones fail closed.
- Rotation adds the new key as primary, keeps the prior key in `trusted_public_keys` during overlap, updates the private key, and syncs; revocation removes the prior key from `trusted_public_keys`, intentionally making records/tombstones/markers signed only by it fail closed.

## Consequences

- Restore, latest selection, prune, and doctor trust only verified records.
- Failed runs are recorded for inspection and retention but are never eligible for restore.
- `latest` means the newest committed verified run with the full `expected_components` snapshot set and valid snapshot-tied manifests; ordering uses run start timestamp with run ID tie-break, and status warns about newer failed/invalid records.
- Historical records remain verifiable across key rotation while the old public key remains trusted; replay of old signed records/tombstones/markers over newer objects is a documented residual risk mitigated by ETag CAS and object versioning/Object Lock where available.

## Amendment (2026-12-25)

CFG-018 and STO-007 add `[signing] historical_public_keys` as `<base64-public-key>@<revoked_at>` entries accepted only for run records, tombstones, drill markers, and signed state objects timestamped at or before `revoked_at` and never used for new writes. Revocation still removes the prior key from `trusted_public_keys` and post-revocation objects signed only by it fail closed; pre-revocation objects remain verifiable through the historical key entry. The revocation bullet in Decision is amended to that extent.

## Alternatives considered

- Rely on restic snapshot tags alone — rejected: no validation or authenticity signal.
- Unsigned manifest in S3 — rejected: tampering and accidental deletion risk.
- Database index — rejected: adds a service and state outside the bucket.
