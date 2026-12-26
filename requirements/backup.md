# Backup requirements

Owns scheduled and adhoc backup flow, post-run validation, run-record commit timing, and retention/prune selection. Restic repo layout, snapshot tags, run-record schema and signing, and secrets live in [storage.md](storage.md); lease, quiesce, crash, and failure cross-cutting rules in [safety.md](safety.md); per-driver dump/check details in [drivers.md](drivers.md); CLI flags, dry-run, and exit codes in [cli.md](cli.md); coordinator/peer dispatch in [coordination.md](coordination.md); timer schedule in [provisioning.md](provisioning.md); Healthchecks pings in [operations.md](operations.md).

### BKP-001 — Execute the scheduled backup flow from the coordinator timer
**EARS:** When the coordinator's systemd timer fires, the coordinator fudge shall execute the scheduled backup flow.
**Verify:** contract
**Stories:** US-004
**Decision:** ADR-0001, ADR-0017

### BKP-002 — Route adhoc backup through the coordinator backup path
**EARS:** When `fudgectl backup run` executes, `fudgectl` shall SSH to the coordinator and invoke the same coordinator backup path as scheduled runs.
**Verify:** contract
**Stories:** US-005
**Decision:** ADR-0025

### BKP-003 — Run adhoc backup detached on the coordinator
**EARS:** When `fudgectl backup run` starts a backup, the backup shall run detached on the coordinator so operator SSH loss or Ctrl-C cannot abort it mid-quiesce, and `fudgectl` shall stream remote stdout/stderr incrementally with redaction and bounded buffers (at most 4 MiB captured per stream), relay the remote exit code (including exit codes greater than 1), and read structured results from a separate result file.
**Verify:** unit, contract
**Stories:** US-005, US-016
**Decision:** ADR-0001, ADR-0026

### BKP-004 — Acquire the lease and ensure the repo before quiesce
**EARS:** Before any quiesce, the coordinator shall acquire the S3 project lease per [safety.md](safety.md), verify lease ownership, immediately classify and recover stale quiesce state per SAF-015 before plan, repository, or volume checks, and ensure the restic repo exists per [storage.md](storage.md). When the repository already exists, the coordinator shall clear stale restic locks with `restic unlock` under that lease before peer steps or any other repository mutation; when it is missing, the coordinator shall initialize it without `restic unlock`.
**Verify:** contract
**Stories:** US-004, US-005
**Decision:** ADR-0019

### BKP-005 — Quiesce before dumping and restart before validation
**EARS:** During a backup run, the coordinator shall quiesce-stop the configured services before any component dump and quiesce-start them before validation, following [safety.md](safety.md). A quiesce stop or backup driver-step failure before the first writable mutation shall follow SAF-010 detached pre-mutation cleanup and must never write a committed run record.
**Verify:** contract
**Stories:** US-004, US-005
**Decision:** ADR-0008

### BKP-006 — Run local dumps and dispatch peer dumps over SSH
**EARS:** The coordinator shall execute its locally assigned component dumps and dispatch each peer's assigned dumps over SSH to the peer fudge in parallel across hosts within one backup run, verifying lease ownership before each local dump and each peer dispatch. Peer backup dumps require lease ownership and run read-write; peer restore and preflight runs receive explicit read-only mode (`--read-only`, `--no-lock`); a standalone mutating peer run without a lease is refused per COORD-005.
**Verify:** unit, contract
**Stories:** US-004, US-005
**Decision:** ADR-0025, ADR-0007, ADR-0024

### BKP-007 — Validate one snapshot per host and component
**EARS:** After quiesce start, the coordinator shall query restic snapshots `--json --tag run=<id>` and assert that every configured host and component has exactly one snapshot.
**Verify:** contract
**Stories:** US-013
**Decision:** ADR-0003

### BKP-008 — Check repository structure and index
**EARS:** The coordinator shall run `restic check` for structure and index by default and optionally pass the configured `[validation] read_data_subset` as `restic check --read-data-subset` using restic's percentage, byte-size, or `n/t` shard-fraction grammar per CFG-021, or run dump parse per [config.md](config.md); backup validation shall require a verification manifest for every component that satisfies STO-006 and is tied to the component's exact snapshot, rejecting missing, malformed, version-mismatched, or snapshot-mismatched manifests. Postgres table counts/objects shall be captured from the exported snapshot shared with `pg_dump --snapshot`; MySQL counts/objects shall be captured while the driver holds `FLUSH TABLES WITH READ LOCK` through manifest capture and single-transaction dump snapshot start, and shall hold a DDL-blocking backup lock (MySQL 8/9 `LOCK INSTANCE FOR BACKUP`; MariaDB 10.4+ `BACKUP STAGE START`/`BLOCK_DDL` on a dedicated session) for the remainder of the dump while releasing FTWRL as soon as the dump stream reaches table/object output (or on failure) per DRV-011, so DML writes resume during the remainder of the dump while schema/object metadata and the manifest/dump describe the same consistent point in time; engines without a DDL-blocking backup lock keep FTWRL through the dump (MySQL cannot share its dump snapshot with a separate session, so restore/drill manifest verification is the authoritative tie and mismatch fails closed); volume/path tree manifests shall be computed under the quiesced-writer stability window. When dump parse validation is enabled, the snapshot dump stream hash shall be verified against `stream_sha256`; restore and drills always verify the stream hash before applying data. Dump parse validation shall verify the full decompressed stream hash on server-side checks rather than discarding the compressed byte count. Omitted `[validation].read_data_subset` defaults to `"5%"` per CFG-021; operators with tight deadlines may set a smaller subset or disable dump parse, accepting the documented validation-depth tradeoff.
**Verify:** unit, contract
**Stories:** US-013
**Decision:** ADR-0024, ADR-0020

### BKP-009 — Commit only after validation succeeds
**EARS:** After validation succeeds, the coordinator shall sign and write a committed run record per [storage.md](storage.md). A failure after the run record is committed shall leave that record and its snapshots intact, fail the backup nonzero when lease ownership/finalization fails, and still send a failure ping per [operations.md](operations.md).
**Verify:** contract
**Stories:** US-004, US-005, US-013
**Decision:** ADR-0003

### BKP-010 — Record validation failure and keep snapshots
**EARS:** When validation fails, the coordinator shall exit nonzero, write a failed run record, and keep snapshots for inspection. After quiesced services are restarted and verified, the coordinator shall persist quiesce state `phase=complete`; if cleanup or validation fails after services are restarted, `phase=complete` records the quiesce lifecycle only and the failed run record preserves the backup outcome.
**Verify:** contract
**Stories:** US-013, US-016
**Decision:** ADR-0003

### BKP-011 — Prune after a successful validated backup
**EARS:** After a successful validated backup (scheduled or adhoc), the coordinator shall run `restic forget --prune` for retention under the same lease and operation context/heartbeat within the configured `[deadlines].prune` phase (default `30m`) under the derived backup unit deadline (`[deadlines].backup + [deadlines].prune + 5m` finalization reserve; default `65m`) per CFG-025 and SAF-013, with the prune deadline capped at the earlier of now + the configured prune deadline and the parent deadline minus a 5m finalization reserve; standalone prune shall likewise verify lease ownership, ensure the repository exists, clear stale restic locks with `restic unlock` under the lease when it exists, and surface lease-release errors; non-lease prune failure shall be surfaced per [operations.md](operations.md) without failing the validated backup, while lease loss or finalization failure shall fail the backup nonzero and send `/fail` with the committed run record preserved.
**Verify:** contract
**Stories:** US-004, US-015
**Decision:** ADR-0024, ADR-0019

### BKP-012 — Keep the last N committed runs
**EARS:** Retention shall keep `keep_last` eligible committed runs per project/env and compute exact snapshot IDs from retained run records; committed records that are ineligible (for example missing or partial manifests) are treated with failed records for age-based retention (reported as retained-ineligible when retention proceeds) and do not satisfy the refusal guard, which prevents pruning whenever no eligible committed run exists.
**Verify:** unit, contract
**Stories:** US-015
**Decision:** ADR-0024

### BKP-013 — Retain failed runs for a bounded window
**EARS:** Retention shall keep failed and incomplete runs, including valid committed records that fail eligibility due to incomplete components or invalid manifests, for the bounded `keep_failed_days` age window; no count bound applies.
**Verify:** unit, contract
**Stories:** US-015
**Decision:** ADR-0024

### BKP-014 — Refuse prune without a committed run
**EARS:** The coordinator shall refuse prune when no valid, non-tombstoned, eligible committed run exists, so prune never runs with zero restorable committed runs; valid committed records that are ineligible (for example missing or partial manifests) do not satisfy this guard, and are reported as incomplete/failed-retained only when retention proceeds with at least one eligible committed run.
**Verify:** unit, contract
**Stories:** US-015
**Decision:** ADR-0024

### BKP-015 — Tombstone or delete pruned run records
**EARS:** After successful prune of the exact snapshot IDs, the coordinator shall tombstone (not delete) the pruned run records and shall not tombstone a run record before its snapshots are pruned. Prune shall be crash-idempotent: it shall filter target snapshot IDs to those still present, skip `restic forget` when none exist, verify every target snapshot ID is absent before tombstoning, and retry tombstoning records whose snapshots are already absent after a prior partial prune. Tombstones shall be signed per STO-006, STO-007, and ADR-0003 and accepted only with a valid signature; invalid, mismatched, or unverifiable tombstones fail closed for the affected run ID rather than being silently ignored or wedging unrelated runs. Retention shall refuse to prune when no eligible committed run exists, even if ineligible committed or failed records exist.
**Verify:** contract
**Stories:** US-015
**Decision:** ADR-0003

### BKP-016 — Never apply S3 lifecycle rules to the restic repo
**EARS:** The system shall not apply S3 lifecycle rules to the restic repo or to immutable evidence prefixes (`runs/`, `drills/`). Noncurrent-version expiration lifecycle rules outside those prefixes (including `restic/` noncurrent versions) are permitted when versioning is enabled.
**Verify:** contract
**Stories:** US-015, US-019
**Decision:** ADR-0024, ADR-0014

### BKP-017 — Run retention only from the coordinator under lease
**EARS:** The coordinator alone shall run retention, either after a successful validated backup or via `fudgectl prune`, under the S3 project lease and heartbeat, bounded by the deadlines in SAF-013.
**Verify:** contract
**Stories:** US-015
**Decision:** ADR-0019

### BKP-018 — Select latest from committed verified runs only
**EARS:** The system shall select latest for restore as the newest committed, verified run record whose snapshots cover the full expected component snapshot set recorded in that run record, skipping partial and failed runs. This expected set is the run record's recorded expected component set, not current config; current-config matching may report unmatched snapshots per RST-015. Ordering shall use run start timestamp (falling back to finish timestamp or run ID timestamp) with run ID as deterministic tie-break; status shall report newer failed or invalid records as warnings.
**Verify:** unit, contract
**Stories:** US-007, US-009, US-011, US-013
**Decision:** ADR-0003

### BKP-019 — Accept an explicit run only when committed and verified
**EARS:** The system shall accept an explicit `--run <id>` only when that run record is committed and verified and its snapshots cover the run record's expected component snapshot set; failed, partial, or unverified runs shall be rejected.
**Verify:** unit, contract
**Stories:** US-007, US-009, US-011
**Decision:** ADR-0003

### BKP-020 — Report orphan snapshots during prune
**EARS:** During prune, the coordinator shall report snapshots whose run ID matches no retained run record, including untagged snapshots, and shall not delete them automatically. Prune failure records shall include the prune error and exit status, and later backups shall surface unresolved prune failures per [operations.md](operations.md).
**Verify:** contract
**Stories:** US-015
**Decision:** ADR-0003

## Non-normative clarifications

`keep_failed_days` is age-based only, and retention runs after both scheduled and adhoc backups. A failed backup after a committed run record preserves the committed record; prune failure is recorded separately and surfaced without failing the validated backup unless lease ownership or finalization failed.
