# Operations requirements

This file owns Healthchecks integration, doctor checks, status, verify, and prune surfacing behavior. CLI commands, flags, and exit codes belong to [cli.md](cli.md); drill SLA evaluation to [drills.md](drills.md); lease and stale quiesce cleanup to [safety.md](safety.md); storage layout, signing, and retention evidence to [storage.md](storage.md); config schema to [config.md](config.md); validation rules to [config.md](config.md) and [drivers.md](drivers.md).

### OPS-001 — Optional Healthchecks configuration
**EARS:** Healthchecks integration shall be optional, with `HEALTHCHECKS_API_KEY` provided operator-only and `HEALTHCHECKS_PING_KEY` or ping URLs provided coordinator-only in the env file, and doctor shall report an informational advisory when keys are absent so a healthy cluster reports zero warnings.
**Verify:** unit, contract
**Stories:** US-017
**Decision:** ADR-0017

### OPS-002 — Auto-provisioned Healthchecks checks
**EARS:** `fudgectl sync` shall auto-provision or update Healthchecks checks for backup, offline drill, and live drill per project/env via the Healthchecks Management API.
**Verify:** unit, contract
**Stories:** US-003, US-017
**Decision:** ADR-0017

### OPS-003 — Healthchecks check slugs
**EARS:** The system shall name checks with sanitized collision-free slugs derived from the scoped key `<project>-<env>-<first8hex(sha256(project+"\x00"+env))>` followed by `-backup`, `-offline-drill`, or `-live-drill`, addressed by ping-key or slug URLs, and shall verify the exact ownership tag `fudgedr-<scoped-key>` before updating or deleting a check.
**Verify:** unit, contract
**Stories:** US-017
**Decision:** ADR-0017

### OPS-004 — Check period and grace derivation
**EARS:** Healthchecks check period and grace shall be derived from the canonical schedule and drill cadence: the backup check derives period from the canonical schedule and grace from 1h unless overridden; `[healthchecks].period` and `[healthchecks].grace` override the backup check only; offline and live drill checks derive period from `[drill].offline_every` and `[drill].live_every` and grace from `[drill].grace`, using a documented 365-day sentinel period when a cadence is disabled.
**Verify:** unit, contract
**Stories:** US-017
**Decision:** ADR-0017

### OPS-005 — Ping lifecycle and bounded body
**EARS:** The system shall send Healthchecks `/start`, success, and `/fail` pings, with `/fail` and any warning text in a success ping carrying a redacted, size-bounded log body; ping bodies shall preserve the failure reason and prune failure detail while redacting secrets and bounding length.
**Verify:** contract
**Stories:** US-017
**Decision:** ADR-0017

### OPS-006 — Ping ownership
**EARS:** The coordinator fudge shall ping on every scheduled and adhoc backup attempt, and `fudgectl` shall ping on offline and live drill attempts. An attempt is any non-dry-run invocation that passes CLI/config usage validation (exit-2 errors are not attempts) and reaches the ping owner, including lease contention, coordinator/context/signing-key verification failure, SSH/preflight failure, and pre/post-mutation failure. The ping owner shall send `/start` at attempt start before lease acquisition and `/fail` on every failed attempt path.
**Verify:** contract, e2e
**Stories:** US-004, US-005, US-010, US-011, US-017
**Decision:** ADR-0017

### OPS-007 — Best-effort pings with fail on all paths
**EARS:** Ping failures shall be best-effort warnings that do not fail a backup run or drill, and `/fail` shall be sent on all failure paths of backup and drill attempts per OPS-006, including lease contention, early verification failures, post-commit validation/finalization/lease-loss failures, and pre-mutation cleanup failures; a successful validated backup that only has a non-lease prune failure sends its success ping with the prune warning and no `/fail`.
**Verify:** contract, e2e
**Stories:** US-016, US-017
**Decision:** ADR-0017

### OPS-008 — Check cleanup on project/env removal
**EARS:** When an operator removes an env overlay and runs `fudgectl sync`, the system shall delete the Healthchecks checks for state entries whose overlay no longer exists, remove each state entry only after successful deletion, and surface cleanup failures without dropping the state entry so cleanup is retried on the next sync; a missing overlay shall be confirmed by an absent-file error (or equivalent), and permission, I/O, or other stat errors shall fail cleanup without deleting checks or state.
**Verify:** unit, contract
**Stories:** US-017, US-018
**Decision:** ADR-0017

### OPS-009 — No built-in notification hooks in v1
**EARS:** The system shall not provide built-in notification hooks in v1, delegating alerting to Healthchecks.
**Verify:** contract
**Stories:** US-017
**Decision:** ADR-0017

### OPS-010 — Doctor exit and advisory semantics
**EARS:** `fudgectl doctor` shall exit nonzero on failures and reserve warnings for actionable checks; an informational advisory is reported as an advisory without emitting a warning or failing, so a healthy cluster reports zero warnings; static informational advisories (single-copy, manual SSH/firewall, disabled Healthchecks) are reported this way, every failure includes a concrete remediation command, and doctor verifies the latest committed backup is fresh within the canonical schedule plus a 1h grace; stale quiesce state requiring operator action, stale cleanup failures, invalid signatures/trust, live-credential scope mismatches, overdue backup or drill SLAs, and conditional-write unsupported failures are failures, while active lease/state and healthy repository are reported without false stale flags.
**Verify:** contract
**Stories:** US-012
**Decision:** ADR-0001

### OPS-011 — Doctor config and compose validation
**EARS:** Doctor shall validate config and compose inputs for service and volume names, quiesce coverage, host assignments, bind mounts, signing trust keys, drill target distinctness, and single-host live-target rules per [config.md](config.md) and [drivers.md](drivers.md).
**Verify:** contract, e2e
**Stories:** US-001, US-012
**Decision:** ADR-0007, ADR-0015

### OPS-012 — Doctor verifies host machine names
**EARS:** Doctor shall verify that production host machine names exist in the Uncloud context and shall verify drill-host standalone isolation per DRL-001, failing closed if the drill host duplicates a production target or exposes an uncloud socket or production machine identity.
**Verify:** contract
**Stories:** US-012
**Decision:** ADR-0025

### OPS-013 — Doctor verifies SSH reachability
**EARS:** Doctor shall verify operator-to-host SSH and coordinator-to-peer WireGuard SSH reachability and report manual firewall and key prerequisites.
**Verify:** contract, e2e
**Stories:** US-012
**Decision:** ADR-0025

### OPS-014 — Doctor verifies binary versions and config hashes
**EARS:** Doctor shall verify that fudge and restic versions, config hashes, and production-host uncloudd compatibility against the compiled pin are in sync on all hosts, including the drill host.
**Verify:** contract
**Stories:** US-012
**Decision:** ADR-0015, ADR-0025

### OPS-015 — Doctor verifies restic repository access
**EARS:** Doctor shall verify that the restic repository exists and is accessible and shall report a warning when a configured peer or drill role would fall back to `RESTIC_PASSWORD` because its role-specific restic password is unset or equal to `RESTIC_PASSWORD`, or when configured peer and drill role passwords are equal to each other.
**Verify:** unit, contract
**Stories:** US-012
**Decision:** ADR-0024, ADR-0032

### OPS-016 — Doctor probes S3 conditional-write support
**EARS:** `fudgectl init`, `fudgectl sync`, and `fudgectl doctor` shall probe S3 conditional-write support for the lease using a unique probe key under the probe namespace (`<project>/<env>/probes/` for production and `<project>/<env>/live/<target-env>/probes/` for live control; never production `state/`): (1) conditional create (`If-None-Match: *`) of the unique probe key must succeed; (2) immediately after create, HEAD, GET, and LIST (`ListObjectsV2`) must show the probe object; (3) a second conditional create on the same key must fail with precondition; (4) a conditional update with the current ETag must succeed; (5) a conditional put with a stale ETag must fail with precondition; (6) an unconditional cleanup delete must succeed and immediately afterward HEAD, GET, and LIST must show the probe object absent; probe keys shall be cleaned up with a fresh bounded context on success, failure, cancellation, and ambiguous create, and cleanup shall be verified by HEAD. On versioned buckets the probe shall verify unconditional delete and absence semantics under delete-marker handling. Any provider not enforcing every step, including immediate read-after-write and list consistency, is unsupported and operations shall fail closed with no fallback. Lease-acquiring operations shall rely on conditional lease writes (`If-None-Match`/`If-Match` PutObject) and fail closed when precondition enforcement fails; they shall not repeat the full six-step probe on every run.
**Verify:** unit, contract
**Stories:** US-012, US-016
**Decision:** ADR-0019

### OPS-017 — Doctor validates signed run records
**EARS:** Doctor shall validate signed run records and drill markers per [storage.md](storage.md), accept signatures from the configured primary or trusted verification keys, reject unknown keys and signature-invalid records, and report invalid or newer failed records without hiding the latest committed run.
**Verify:** contract
**Stories:** US-012, US-013
**Decision:** ADR-0003

### OPS-018 — Doctor surfaces prune failures
**EARS:** Doctor shall surface recorded prune failures from run records and local prune-failure state, including the error and exit status, and flag unresolved prune failures until a later successful prune clears them.
**Verify:** unit, contract
**Stories:** US-012, US-015
**Decision:** ADR-0024, ADR-0003

### OPS-019 — Doctor checks Healthchecks existence and freshness
**EARS:** When Healthchecks is enabled, doctor shall verify that checks exist and match the schedule and grace, and report last ping and freshness.
**Verify:** contract
**Stories:** US-012, US-017
**Decision:** ADR-0017

### OPS-020 — Doctor flags undeclared storage and missing drivers
**EARS:** Doctor shall fail and exit nonzero on undeclared volumes or bind mounts and missing drivers.
**Verify:** contract
**Stories:** US-012
**Decision:** ADR-0007

### OPS-021 — Doctor single-copy risk informational advisory
**EARS:** Doctor shall report a single-copy risk informational advisory because each environment uses one S3 bucket with no replica; it shall be reported as an informational advisory (not a warning) and shall not fail doctor or cause a healthy cluster to report warnings.
**Verify:** contract
**Stories:** US-012
**Decision:** ADR-0014

### OPS-022 — Doctor reports manual SSH and firewall risk
**EARS:** Doctor shall report manual SSH, firewall, and key lifecycle prerequisites as informational advisories and that TOFU and firewall drift are not enforced by fudge; when a peer or standalone drill `host_key` is pinned, TOFU risk is limited to hosts without a pinned key, and doctor reports active healthy leases and disabled cadences as informational rather than warnings.
**Verify:** contract
**Stories:** US-012
**Decision:** ADR-0025

### OPS-023 — Status reports operational state
**EARS:** `fudgectl status` shall report the latest committed run and whether it is eligible (its snapshots cover the run record's expected component snapshot set), newer failed or invalid run records as warnings, drill markers verified per [storage.md](storage.md), pending drill result, lease and quiesce state (including live-drill state and pending state when present), prune failures, and warnings; text output shall include a concise summary header (latest run age, next timer, overdue drill SLAs) followed by all of these fields.
**Verify:** unit, contract
**Stories:** US-014
**Decision:** ADR-0003

### OPS-024 — Verify checks records, repository, and snapshots
**EARS:** `fudgectl verify` shall validate signed run records, restic repository integrity, and snapshot existence.
**Verify:** unit, contract, e2e
**Stories:** US-013
**Decision:** ADR-0003

### OPS-025 — Prune failure surfaced without failing backup
**EARS:** When retention prune fails, the system shall surface the failure in logs, doctor, persisted prune-failure state (`state/prune.json`), status, and the validated backup's bounded Healthchecks success ping body without sending `/fail` or failing the validated backup; lease loss or finalization failure after commit is a backup failure that sends `/fail` while preserving the committed record.
**Verify:** contract, e2e
**Stories:** US-015
**Decision:** ADR-0003

### OPS-026 — Doctor probes live-target credential scope
**EARS:** `fudgectl doctor` shall probe live drill context credentials against STO-022 only after OPS-016 conditional-write support succeeds: read access to production `runs/`, `drills/`, and `restic/` and read of the exact production lease object `<project>/<env>/locks/lease.json` must succeed; read/write/delete of the live control namespace `<project>/<env>/live/<target-env>/` (including live probes) must succeed; conditional create/update of a unique sentinel under `<project>/<env>/live/<target-env>/probes/` must succeed and unconditional cleanup delete with HEAD absence verification must succeed; the exact production lease object shall never be written or deleted by doctor, and conditional write/delete attempts against `<project>/<env>/locks/lease.json` must fail with access denied; writes/deletes to production `runs/`, `drills/`, `restic/`, `state/`, `probes/`, and other `locks/` keys must fail with access denied; listing the bucket root, production `state/`, `locks/`, or `probes/` prefixes, another project prefix, another env prefix, or another live target prefix must fail with access denied; write/delete outside the environment prefix (including another project's or env's lease, live namespace, or probe keys) must fail with access denied; any mismatch fails doctor closed. Doctor shall also warn when the Healthchecks API key is set without a ping key or ping URLs so pings would silently no-op.
**Verify:** unit, contract
**Stories:** US-012, US-019
**Decision:** ADR-0022, ADR-0023

### OPS-027 — Emit optional Prometheus textfile metrics
**EARS:** When `[metrics].textfile` is configured, the coordinator shall atomically write Prometheus textfile gauges by reading and merging any existing textfile so unrelated gauges are preserved, then writing a temporary file with mode 0644, fsync, and rename; the gauges shall be `fudge_backup_last_attempt_timestamp_seconds` (attempt completion time), `fudge_backup_last_attempt_success` (1 when the attempt exits successfully, including warnings; 0 on any failure including post-commit finalization or lease loss), `fudge_backup_last_attempt_duration_seconds` (wall-clock duration from attempt start through finalization), and `fudge_backup_last_run_bytes` (sum of non-negative component `uncompressed_bytes` values plus volume/path manifest `total_bytes` values recorded in the committed run record produced by the attempt, or zero when the attempt produced no committed run record) after every non-dry-run scheduled or adhoc backup attempt; `fudge_operation_last_attempt_timestamp_seconds{operation="<operation>"}`, `fudge_operation_last_attempt_success{operation="<operation>"}`, and `fudge_operation_last_attempt_duration_seconds{operation="<operation>"}` after every non-dry-run restore, recover, prune, or live-drill attempt (success or failure, with `operation` set to `restore`, `recover`, `prune`, or `live_drill`; duration from attempt start through finalization); `fudge_lease_age_seconds` (seconds since the active lease `acquired_at`, or -1 when no lease object exists), `fudge_quiesce_stale_state` (1 when doctor classifies stale quiesce state requiring cleanup or operator action, otherwise 0), and `fudge_drill_last_success_age_seconds{kind="offline"|"live"}` (seconds since the last successful drill, or -1 when the marker is absent or records no successful drill) when `fudgectl doctor` completes; a metrics write failure shall be logged as a warning without changing the operation or doctor outcome or exit status.
**Verify:** unit
**Stories:** US-004, US-005, US-012
**Decision:** ADR-0001, ADR-0003

### OPS-028 — Check disk headroom before mutations
**EARS:** `fudgectl doctor` shall report `disk-coordinator-cache` for the coordinator restic cache (`FUDGE_RESTIC_CACHE_DIR` or `/var/lib/fudge/cache`), `disk-peer-<machine>` for each peer scratch and spool root (`/var/lib/fudge/scratch` and `/var/lib/fudge/spool`), and `disk-drill` for the drill host scratch and spool roots using local `statfs` for local paths and read-only SSH `df -Pk` probes for remote hosts, warning below 2 GiB free and failing below 1 GiB free or on probe failure with remediation guidance; non-dry-run offline drills shall fail closed before any scratch or host mutation when the local drill scratch root or spool root has less than 1 GiB free, and non-dry-run live drills shall fail closed before restore mutation when the live-target coordinator restic cache, scratch root, spool root, or configured peer scratch/spool roots have less than 1 GiB free or cannot be probed; dry-run drills shall skip disk-headroom probes and perform no host mutation; disk-headroom checks shall never mutate hosts or delete files.
**Verify:** unit
**Stories:** US-010, US-012
**Decision:** ADR-0001, ADR-0023

## Non-normative clarifications

Healthchecks check slugs are lowercased, non-alphanumeric runs collapsed to single dashes, and trimmed (OPS-003), and include the collision-free scoped-key hash suffix. `[healthchecks]` period/grace override the backup check only; drill checks use `[drill]` cadence/grace. Disabled cadences use a 365-day sentinel period documented in OPS-004. OPS-016 uses `<project>/<env>/probes/` (production) and `<project>/<env>/live/<target-env>/probes/` (live control) for lease conditional-write probes, and OPS-026 uses the live control probe namespace `<project>/<env>/live/<target-env>/probes/` for its live-target credential sentinel; STO-022 owns the live-target credential scope.
