# ADR-0020 — Verification manifests in signed run records

- **Status:** accepted
- **Supplements:** ADR-0003, ADR-0030

## Context

Existence and `SELECT 1` checks accept empty or incomplete restores; a signed record must carry enough evidence to prove restored content matches the backup.

## Decision

- Each committed component carries a verification manifest embedded in the signed run record (no separate restic manifest):
  - databases: schema-qualified `tables` with exact row counts, `objects` (views/routines/triggers/events), and `stream_sha256` of dump bytes;
  - volumes/paths: `file_count`, `total_bytes`, and `tree_hash` over sorted relative paths and contents;
  - `empty=true` only for explicitly empty components.
- Backup validation requires a manifest for every component; restore and drills fail closed on missing manifests, hash mismatches, zero results without `empty=true`, or any table/row/object/tree mismatch.
- Legacy manifest-less records are ineligible for restore/drill; operators re-run backup.

## Consequences

- Empty or corrupted snapshots cannot pass verification.
- Record size grows slightly; legacy records require a new backup.

## Alternatives considered

- Separate manifest object in S3 — rejected because it breaks the run-record commit-point model.
- Canary-only checks — rejected because they do not detect partial or altered data.
