# User stories

GWT user stories for operator-visible flows. Each story traces to requirement domains; the reverse mapping is the `**Stories:**` field on each requirement.

## US-001 — Author and validate environment configuration

**Given** an operator with a base `fudge.toml`, an env overlay `fudge.<env>.toml`, and an `env.<env>.sh` secrets file,
**When** the operator validates the environment (directly or via `fudgectl doctor`),
**Then** schema, merge, component alias, host assignment, and compose coverage errors fail closed with actionable messages, and a valid environment resolves deterministically.

**Requirements:** [config.md](requirements/config.md) (`CFG-*`), [drivers.md](requirements/drivers.md) (`DRV-*`)

## US-002 — Initialize a new environment

**Given** Linux hosts with systemd and uncloud initialized, an operator machine with `uc` and SSH access, and a valid config,
**When** the operator runs `fudgectl init`,
**Then** host prerequisites are validated, the coordinator→peer SSH key and pinned host keys are installed, pinned `fudge`/`restic` binaries and merged config/rendered env are placed on all hosts including the drill host, and the restic repository is initialized idempotently.

**Requirements:** [provisioning.md](requirements/provisioning.md) (`PROV-*`), [storage.md](requirements/storage.md) (`STO-*`)

## US-003 — Sync configuration and binaries to hosts

**Given** an initialized environment and changed config, binaries, schedule, or host membership,
**When** the operator runs `fudgectl sync`,
**Then** only changed files are replaced, systemd units/timers are reconciled (coordinator only), removed hosts are cleaned up, healthchecks are provisioned/updated, and manual SSH/firewall prerequisites are reported.

**Requirements:** [provisioning.md](requirements/provisioning.md) (`PROV-*`), [operations.md](requirements/operations.md) (`OPS-*`)

## US-004 — Run a scheduled backup

**Given** a coordinator host with an installed timer and a valid config,
**When** the timer fires,
**Then** the coordinator acquires the lease, quiesces configured services, dumps/backs up assigned components locally and on peers, restarts services, validates snapshots and repository integrity, writes a signed run record, runs retention, releases the lease, and pings Healthchecks.

**Requirements:** [backup.md](requirements/backup.md) (`BKP-*`), [safety.md](requirements/safety.md) (`SAF-*`), [storage.md](requirements/storage.md) (`STO-*`)

## US-005 — Run an adhoc backup

**Given** an operator who wants a backup outside the schedule,
**When** the operator runs `fudgectl backup run` (optionally `--dry-run` or `--json`),
**Then** the run executes detached on the coordinator under the same lease and backup path as scheduled runs, streams logs and exit code back, and dry-run prints the plan without mutation.

**Requirements:** [backup.md](requirements/backup.md) (`BKP-*`), [cli.md](requirements/cli.md) (`CLI-*`)

## US-006 — List backup runs

**Given** signed run records in the env's S3 control prefix,
**When** the operator runs `fudgectl backup list`,
**Then** committed and failed runs are listed with status and metadata, with failed records distinguishable from committed ones.

**Requirements:** [cli.md](requirements/cli.md) (`CLI-*`), [storage.md](requirements/storage.md) (`STO-*`)

## US-007 — Restore to existing hosts

**Given** a committed verified run and a live environment,
**When** the operator runs `fudgectl restore` (latest or `--run`, optional `--map`),
**Then** preflight verifies mapping, placement, readability, and capacity, quiesce stops services, each target is restored via stage-and-swap, per-driver checks run, and services restart only on success.

**Requirements:** [restore.md](requirements/restore.md) (`RST-*`), [drivers.md](requirements/drivers.md) (`DRV-*`)

## US-008 — Recover existing hosts with IaC two-phase deploy

**Given** an IaC script that deploys data services only in its data phase and the full app in its app phase,
**When** the operator runs `fudgectl recover` between the phases,
**Then** the latest or specified committed run is restored and verified, and app services are left stopped/absent for the IaC app phase; `fudgectl` never runs `uc deploy`.

**Requirements:** [restore.md](requirements/restore.md) (`RST-*`)

## US-009 — Recover onto new hosts

**Given** newly installed Linux hosts with systemd and uncloud initialized and `fudgectl` initialized, and a backup from the previous hosts,
**When** the IaC data phase deploys data services only and the operator runs `fudgectl recover`,
**Then** components restore via current config, aliases, or `--map`, missing sources fail closed before mutation unless `--allow-unbacked`, and the app is not deployed before data restore.

**Requirements:** [restore.md](requirements/restore.md) (`RST-*`), [coordination.md](requirements/coordination.md) (`COORD-*`)

## US-010 — Run an offline drill

**Given** a standalone drill host with read-only repository access and a committed run,
**When** the operator runs `fudgectl drill offline`,
**Then** the drill acquires the lease, restores into uniquely labeled scratch resources with throwaway DB containers, runs per-driver checks, cleans up on all paths, and writes a signed marker; production is never contacted.

**Requirements:** [drills.md](requirements/drills.md) (`DRL-*`)

## US-011 — Run a live drill in a non-production context

**Given** a declared non-production live drill context and a committed production run,
**When** the operator runs `fudgectl drill live`,
**Then** the target context's coordinator quiesces, restores, checks, and restarts only the target context, the production context is untouched, and a signed marker records the result.

**Requirements:** [drills.md](requirements/drills.md) (`DRL-*`), [coordination.md](requirements/coordination.md) (`COORD-*`)

## US-012 — Run doctor health checks

**Given** a configured environment,
**When** the operator runs `fudgectl doctor`,
**Then** config/compose, hosts, SSH/WireGuard reachability, versions/hashes, repository/lease/record integrity, stale state, healthchecks, drill SLA, uncovered volumes, and single-copy risk are checked; failures exit non-zero, warnings are reserved for actionable issues, and informational advisories do not warn.

**Requirements:** [operations.md](requirements/operations.md) (`OPS-*`), [config.md](requirements/config.md) (`CFG-*`)

## US-013 — Verify backup integrity and records

**Given** signed run records and a restic repository,
**When** the operator runs `fudgectl verify`,
**Then** record signatures, repository integrity, and snapshot existence for expected components are verified and failures exit non-zero.

**Requirements:** [operations.md](requirements/operations.md) (`OPS-*`), [storage.md](requirements/storage.md) (`STO-*`)

## US-014 — Inspect environment status

**Given** an environment with run records, markers, lease, and quiesce state,
**When** the operator runs `fudgectl status`,
**Then** the latest committed run, drill markers, and lease/quiesce state are reported.

**Requirements:** [operations.md](requirements/operations.md) (`OPS-*`), [cli.md](requirements/cli.md) (`CLI-*`)

## US-015 — Prune old backups

**Given** more committed runs than `keep_last` or failed runs older than `keep_failed_days`,
**When** the operator runs `fudgectl prune` or retention runs after a validated backup,
**Then** retention computes snapshots from retained run records under the lease, refuses when no committed run exists, tombstones pruned records, and surfaces prune failures without failing the validated backup.

**Requirements:** [backup.md](requirements/backup.md) (`BKP-*`)

## US-016 — Recover from a failed or crashed operation

**Given** a backup or restore failure, signal, timeout, or stale quiesce state,
**When** the failure occurs or the next run/doctor detects stale state,
**Then** quiesced services are restarted with bounded retries, the lease is released with ownership checks, a failed run record is written where applicable, Healthchecks `/fail` is sent, and stale state is resolved or reported.

**Requirements:** [safety.md](requirements/safety.md) (`SAF-*`), [backup.md](requirements/backup.md) (`BKP-*`)

## US-017 — Configure dead-man's-switch monitoring

**Given** Healthchecks keys in the env file (optional),
**When** `fudgectl sync` provisions checks and backups/drills run,
**Then** checks are created/updated with derived period/grace, `/start`, success, and `/fail` pings are sent with redacted bounded bodies, ping failures warn without failing the run, and checks are cleaned up when a project/env is removed.

**Requirements:** [operations.md](requirements/operations.md) (`OPS-*`)

## US-018 — Scale or move the cluster

**Given** a change to hosts, coordinator, component placement, or component names,
**When** the operator updates config and runs `fudgectl sync`,
**Then** timers move with the coordinator, new hosts are reconciled, removed hosts are cleaned, aliases/`--map` handle component renames, and restore uses current config placement rather than snapshot host tags.

**Requirements:** [coordination.md](requirements/coordination.md) (`COORD-*`), [provisioning.md](requirements/provisioning.md) (`PROV-*`), [config.md](requirements/config.md) (`CFG-*`)

## US-019 — Maintain credentials and signing keys

**Given** secrets in `env.<env>.sh` and signing keys,
**When** credentials rotate or hosts are added,
**Then** `fudgectl sync` renders and ships files atomically with restrictive permissions, distributes only the credentials each host role needs, and never puts secrets in argv, logs, or ping bodies.

**Requirements:** [storage.md](requirements/storage.md) (`STO-*`), [provisioning.md](requirements/provisioning.md) (`PROV-*`)

## US-020 — Verify behavior with the test pyramid

**Given** changes to fudgedr,
**When** unit, contract/integration, and live e2e suites run,
**Then** dirty hosts in the e2e test environment are automatically detected and cleaned, pre-test target-identity, ownership, detection, cleanup, or clean-baseline verification failures stop the run before Tier 3 tests execute, ownership loss during tests or teardown aborts without further mutation, required proofs (failed runs never selected, failed restore never destroys live target, lease fencing, no app start before data, retention edges, drill cleanup, production untouched, application bootstrap and API-level mutation verification) pass, and CI fails on skipped required tests.

**Requirements:** [testing.md](requirements/testing.md) (`TST-*`)
